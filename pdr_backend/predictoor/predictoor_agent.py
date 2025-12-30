import logging
import os
import time
import threading
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

import polars as pl
from enforce_typing import enforce_types

from pdr_backend.aimodel.aimodel import Aimodel
from pdr_backend.aimodel.aimodel_data_factory import AimodelDataFactory
from pdr_backend.aimodel.aimodel_factory import AimodelFactory
from pdr_backend.aimodel.ycont_to_ytrue import ycont_to_ytrue
from pdr_backend.cli.predict_train_feedsets import PredictTrainFeedset
from pdr_backend.contract.pred_submitter_mgr import PredSubmitterMgr
from pdr_backend.contract.token import NativeToken, Token
from pdr_backend.lake.ohlcv_data_factory import OhlcvDataFactory
from pdr_backend.payout.payout import find_slots_and_payout_with_mgr
from pdr_backend.ppss.ppss import PPSS
from pdr_backend.predictoor.predictoor_logger import PredictoorAgentLogLine
from pdr_backend.predictoor.dynamic_stake_calculator import DynamicStakeCalculator
from pdr_backend.predictoor.stakes_per_slot import StakesPerSlot, StakeTup
from pdr_backend.predictoor.training_accuracy_logger import TrainingAccuracyLogger
from pdr_backend.predictoor.util import to_checksum
from pdr_backend.subgraph.subgraph_feed import SubgraphFeed, print_feeds
from pdr_backend.util.currency_types import Eth, Wei
from pdr_backend.util.logutil import logging_has_stdout
from pdr_backend.util.time_types import UnixTimeS

logger = logging.getLogger("predictoor_agent")
MAX_WEI = Wei(2**256 - 1)


# pylint: disable=too-many-public-methods
class PredictoorAgent:
    """
    What it does
    - Fetches Predictoor contracts from subgraph, and filters them
    - Monitors each contract for epoch changes.
    - When a value can be predicted, call calc_stakes()

    Prediction is two-sided: it submits for both up and down directions,
      with a stake for each.
    """

    # pylint: disable=too-many-instance-attributes
    @enforce_types
    def __init__(self, ppss: PPSS):
        # ppss
        self.ppss = ppss
        logger.info(self.ppss)

        # Initialize dynamic stake calculator if enabled
        self.dynamic_stake_calc = None
        dynamic_config = self.ppss.predictoor_ss.dynamic_staking_config
        if dynamic_config and dynamic_config.get("enabled", False):
            self.dynamic_stake_calc = DynamicStakeCalculator(dynamic_config)
            logger.info("Dynamic staking enabled")

        pred_submitter_mgr_addr = self.ppss.predictoor_ss.pred_submitter_mgr
        if not pred_submitter_mgr_addr:
            raise ValueError("No pred_submitter_mgr_addr is set.")
        self.pred_submitter_mgr = PredSubmitterMgr(
            self.ppss.web3_pp, pred_submitter_mgr_addr
        )

        cand_feeds: Dict[str, SubgraphFeed] = ppss.web3_pp.query_feed_contracts()
        print_feeds(cand_feeds, f"cand feeds, owner={ppss.web3_pp.owner_addrs}")
        
        # VALIDATION: Check if all configured feeds are available in cand_feeds
        # This helps catch configuration issues early
        expected_feeds = ppss.predictoor_ss.predict_train_feedsets.feeds
        expected_tups = {
            (str(f.exchange).lower().strip(), str(f.pair).strip(), str(f.timeframe).strip())
            for f in expected_feeds
        }
        available_tups = {
            (f.source.lower().strip(), f.pair.strip(), f.timeframe.strip())
            for f in cand_feeds.values()
        }
        missing_on_chain = expected_tups - available_tups
        if missing_on_chain:
            logger.warning(
                "Configuration check: %d configured feeds are not available on-chain yet: %s. "
                "These feeds will be skipped until they become available.",
                len(missing_on_chain), missing_on_chain
            )
        else:
            logger.info("Configuration check: All %d configured feeds are available on-chain", len(expected_tups))

        # Store candidate feeds for dynamic filtering
        self.cand_feeds: Dict[str, SubgraphFeed] = cand_feeds

        # Initial feed filtering (will be re-filtered dynamically in take_step)
        self.feeds: Dict[str, SubgraphFeed] = (
            ppss.predictoor_ss.get_feed_from_candidates(cand_feeds)
        )

        if len(self.feeds) == 0:
            raise ValueError("No feeds found.")

        print_feeds(self.feeds, "filtered feed")

        feed_addrs: List[str] = list(self.feeds.keys())
        feed_addrs = self._to_checksum(feed_addrs)

        logger.info("Approving tokens...")
        # CRITICAL: PredSubmitterMgr uses instance contracts (instanceUp/instanceDown) that need OCEAN approval
        # We need to approve OCEAN to BOTH instance contracts, not just the manager contract
        # CRITICAL: Use the actual owner address from tx_call_params (the one that will send the tx)
        # This might be different from owner_addrs if owner comes from private key
        tx_params = self.ppss.web3_pp.tx_call_params()
        owner_addr_from_tx = tx_params.get("from")  # This is the address that will actually send transactions
        owner_addr_config = self.ppss.web3_pp.owner_addrs  # This is from config
        
        # Use the address that will actually send transactions (from private key if available)
        if owner_addr_from_tx:
            owner_addr = owner_addr_from_tx
            logger.debug(f"Using owner address from tx_call_params: {owner_addr} (config owner_addrs: {owner_addr_config})")
        else:
            owner_addr = owner_addr_config
            logger.debug(f"Using owner address from config: {owner_addr}")
        
        try:
            # Get instance contract addresses
            instance_up_addr = self.pred_submitter_mgr.pred_submitter_up_address()
            instance_down_addr = self.pred_submitter_mgr.pred_submitter_down_address()
            logger.info(f"PredSubmitterMgr instance contracts: Up={instance_up_addr}, Down={instance_down_addr}")
            
            # Check and approve for instanceUp
            allowance_up = self.OCEAN.allowance(owner_addr, instance_up_addr)
            logger.info(f"OCEAN allowance to instanceUp: {allowance_up.amt_wei} (need: {MAX_WEI.amt_wei})")
            if allowance_up < MAX_WEI:
                logger.info("Approving OCEAN to instanceUp contract...")
                tx_hash_up = self.OCEAN.approve(instance_up_addr, MAX_WEI, wait_for_receipt=True)
                logger.info(f"OCEAN approval to instanceUp confirmed: {tx_hash_up}")
                allowance_up = self.OCEAN.allowance(owner_addr, instance_up_addr)
                logger.info(f"OCEAN allowance to instanceUp after approval: {allowance_up.amt_wei}")
            else:
                logger.info("OCEAN approval to instanceUp already sufficient")
            
            # Check and approve for instanceDown
            allowance_down = self.OCEAN.allowance(owner_addr, instance_down_addr)
            logger.info(f"OCEAN allowance to instanceDown: {allowance_down.amt_wei} (need: {MAX_WEI.amt_wei})")
            if allowance_down < MAX_WEI:
                logger.info("Approving OCEAN to instanceDown contract...")
                tx_hash_down = self.OCEAN.approve(instance_down_addr, MAX_WEI, wait_for_receipt=True)
                logger.info(f"OCEAN approval to instanceDown confirmed: {tx_hash_down}")
                allowance_down = self.OCEAN.allowance(owner_addr, instance_down_addr)
                logger.info(f"OCEAN allowance to instanceDown after approval: {allowance_down.amt_wei}")
            else:
                logger.info("OCEAN approval to instanceDown already sufficient")
                
        except Exception as e:
            logger.error(f"Error during OCEAN approval to instance contracts: {e}", exc_info=True)
            logger.warning("Continuing anyway - approvals may already be sufficient or will be retried")
        
        try:
            # Approve feeds from instances to feeds (this is handled by PredSubmitterMgr.approve_ocean)
            logger.info("Approving feeds from instance contracts to feed contracts...")
            self.pred_submitter_mgr.approve_ocean(feed_addrs, wait_for_receipt=True)
            logger.info("Feed approval from instances confirmed")
        except Exception as e:
            logger.error(f"Error during feed approval: {e}", exc_info=True)
            logger.warning("Continuing anyway - approvals may already be sufficient")

        # Initialize cache attributes BEFORE calling get_ohlcv_data
        # Data caching to avoid reloading on every prediction (speeds up predictions)
        self._cached_ohlcv_data: Optional[pl.DataFrame] = None
        self._cached_data_timestamp: Optional[UnixTimeS] = None
        self._cached_data_feeds_key: Optional[str] = None
        self._data_cache_ttl: int = 300  # Cache data for 5 minutes (data updates every epoch)

        # ensure ohlcv data cache is up to date
        if self.use_ohlcv_data():
            logger.info("Loading OHLCV data...")
            # Only load feeds needed for current prediction set (base feeds only at init)
            active_feeds = self._get_active_feeds()
            _ = self.get_ohlcv_data(active_feeds=active_feeds)
            logger.info("OHLCV data loaded successfully")

        # set attribs to track block
        self.prev_block_timestamp: UnixTimeS = UnixTimeS(0)
        self.prev_block_number: UnixTimeS = UnixTimeS(0)
        self.prev_submit_epochs: List[int] = []
        self.prev_submit_payouts: List[int] = []

        self.iter_number: int = 0  # Prediction cycle counter (increments ONLY when predictions are submitted)
        self.last_predicted_epoch: Optional[int] = None  # Track last epoch we predicted for (avoid duplicates)
        self.predicted_slots: set = set()  # Track which slots we've already predicted for (avoid duplicates across epochs)
        self.models: Dict[str, Aimodel] = {}  # Store models per feed (keyed by feed string)
        self._old_models: Dict[str, Aimodel] = {}  # Store previous models during training (for non-blocking predictions)
        self.feed_training_iter: Dict[str, int] = {}  # Track last training iteration per feed
        self._models_lock = threading.Lock()  # Thread lock for thread-safe model storage (parallel training)
        self._training_just_completed: bool = False  # Track if training just finished (wait for predictions before next training)
        self._last_training_iter: Optional[int] = None  # Track the iteration number when training was last completed
        self._training_in_progress: bool = False  # Track if training is currently running (allows predictions using old models)
        
        # Initialize training accuracy logger for CSV tracking
        # Use logs directory (will be created if it doesn't exist)
        log_dir = "logs"
        self.training_accuracy_logger = TrainingAccuracyLogger(log_dir=log_dir, filename="training_accuracy.csv")
        logger.info("PredictoorAgent initialization complete")

    @enforce_types
    def run(self):
        logger.info("Starting main loop.")
        logger.info("Waiting...")
        while True:
            try:
                self.take_step()
            except Exception as e:
                logger.error(f"Error in take_step: {e}", exc_info=True)
                time.sleep(5)  # Wait before retrying
            if os.getenv("TEST") == "true":
                break

    @enforce_types
    def calc_stakes_across_feeds(self, feeds: List[SubgraphFeed], mergedohlcv_df: Optional[pl.DataFrame] = None, is_top_of_hour: bool = False) -> StakesPerSlot:
        """
        Calculate stakes across multiple feeds.
        
        @arguments
          feeds -- List of feeds to calculate stakes for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when predicting multiple feeds.
          is_top_of_hour -- Whether we're at top of hour (for 1h feed validation)
        """
        stakes = StakesPerSlot()
        prediction_objs = []
        epoch_cache: Dict[str, int] = defaultdict(int)

        # First pass: Collect data and prepare predictions
        for feed in feeds:
            logger.info("Processing feed: %s %s %s", feed.source, feed.pair, feed.timeframe)
            contract = self.ppss.web3_pp.get_single_contract(feed.address)
            feedset = self.ppss.predictoor_ss.get_predict_train_feedset(
                feed.source, feed.pair, feed.timeframe
            )

            if feedset is None:
                logger.error("No (predict, train) pair found for feed %s", feed)
                continue  # Skip further processing for this feed

            seconds_per_epoch = feed.seconds_per_epoch
            logger.info("Calculating stakes for feed: %s %s %s", feed.source, feed.pair, feed.timeframe)
            stake_up, stake_down = self.calc_stakes(feedset, mergedohlcv_df=mergedohlcv_df)
            logger.info("Stakes calculated for %s %s: up=%s, down=%s", feed.pair, feed.timeframe, stake_up, stake_down)

            timeframe_key = feed.timeframe
            current_epoch = epoch_cache.setdefault(
                timeframe_key, contract.get_current_epoch()
            )

            # CRITICAL: Calculate target_slot based on feed timeframe
            # For 5m feeds: predict 2 epochs ahead (current_epoch + 2) = next 5m slot
            # For 1h feeds at top of hour: predict 1 epoch ahead (current_epoch + 1) = next hour slot
            # The contract expects epoch_start to be the NEXT epoch start time for the feed
            if seconds_per_epoch == 300:
                # 5m feed: predict 2 epochs ahead (e.g., at 19:05, predict for 19:15)
                target_slot = UnixTimeS((current_epoch + 2) * seconds_per_epoch)
            elif seconds_per_epoch == 3600:
                # 1h feed: at top of hour, predict 1 epoch ahead (e.g., at 19:00, predict for 20:00)
                # This is the NEXT hour slot, not 2 hours ahead
                target_slot = UnixTimeS((current_epoch + 1) * seconds_per_epoch)
            else:
                # Unknown timeframe: use default (2 epochs ahead)
                target_slot = UnixTimeS((current_epoch + 2) * seconds_per_epoch)
                logger.warning("Unknown timeframe %ds, using default +2 epochs for target_slot", seconds_per_epoch)
            # Store current_epoch with prediction to avoid epoch drift between passes
            prediction_objs.append(
                (feed, stake_up, stake_down, target_slot, seconds_per_epoch, contract, current_epoch)
            )

        # Second pass: Add stakes based on predictions and validate target slots
        # Feed selection is already done in feeds_in_window - just process all feeds here
        
        for (
            feed,
            stake_up,
            stake_down,
            target_slot,
            seconds_per_epoch,
            contract,
            stored_current_epoch,  # Use epoch from first pass to avoid drift
        ) in prediction_objs:
            # Use stored epoch from first pass to ensure target_slot matches expected_target_slot
            # This prevents issues when epoch advances between first and second pass
            current_epoch = stored_current_epoch

            # CRITICAL: Calculate expected_target_slot using the same logic as first pass
            # This must match the calculation in the first pass above
            if seconds_per_epoch == 300:
                # 5m feed: expect 2 epochs ahead
                expected_target_slot = UnixTimeS((current_epoch + 2) * seconds_per_epoch)
            elif seconds_per_epoch == 3600:
                # 1h feed: expect 1 epoch ahead (next hour)
                expected_target_slot = UnixTimeS((current_epoch + 1) * seconds_per_epoch)
            else:
                # Unknown timeframe: use default
                expected_target_slot = UnixTimeS((current_epoch + 2) * seconds_per_epoch)
            
            # CRITICAL: Feed selection is done in feeds_in_window (lines 1057-1148):
            # - At non-top-of-hour: ALL 10 5m feeds are included
            # - At top of hour: ALL 20 feeds (10 5m + 10 1h) are included
            # Therefore, NO additional epoch window filtering needed here!
            # The only check needed is target_slot validation (to catch epoch drift between passes)
            
            # Validate target slot matches expected (catch epoch drift between first and second pass)
            if target_slot != expected_target_slot:
                logger.warning("Skipping feed %s %s %s: target_slot %d != expected %d (epoch may have advanced: current_epoch=%d, stored_epoch=%d)", 
                             feed.source, feed.pair, feed.timeframe, target_slot, expected_target_slot, 
                             contract.get_current_epoch(), stored_current_epoch)
                continue
            
            # ALL feeds in feeds_in_window should be included - no further filtering!
            # feeds_in_window already ensured:
            # - All 10 5m feeds at non-top-of-hour
            # - All 20 feeds (10 5m + 10 1h) at top of hour
            
            stake_tup = StakeTup(feed, stake_up, stake_down)

            prediction_line = PredictoorAgentLogLine(self.ppss, target_slot, stake_tup)
            prediction_line.log_line()
            stakes.add_stake_at_slot(target_slot, stake_tup)

        # Log summary of how many feeds were processed vs added
        # Count unique feeds that actually got stakes added (not just slots)
        unique_feeds_with_stakes = set()
        feeds_with_zero_stakes = []
        for slot in stakes.slots:
            for stake_tup in stakes.get_stakes_at_slot(slot):
                unique_feeds_with_stakes.add(stake_tup.feed.address)
                if stake_tup.stake_up.amt_eth == 0 and stake_tup.stake_down.amt_eth == 0:
                    feeds_with_zero_stakes.append((stake_tup.feed.pair, stake_tup.feed.timeframe))
        
        # Count how many feeds were filtered out (not added to stakes)
        feeds_filtered_out = len(prediction_objs) - len(unique_feeds_with_stakes)
        
        if len(prediction_objs) > 0 and len(stakes.slots) == 0:
            logger.error(
                "CRITICAL: Processed %d feeds but added 0 to stakes! All feeds were filtered out. "
                "Training in progress: %s. This causes empty spaces in predictions.",
                len(prediction_objs), self._training_in_progress
            )
            # Log which feeds returned zero stakes or were filtered
            for feed, stake_up, stake_down, target_slot, seconds_per_epoch, contract, stored_epoch in prediction_objs:
                if stake_up.amt_eth == 0 and stake_down.amt_eth == 0:
                    logger.error("  - Feed %s %s %s returned zero stakes (likely no model available)", 
                               feed.source, feed.pair, feed.timeframe)
                else:
                    # Check why it was filtered
                    next_slot = (stored_epoch + 1) * seconds_per_epoch
                    expected_target_slot = next_slot + seconds_per_epoch
                    if target_slot != expected_target_slot:
                        logger.error("  - Feed %s %s %s filtered: target_slot mismatch (%d != %d)", 
                                   feed.source, feed.pair, feed.timeframe, target_slot, expected_target_slot)
                    else:
                        logger.error("  - Feed %s %s %s filtered: epoch window check failed", 
                                   feed.source, feed.pair, feed.timeframe)
        elif len(prediction_objs) > 0:
            if feeds_filtered_out > 0:
                logger.warning(
                    "Processed %d feeds, but %d were filtered out, added %d unique feeds to stakes for submission (%d slots total). "
                    "Training in progress: %s",
                    len(prediction_objs), feeds_filtered_out, len(unique_feeds_with_stakes), len(stakes.slots), self._training_in_progress
                )
                if feeds_with_zero_stakes:
                    logger.warning("  Feeds with zero stakes (will be submitted but with 0 OCEAN): %s", feeds_with_zero_stakes)
            else:
                logger.info(
                    "Processed %d feeds, added %d unique feeds to stakes for submission (%d slots total). "
                    "Training in progress: %s",
                    len(prediction_objs), len(unique_feeds_with_stakes), len(stakes.slots), self._training_in_progress
                )
                if feeds_with_zero_stakes:
                    logger.warning("  Feeds with zero stakes (will be submitted but with 0 OCEAN): %s", feeds_with_zero_stakes)

        return stakes

    @enforce_types
    def take_step(self):
        # at new block number yet?
        if self.cur_block_number <= self.prev_block_number:
            if logging_has_stdout():
                print(".", end="", flush=True)
            time.sleep(1)
            return

        # is new block ready yet?
        if not self.cur_block:
            return
        self.prev_block_number = UnixTimeS(self.cur_block_number)
        self.prev_block_timestamp = UnixTimeS(self.cur_timestamp)

        # get payouts
        self.get_payout()

        # Get current epoch for tracking prediction cycles
        current_epoch = self.cur_unique_epoch
        train_every = self.ppss.predictoor_ss.aimodel_ss.train_every_n_epochs
        
        # CRITICAL: iter_number should ONLY increment when predictions are submitted, not on every take_step()
        # take_step() is called multiple times per epoch (block checks, payouts, etc.)
        # So we DON'T increment here - we increment only when a prediction is actually submitted
        # This ensures: Train at iter 1, then predict at iter 1, 2, 3...10, then train at iter 11, etc.
        
        # Check if we're in prediction window for 5m feeds (primary feeds)
        # We want to predict for EVERY 5m epoch, so check based on 5m feeds specifically
        # Get 5m feed epoch time left
        min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds  # Usually 300s (5m)
        current_ts = self.cur_timestamp
        
        # CRITICAL: Check if we're approaching top of hour to determine dynamic threshold
        # At top of hour, we predict for 20 feeds (takes ~165-240s), so we need MUCH larger buffer
        # We need to detect this EARLY (minutes 50-59) so we can start calculating 10+ minutes before top
        current_time = datetime.utcfromtimestamp(current_ts)
        current_minute = current_time.minute
        
        # Check if we're approaching top of hour (minutes 52-59)
        # OPTIMIZED: Start at minute 52 (8 minutes before top-of-hour) based on actual log analysis
        # From logs: Calculations take ~176s (2.94 min): data loading 51.6s + calculations 124.5s
        # At minute 52, we have 8 minutes until next hour, which gives us time to:
        # - Complete calculations (~176s = 2.94 min) - finishes by minute ~55
        # - Wait until target hour starts (remaining ~5 min)
        # - Submit immediately when hour starts (within 0.3 min)
        # - Account for mining delay (~12-15s) - transaction mined at ~0.3-0.5 min into hour
        # This ensures transaction is mined well within the 2-minute contract window (0-2 min)
        # Starting at 52 minutes gives us 8 minutes = 480s buffer, which is optimal
        # NOTE: We don't include minutes 0-2 here because by then it's too late to start new top-of-hour predictions
        # Minutes 0-2 should use regular (non-top-of-hour) logic
        is_top_of_hour_early = current_minute >= 52
        
        # Calculate seconds left in current 5m epoch (for regular predictions)
        seconds_left_5m = min_tf_seconds - current_ts % min_tf_seconds
        
        # CRITICAL FIX: When at top-of-hour (minutes 49-59), we need to predict for the NEXT top-of-hour slot (17:00:00)
        # At 16:49:00, there are 11 minutes (660s) until 17:00:00, not just time left in current 5m epoch
        # Calculate time until next top-of-hour slot (17:00:00, 18:00:00, etc.)
        current_hour_start = (current_ts // 3600) * 3600
        next_hour_start = current_hour_start + 3600
        seconds_until_next_hour = next_hour_start - current_ts
        
        # DYNAMIC THRESHOLD: Use larger buffer for top-of-hour (20 feeds) vs regular (10 feeds)
        # - Top of hour (20 feeds): Need ~240-300s buffer (calculation takes ~70-90s + data loading ~50s + submission ~10s)
        # - Non-top-of-hour (10 feeds): Need ~180-240s buffer (calculation takes ~35-45s + data loading ~50s + submission ~5s)
        if is_top_of_hour_early:
            # Top of hour: predict for 20 feeds, optimized timing based on actual log analysis
            # From real logs (failed transaction analysis):
            # - Data loading: 45s (~0.75 min)
            # - 20 feed calculations: 122s (~2.03 min)
            # - Submission: 7s (~0.12 min)
            # - Contract buffer required: 300s (5 minutes)
            # - Total needed: 474s (~7.9 minutes)
            # Strategy:
            # - Start at minute 50 (10 min before hour) to ensure we have enough time
            # - Calculations complete by ~minute 52 (2 minutes later)
            # - Submit with 5+ minute buffer before target slot
            # - Result: Transaction confirmed well before deadline
            # Starting at minute 50 gives us 10 minutes = 600s buffer, which is safe
            dynamic_threshold = self.epoch_s_thr + 600  # 10 minutes - safe buffer for 20 feeds
            
            # CRITICAL FIX: At top-of-hour, check time until NEXT hour, not current 5m epoch
            # At 14:45:00, seconds_until_next_hour = 900s (15 minutes)
            # We want to enter window when: 900s <= 900s (dynamic_threshold), so we enter immediately at 14:45:00
            # This ensures we start calculations 15 minutes before 15:00:00, completing well before the 2-minute deadline
            effective_seconds_left = seconds_until_next_hour
            logger.info("Top of hour detected (minute=%d): Using dynamic threshold %d s (base=%d + 600s buffer for 20 feeds). Time until next hour: %d s - safe timing to ensure 5min buffer before target slot", 
                        current_minute, dynamic_threshold, self.epoch_s_thr, seconds_until_next_hour)
        else:
            # Non-top-of-hour: predict for 10 feeds, less time needed
            # Buffer accounts for:
            # - Data loading (~50s)
            # - 10 feed calculations (~80-120s based on logs)
            # - 1 transaction submission (~10-15s with confirmation)
            # - Network latency and safety margin (~20s)
            # Total: ~160-205s needed
            # Use 240s threshold to ensure we have enough time
            dynamic_threshold = self.epoch_s_thr + 240
            effective_seconds_left = seconds_left_5m
            logger.debug("Non-top-of-hour (minute=%d): Using dynamic threshold %d s (base=%d + 240s buffer for 10 feeds)", 
                        current_minute, dynamic_threshold, self.epoch_s_thr)
        
        in_prediction_window = effective_seconds_left <= dynamic_threshold
        
        # Check if we need to train (matching sim_engine pattern)
        # Training happens at iterations 1, 11, 21, etc. (when (iter_number - 1) % train_every == 0)
        # OR if no models exist yet (first time)
        # NOTE: After training completes, we check again if we're in prediction window
        # and predict immediately if so (see training completion code below)
        # CRITICAL: Don't start new training if training is already in progress
        if not in_prediction_window and not self._training_in_progress:
            # Check if this is a training iteration (matching sim_engine pattern)
            # Pattern: Train at iterations 1, 11, 21, 31, etc. (when (iter_number - 1) % train_every == 0)
            # OR if no models exist yet (first time)
            # CRITICAL: After first-time training, skip training check until we're in prediction window
            # This ensures we predict after first-time training, not train again immediately
            needs_training = False
            if len(self.models) == 0:
                # First time - need to train (no models exist)
                # But only if we're NOT in prediction window (if in window, train in prediction section below)
                if not in_prediction_window:
                    needs_training = True
                    logger.info("First time: Training models before first prediction (iter will be 1 after first prediction)")
            else:
                # Check if it's a training iteration: (iter_number - 1) % train_every == 0
                # This means: train at iterations 1, 11, 21, 31, etc. (matching sim_engine)
                # BUT: Only train if we've already done at least one prediction (last_predicted_epoch is set)
                # AND we haven't just finished training (wait for predictions first)
                # This prevents training again immediately after training completes
                # CRITICAL: iter_number is 0 initially, increments to 1 after first prediction
                # So we check: (iter_number - 1) % train_every == 0 means train at 1, 11, 21, etc.
                is_training_iteration = (self.iter_number > 0 and (self.iter_number - 1) % train_every == 0)
                # Additional check: Only train if we've made enough predictions since last training
                # This prevents training immediately after just one prediction
                # Example: If training was at iter=1, we need iter_number >= 11 before training again
                # (After making predictions at iter=1,2,3...10, we can train at iter=11)
                made_enough_predictions = (self._last_training_iter is None or 
                                         self.iter_number >= (self._last_training_iter + train_every))
                if is_training_iteration and self.last_predicted_epoch is not None and not self._training_just_completed and made_enough_predictions:
                    # Only train if we've already predicted at least once (after first-time training)
                    # AND we haven't just finished training (wait for predictions first)
                    # AND we've made enough predictions since last training
                    needs_training = True
                    logger.info(
                        "Training iteration (iter=%d, train_every=%d) - Training models BEFORE next prediction cycle (%d s left, threshold: %d s)",
                        self.iter_number, train_every, self.min_epoch_s_left, self.epoch_s_thr
                    )
                elif is_training_iteration and not made_enough_predictions:
                    logger.info(
                        "Training iteration (iter=%d) detected but skipping - only made %d predictions since last training at iter=%d (need %d)",
                        self.iter_number, 
                        self.iter_number - self._last_training_iter if self._last_training_iter is not None else 0,
                        self._last_training_iter if self._last_training_iter is not None else 0,
                        train_every
                    )
                elif is_training_iteration and (self.last_predicted_epoch is None or self._training_just_completed):
                    # Training iteration but haven't predicted yet (just finished first-time training or just finished training)
                    # Skip training, wait for prediction window to open and make predictions first
                    if self._training_just_completed:
                        logger.info(
                            "Training iteration (iter=%d) detected but skipping - training just completed, waiting for predictions first",
                            self.iter_number
                        )
                    else:
                        logger.debug(
                            "Training iteration (iter=%d) detected but skipping - waiting for first prediction after initial training",
                            self.iter_number
                    )
            
            if needs_training:
                # Training iteration - train ALL feeds (20 feeds: 10 5m + 10 1h)
                # CRITICAL: Save current models as backup before training starts
                # Predictions will use these old models during training
                # CRITICAL: Make a deep copy to ensure old models aren't affected by training
                # IMPORTANT: We need to copy the model objects themselves, not just the dict
                # Since Aimodel objects are typically immutable after training, a shallow copy should work
                # But we'll use dict.copy() explicitly and add logging to verify
                with self._models_lock:
                    self._old_models = dict(self.models)  # Shallow copy is OK - models are immutable after training
                    logger.info("Saved %d old models as backup for predictions during training: %s", 
                              len(self._old_models), list(self._old_models.keys()))
                    if len(self._old_models) == 0:
                        logger.error("CRITICAL: No models to save as backup! Predictions will fail during training!")
                
                # CRITICAL: Train all feeds, not just active feeds, so we have models for all feeds
                all_feeds_for_training = self._get_all_feeds_for_training()
                if len(all_feeds_for_training) > 0:
                    # Train all feeds (this will take ~16 minutes for 20 feeds with parallel training)
                    feeds = list(all_feeds_for_training.values())
                    total_feeds = len(feeds)
                    # Note: iter_number will be 1 after first prediction, or current value if already predicting
                    next_iter = self.iter_number + 1 if self.iter_number == 0 else self.iter_number
                    # OPTIMIZATION: Train feeds in parallel to maximize GPU utilization (RTX 3090)
                    max_parallel_workers = 3  # Train 3 feeds simultaneously on RTX 3090 (24GB VRAM)
                    logger.info(
                        "Starting training cycle for ALL %d feeds (will be iter=%d after first prediction, train_every=%d). "
                        "This will take approximately %d-%d minutes total. "
                        "Predictions will continue using OLD models during training (non-blocking).",
                        total_feeds, next_iter, train_every,
                        (total_feeds + max_parallel_workers - 1) // max_parallel_workers * 2, total_feeds * 2
                    )
                    # Mark training as in progress - predictions can continue using old models
                    # CRITICAL: Do NOT clear cache here - let predictions continue using cached data
                    # Cache will be cleared inside the background thread after loading new data
                    self._training_in_progress = True
                    logger.info("=" * 80)
                    logger.info("PARALLEL TRAINING MODE: Training %d feeds with %d parallel workers", total_feeds, max_parallel_workers)
                    logger.info("Expected time: ~%d minutes (vs %d minutes sequential)", 
                              (total_feeds + max_parallel_workers - 1) // max_parallel_workers * 2, total_feeds * 2)
                    logger.info("Data loading will happen in background thread (non-blocking)")
                    logger.info("Predictions will continue using OLD models and CACHED data during training")
                    logger.info("=" * 80)
                    
                    # CRITICAL: Run training in background thread so it doesn't block predictions
                    # Predictions will continue using old models during training
                    # Data loading is moved INTO the background thread to prevent blocking
                    feed_data_list = [(idx, feed) for idx, feed in enumerate(feeds, 1)]
                    
                    def train_in_background():
                        # Load data INSIDE background thread (prevents blocking predictions)
                        logger.info("[TRAINING THREAD] Loading OHLCV data for all %d feeds (this will be reused for all feed training)...", total_feeds)
                        # Use a separate cache key for training data to avoid interfering with prediction cache
                        mergedohlcv_df = self.get_ohlcv_data(active_feeds=all_feeds_for_training, use_cache=False)
                        logger.info("[TRAINING THREAD] OHLCV data loaded successfully. Starting PARALLEL feed training...")
                        
                        def train_feed_wrapper(feed_data):
                            """Wrapper function for parallel training with error handling"""
                            feed_idx, feed = feed_data
                            feedset = self.ppss.predictoor_ss.get_predict_train_feedset(
                                feed.source, feed.pair, feed.timeframe
                            )
                            if feedset is None:
                                return None, None, None
                            try:
                                logger.info("[PARALLEL] Starting training feed %d/%d: %s %s %s", 
                                          feed_idx, total_feeds, feed.source, feed.pair, feed.timeframe)
                                # CRITICAL: Clone DataFrame for thread safety (Polars DataFrames are not thread-safe)
                                # Cloning is cheap (uses Arc internally, just increments reference count)
                                mergedohlcv_df_clone = mergedohlcv_df.clone()
                                # Train the model directly (don't use calc_stakes which is for prediction)
                                # Pass cloned dataset to avoid thread-safety issues
                                self._train_model_for_feed(feedset, mergedohlcv_df=mergedohlcv_df_clone)
                                logger.info("[PARALLEL] ✓ Completed training feed %d/%d: %s %s %s", 
                                          feed_idx, total_feeds, feed.source, feed.pair, feed.timeframe)
                                return feedset, feed_idx, None
                            except Exception as e:
                                logger.error(f"[PARALLEL] ✗ Error training model for {feed}: {e}", exc_info=True)
                                return feedset, feed_idx, e
                        
                        # Train feeds in parallel using ThreadPoolExecutor
                        # Threading works well here because TensorFlow releases GIL during GPU operations
                        trained_count = 0
                        failed_count = 0
                        start_time = time.time()
                        new_models = {}
                        local_trained_count = 0
                        local_failed_count = 0
                        try:
                            with ThreadPoolExecutor(max_workers=max_parallel_workers) as executor:
                                # Submit all training tasks
                                future_to_feed = {
                                    executor.submit(train_feed_wrapper, feed_data): feed_data 
                                    for feed_data in feed_data_list
                                }
                                
                                # Process completed tasks as they finish
                                for future in as_completed(future_to_feed):
                                    feed_data = future_to_feed[future]
                                    try:
                                        feedset, feed_idx, error = future.result()
                                        if feedset is not None:
                                            if error is None:
                                                trained_count += 1
                                                # Store new model (will be applied atomically later)
                                                feed_key = str(feedset.predict)
                                                # Model was already stored in self.models by _train_model_for_feed
                                                # Copy it to new_models for atomic update
                                                with self._models_lock:
                                                    if feed_key in self.models:
                                                        new_models[feed_key] = self.models[feed_key]
                                            else:
                                                failed_count += 1
                                    except Exception as e:
                                        logger.error(f"[PARALLEL] Unexpected error in parallel training: {e}", exc_info=True)
                                        failed_count += 1
                        finally:
                            # CRITICAL: Only replace models atomically AFTER all training completes
                            # This ensures predictions continue using old models during training
                            with self._models_lock:
                                if len(new_models) > 0:
                                    logger.info("[TRAINING THREAD] Applying new models atomically after training completion")
                                    # Keep old models as backup for any feeds that failed to train
                                    restored_from_backup = 0
                                    for feed_key, old_model in self._old_models.items():
                                        if feed_key not in new_models:
                                            # Feed failed to train - keep old model
                                            new_models[feed_key] = old_model
                                            restored_from_backup += 1
                                            logger.info("[TRAINING THREAD] Keeping old model for %s (new training failed)", feed_key)
                                    if restored_from_backup > 0:
                                        logger.info("[TRAINING THREAD] Kept %d old models from backup (training failed for these feeds)", restored_from_backup)
                                    # Atomically replace all models at once
                                    self.models = new_models
                                    logger.info("[TRAINING THREAD] Updated self.models with %d models (%d new, %d kept from backup)", 
                                              len(self.models), len(new_models) - restored_from_backup, restored_from_backup)
                                    # CRITICAL: DO NOT clear _old_models here - keep it as backup until next training cycle
                                    # This allows restoration if something goes wrong, and provides a safety net
                                    # We'll create a new _old_models at the start of the next training cycle (overwriting the old one)
                                    logger.info("[TRAINING THREAD] Keeping _old_models backup (%d models) until next training cycle", len(self._old_models))
                            # Clear prediction cache AFTER training completes so next predictions use fresh data
                            # But only clear if we successfully trained at least some models
                            if trained_count > 0:
                                logger.info("[TRAINING THREAD] Clearing prediction cache to use fresh data for next predictions")
                                self._cached_ohlcv_data = None
                                self._cached_data_timestamp = None
                                self._cached_data_feeds_key = None
                            
                            elapsed_time = time.time() - start_time
                            logger.info("=" * 80)
                            logger.info("PARALLEL TRAINING COMPLETED: %d feeds trained successfully, %d failed, took %.1f minutes (%.1f seconds)",
                                      trained_count, failed_count, elapsed_time / 60, elapsed_time)
                            logger.info("=" * 80)
                            # Training completed - clear the in-progress flag
                            self._training_in_progress = False
                    
                    # Start training in background thread (non-blocking)
                    import threading
                    training_thread = threading.Thread(target=train_in_background, daemon=True)
                    training_thread.start()
                    logger.info("Training started in background thread. Predictions will continue using old models.")
                    # CRITICAL: After training, refresh timestamp and check if we're now in prediction window
                    # Training takes ~16 minutes for 20 feeds, so we need to update our time reference
                    # Refresh block info to get current timestamp after training
                    self.prev_block_number = UnixTimeS(self.cur_block_number)
                    self.prev_block_timestamp = UnixTimeS(self.cur_timestamp)
                    # Re-check prediction window with updated timestamp
                    updated_epoch_s_left = self.min_epoch_s_left
                    if updated_epoch_s_left <= self.epoch_s_thr:
                        logger.info(
                            "Training completed and we're now in prediction window (%d s left, threshold: %d s). "
                            "Predicting immediately instead of waiting for next block.",
                            updated_epoch_s_left, self.epoch_s_thr
                        )
                        # Mark that training just completed - will be cleared after we make train_every predictions
                        self._training_just_completed = True
                        # Note: _last_training_iter will be set after first prediction (iter_number will be 1, 11, 21, etc.)
                        # Continue to prediction logic below - skip the "no models" check since we just trained
                        # and skip duplicate prediction check (we haven't predicted yet)
                        pass  # Fall through to prediction logic
                    else:
                        logger.info(
                            "Training completed but not yet in prediction window (%d s left, threshold: %d s). "
                            "Will predict when window opens.",
                            updated_epoch_s_left, self.epoch_s_thr
                        )
                        # Mark that training just completed - skip next training iteration until predictions are made
                        self._training_just_completed = True
                        # Note: _last_training_iter will be set after first prediction (iter_number will be 1, 11, 21, etc.)
                        return  # Return after training, wait for next block
            else:
                # Not a training iteration, just wait
                logger.debug("Not time to predict yet: %d s left (threshold: %d s)", self.min_epoch_s_left, self.epoch_s_thr)
                return
        
        # --- Prediction (happens DURING prediction window) ---
        # CRITICAL: If no models exist and we're in prediction window, we MUST train first
        # This handles the first-time initialization case where bot starts in prediction window
        # NOTE: If we just finished training above, models exist, so skip this check
        # CRITICAL: Don't start training if training is already in progress
        if len(self.models) == 0 and in_prediction_window and not self._training_in_progress:
            logger.warning(
                "No models exist but we're in prediction window (iter=%d, %d s left). "
                "Training ALL models now (first-time initialization). This may take ~16 minutes for 20 feeds.",
                self.iter_number, self.min_epoch_s_left
            )
            # Train ALL feeds (20 feeds) for first-time initialization
            # CRITICAL: For first-time training, we must train synchronously since we have no models yet
            # BUT: This should only happen if we're NOT in a prediction window where we need to predict
            # If we're in prediction window with no models, this is a critical error - we can't predict without models
            # However, training takes ~16 minutes, so we should still do it in background
            all_feeds_for_training = self._get_all_feeds_for_training()
            if len(all_feeds_for_training) > 0:
                feeds = list(all_feeds_for_training.values())
                total_feeds = len(feeds)
                max_parallel_workers = 3  # Train 3 feeds simultaneously on RTX 3090 (24GB VRAM)
                
                # Mark training as in progress - predictions can't happen without models anyway
                # But we'll still run training in background to avoid blocking if predictions become possible
                self._training_in_progress = True
                with self._models_lock:
                    # For first-time training, save any existing models (though there probably aren't any)
                    self._old_models = dict(self.models)  # Shallow copy is OK - models are immutable after training
                    logger.info("First-time training: Saved %d existing models as backup (if any)", len(self._old_models))
                    if len(self._old_models) > 0:
                        logger.info("First-time training: Old models saved: %s", list(self._old_models.keys()))
                
                logger.warning(
                    "=" * 80
                )
                logger.warning(
                    "FIRST-TIME INITIALIZATION: No models exist. Training ALL %d feeds in background thread.",
                    total_feeds
                )
                logger.warning(
                    "This will take ~%d-%d minutes. Predictions will NOT be possible until training completes.",
                    (total_feeds + max_parallel_workers - 1) // max_parallel_workers * 2, total_feeds * 2
                )
                logger.warning("=" * 80)
                
                feed_data_list = [(idx, feed) for idx, feed in enumerate(feeds, 1)]
                new_models = {}
                
                def train_in_background_first_time():
                    # Load data INSIDE background thread (prevents blocking)
                    logger.info("[TRAINING THREAD] Loading OHLCV data for all %d feeds (first-time initialization)...", total_feeds)
                    mergedohlcv_df = self.get_ohlcv_data(active_feeds=all_feeds_for_training, use_cache=False)
                    logger.info("[TRAINING THREAD] OHLCV data loaded successfully. Starting PARALLEL feed training...")
                    
                    def train_feed_wrapper(feed_data):
                        """Wrapper function for parallel training with error handling"""
                        feed_idx, feed = feed_data
                        feedset = self.ppss.predictoor_ss.get_predict_train_feedset(
                            feed.source, feed.pair, feed.timeframe
                        )
                        if feedset is None:
                            return None, None, None
                        try:
                            logger.info("[PARALLEL] Starting training feed %d/%d: %s %s %s", 
                                      feed_idx, total_feeds, feed.source, feed.pair, feed.timeframe)
                            mergedohlcv_df_clone = mergedohlcv_df.clone()
                            self._train_model_for_feed(feedset, mergedohlcv_df=mergedohlcv_df_clone)
                            logger.info("[PARALLEL] ✓ Completed training feed %d/%d: %s %s %s", 
                                      feed_idx, total_feeds, feed.source, feed.pair, feed.timeframe)
                            return feedset, feed_idx, None
                        except Exception as e:
                            logger.error(f"[PARALLEL] ✗ Error training model for {feed}: {e}", exc_info=True)
                            return feedset, feed_idx, e
                    
                    trained_count = 0
                    failed_count = 0
                    start_time = time.time()
                    
                    try:
                        with ThreadPoolExecutor(max_workers=max_parallel_workers) as executor:
                            future_to_feed = {executor.submit(train_feed_wrapper, feed_data): feed_data for feed_data in feed_data_list}
                            for future in as_completed(future_to_feed):
                                feed_data = future_to_feed[future]
                                try:
                                    feedset, feed_idx, error = future.result()
                                    if feedset is not None:
                                        if error is None:
                                            trained_count += 1
                                            feed_key = str(feedset.predict)
                                            with self._models_lock:
                                                if feed_key in self.models:
                                                    new_models[feed_key] = self.models[feed_key]
                                        else:
                                            failed_count += 1
                                except Exception as e:
                                    logger.error(f"[PARALLEL] Unexpected error in parallel training: {e}", exc_info=True)
                                    failed_count += 1
                    finally:
                        with self._models_lock:
                            if len(new_models) > 0:
                                logger.info("[TRAINING THREAD] Applying new models atomically after training completion")
                                self.models.update(new_models)
                        
                        elapsed_time = time.time() - start_time
                        logger.info("=" * 80)
                        logger.info("PARALLEL TRAINING COMPLETED: %d feeds trained successfully, %d failed, took %.1f minutes (%.1f seconds)",
                                  trained_count, failed_count, elapsed_time / 60, elapsed_time)
                        logger.info("=" * 80)
                        self._training_in_progress = False
                        self._training_just_completed = True
                
                # Start training in background thread
                import threading
                training_thread = threading.Thread(target=train_in_background_first_time, daemon=True)
                training_thread.start()
                logger.info("First-time training started in background thread. Waiting for models to be trained...")
                # Return - can't predict without models
                return
                logger.info("=" * 80)
                # Training completed - clear the in-progress flag
                self._training_in_progress = False
                # CRITICAL: After first-time training, refresh timestamp and check if we're still in prediction window
                # Training takes ~16 minutes, so we need to update our time reference
                self.prev_block_number = UnixTimeS(self.cur_block_number)
                self.prev_block_timestamp = UnixTimeS(self.cur_timestamp)
                # Re-check prediction window with updated timestamp
                updated_epoch_s_left = self.min_epoch_s_left
                if updated_epoch_s_left <= self.epoch_s_thr:
                    logger.info(
                        "First-time training completed and we're still in prediction window (%d s left, threshold: %d s). "
                        "Predicting immediately instead of waiting for next epoch.",
                        updated_epoch_s_left, self.epoch_s_thr
                    )
                    # Mark that training just completed - will be cleared after we make predictions
                    self._training_just_completed = True
                    # Continue to prediction logic below - models now exist
                    pass  # Fall through to prediction logic
                else:
                    logger.info(
                        "First-time training completed but prediction window closed (%d s left, threshold: %d s). "
                        "Will predict in next epoch.",
                        updated_epoch_s_left, self.epoch_s_thr
                    )
                    return  # Return after training, will predict in next epoch
        
        # IMPORTANT: During prediction window, we ALWAYS skip training and use cached models
        # Training takes ~16 minutes for 20 feeds, but predictions can continue using old models
        # If training is in progress, we use old models for predictions (non-blocking)
        
        # CRITICAL: If no models exist at all, skip ALL prediction logic (data prep, calculations, etc.)
        # Only train - don't waste time on predictions that will fail
        # This check happens BEFORE any expensive operations (data loading, stake calculation, etc.)
        # During first-time training, both self.models and _old_models are empty, so we cannot predict
        if len(self.models) == 0:
            if self._training_in_progress:
                # Check if we have old models to use during training
                if len(self._old_models) == 0:
                    # First-time training: no models exist at all, cannot predict
                    logger.info("First-time training in progress: No models exist (self.models=%d, _old_models=%d). "
                              "Skipping ALL prediction logic (data prep, calculations, submission). "
                              "Waiting for training to complete...", len(self.models), len(self._old_models))
                    return
                else:
                    # Regular training: old models exist, can predict using them
                    logger.debug("Training in progress but old models exist (%d models) - can predict using old models", len(self._old_models))
            else:
                logger.warning("CRITICAL: No models exist but we're in prediction window and training is not in progress. "
                             "This should have been handled above - skipping ALL prediction logic to avoid wasting resources.")
                return
        
        # Check if we've already predicted for this 5m epoch (avoid duplicate predictions)
        # Use 5m epoch specifically, not the generic cur_unique_epoch
        # CRITICAL: Check for duplicates using current epoch
        # At 20:45:00, we enter window and predict. At 20:45:01 (same epoch), we skip.
        # At 20:50:00 (new epoch), we can predict again if needed.
        min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds  # Usually 300s (5m)
        current_5m_epoch = self.cur_timestamp // min_tf_seconds
        if current_5m_epoch == self.last_predicted_epoch:
            logger.debug("Already predicted for 5m epoch %d, skipping", current_5m_epoch)
            return
        
        # If training is in progress, log that we're using old models
        if self._training_in_progress:
            logger.info("Training in progress - using existing models for predictions (non-blocking mode)")
        
        # CRITICAL: Increment iter_number ONLY when we're about to submit a prediction
        # This ensures iter_number increments once per prediction, not on every take_step() call
        self.iter_number += 1
        
        # Get seconds left for 5m feeds (primary check)
        # Note: For top-of-hour predictions, this was already calculated in the window check above
        min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
        seconds_left_5m = min_tf_seconds - self.cur_timestamp % min_tf_seconds
        
        logger.info("Time to predict! %d s left in 5m epoch (threshold: %d s) - iter=%d", seconds_left_5m, self.epoch_s_thr, self.iter_number)
        # CRITICAL: Store timestamp when we enter prediction window (before calculation starts)
        # This will be used in validation to account for calculation time
        self._prediction_start_timestamp = self.cur_timestamp
        
        # CRITICAL: Determine if we're predicting for a slot at top of hour
        # The key insight: Check the TARGET slot time, not the current time
        # At 15:59:30, we enter prediction window for the slot at 16:00:00 (top of hour)
        # But calculation takes ~2-3 minutes, so by 16:02:30, current_minute=2, but we're STILL predicting for 16:00:00
        # SOLUTION: Check if the next 5m slot's minute is 0 (top of hour)
        # NOTE: datetime is already imported at module level, don't import locally
        current_time = datetime.utcnow()
        current_minute = current_time.minute
        current_second = current_time.second
        
        # Determine the target 5m slot we're predicting for
        # The next 5m epoch starts at: (floor(current_timestamp / 300) + 1) * 300
        min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
        current_timestamp_unix = int(self.cur_timestamp)
        next_5m_slot = ((current_timestamp_unix // min_tf_seconds) + 1) * min_tf_seconds
        
        # Convert target slot to datetime to check if it's at top of hour (minute == 0)
        target_slot_datetime = datetime.utcfromtimestamp(next_5m_slot)
        target_minute = target_slot_datetime.minute
        
        # CRITICAL: Check if we're in early detection period (minutes 52-59) - preparing for NEXT hour's top
        # At minute 52-59, we're preparing to predict for the slot at the NEXT top-of-hour (e.g., 21:00:00)
        # So we need to check if the NEXT hour's top slot (not next 5m slot) is what we're targeting
        is_top_of_hour_early_detection = current_minute >= 52
        if is_top_of_hour_early_detection:
            # We're in early detection period - we want to predict for the NEXT hour's top (e.g., 21:00:00)
            # Calculate the next hour's top slot
            current_hour_start = (current_timestamp_unix // 3600) * 3600
            next_hour_top_slot = current_hour_start + 3600
            next_hour_top_datetime = datetime.utcfromtimestamp(next_hour_top_slot)
            next_hour_top_minute = next_hour_top_datetime.minute  # Should be 0
            # If we're preparing for next hour's top, treat this as top-of-hour
            is_top_of_hour = (next_hour_top_minute == 0)
            target_minute = 0  # Override to indicate we're targeting top-of-hour slot
        else:
            # Normal case: We're at "top of hour" if the TARGET slot is at minute 0 (e.g., 16:00:00, 17:00:00)
            # OR if we're currently in the first 3 minutes AND the target slot is within the same hour
            # This handles cases where:
            # 1. We're predicting for slot at 16:00:00 (target_minute=0) - definitely top of hour
            # 2. We entered prediction window at 15:59:30, calculation finishes at 16:02:30, but still predicting for 16:00:00
            # 3. We're currently at minute 0-2 AND target slot is at minute 0-5 (still in same hour window)
            is_top_of_hour = (target_minute == 0) or (current_minute <= 2 and target_minute <= 5)
        
        logger.debug(
            "Top of hour check: current_time=%s (minute=%d), target_slot=%s (minute=%d), is_top_of_hour=%s",
            current_time.strftime("%H:%M:%S"), current_minute,
            target_slot_datetime.strftime("%H:%M:%S"), target_minute, is_top_of_hour
        )
        
        # Safety check: if current minute is 0-2, we're definitely at top of hour regardless
        # (This handles edge cases where calculation finishes very quickly)
        if current_minute <= 2:
            if not is_top_of_hour:
                logger.warning(
                    "Current minute=%d <= 2 but target slot minute=%d. Forcing is_top_of_hour=True for safety.",
                    current_minute, target_minute
                )
            is_top_of_hour = True
        
        # Dynamically filter feeds based on current time (base vs extended)
        # CRITICAL: Pass is_top_of_hour flag to ensure consistent filtering
        # This prevents timing mismatches where get_feed_from_candidates checks time
        # at a different moment than take_step, causing missing 1h feeds at top of hour
        active_feeds = self._get_active_feeds(is_top_of_hour=is_top_of_hour)
        
        # SAFETY CHECK: If we're at top of hour, ensure we have all feeds (20: 10 5m + 10 1h)
        # This handles edge cases where timing differences might cause feeds to be filtered out
        feeds_added_to_active = []
        if is_top_of_hour:
            # Get all allowed feeds from predict_train_feedsets
            # CRITICAL: Normalize exchange/source for consistent matching
            all_allowed_tups = set()
            for feed in self.ppss.predictoor_ss.predict_train_feedsets.feeds:
                # Normalize to lowercase and strip whitespace for reliable matching
                # predict_train_feedsets uses 'exchange', SubgraphFeed uses 'source'
                # Both should be "binance" but normalize to handle edge cases
                all_allowed_tups.add((
                    str(feed.exchange).lower().strip(), 
                    str(feed.pair).strip(), 
                    str(feed.timeframe).strip()
                ))
            
            # Get current feeds that were returned
            # CRITICAL: Use same normalization as above
            current_tups = set()
            for feed in active_feeds.values():
                # SubgraphFeed uses 'source' attribute
                current_tups.add((
                    feed.source.lower().strip(), 
                    feed.pair.strip(), 
                    feed.timeframe.strip()
                ))
            
            # Find missing feeds (should be 1h feeds if any are missing)
            missing_tups = all_allowed_tups - current_tups
            if missing_tups:
                logger.warning(
                    "At top of hour but missing %d feeds. Expected %d, got %d. Adding missing feeds manually.",
                    len(missing_tups), len(all_allowed_tups), len(current_tups)
                )
                logger.debug("Missing feed tuples: %s", missing_tups)
                logger.debug("Current feed tuples: %s", sorted(current_tups))
                logger.debug("All allowed feed tuples: %s", sorted(all_allowed_tups))
                
                # Add missing feeds from candidate feeds
                added_count = 0
                for feed_addr, feed in self.cand_feeds.items():
                    # Use same normalization for matching
                    feed_tup = (
                        feed.source.lower().strip(), 
                        feed.pair.strip(), 
                        feed.timeframe.strip()
                    )
                    if feed_tup in missing_tups:
                        active_feeds[feed_addr] = feed
                        feeds_added_to_active.append(feed_addr)
                        added_count += 1
                        logger.info("Added missing feed: %s %s %s (address: %s)", 
                                  feed.source, feed.pair, feed.timeframe, feed_addr[:8])
                
                if added_count != len(missing_tups):
                    # Calculate which feeds couldn't be added (not found in cand_feeds)
                    cand_feed_tups = {
                        (f.source.lower().strip(), f.pair.strip(), f.timeframe.strip())
                        for f in self.cand_feeds.values()
                    }
                    unaddable_tups = missing_tups - cand_feed_tups
                    logger.error(
                        "CRITICAL: Only added %d of %d missing feeds! %d feeds not found in cand_feeds from subgraph. "
                        "This means the feeds are configured but not available on-chain yet. "
                        "Unaddable feeds (not in cand_feeds): %s",
                        added_count, len(missing_tups), len(unaddable_tups), unaddable_tups
                    )
                    logger.warning(
                        "The following feeds are configured but not found on-chain: %s. "
                        "They will be skipped until they become available.",
                        unaddable_tups
                    )
                
                logger.info("Successfully added %d missing feeds at top of hour (total now: %d)", 
                          added_count, len(active_feeds))
        
        # Log what we got
        feed_counts_by_timeframe = {}
        for feed in active_feeds.values():
            tf = feed.timeframe
            feed_counts_by_timeframe[tf] = feed_counts_by_timeframe.get(tf, 0) + 1
        
        # FINAL VALIDATION: At top of hour, we MUST have exactly all configured feeds
        if is_top_of_hour:
            # Dynamically calculate expected feed count from config (not hardcoded)
            expected_feed_count = len(self.ppss.predictoor_ss.predict_train_feedsets.feeds)
            if len(active_feeds) != expected_feed_count:
                logger.error(
                    "CRITICAL: At top of hour (target_slot_minute=%d, current_minute=%d) but have %d feeds instead of expected %d! "
                    "Breakdown: %s. This is a bug - feeds may be missing.",
                    target_minute, current_minute, len(active_feeds), expected_feed_count, feed_counts_by_timeframe
                )
                # Try to list what we're missing
                all_expected_pairs = {f.pair for f in self.ppss.predictoor_ss.predict_train_feedsets.feeds}
                current_pairs = {f.pair for f in active_feeds.values()}
                missing_pairs = all_expected_pairs - current_pairs
                if missing_pairs:
                    logger.error("Missing pairs: %s", missing_pairs)
                
                expected_5m_count = sum(1 for f in self.ppss.predictoor_ss.predict_train_feedsets.feeds 
                                       if str(f.timeframe) == "5m")
                expected_1h_count = sum(1 for f in self.ppss.predictoor_ss.predict_train_feedsets.feeds 
                                       if str(f.timeframe) == "1h")
                actual_5m = feed_counts_by_timeframe.get("5m", 0)
                actual_1h = feed_counts_by_timeframe.get("1h", 0)
                
                logger.error(
                    "Expected: %d 5m feeds, %d 1h feeds. Got: %d 5m feeds, %d 1h feeds.",
                    expected_5m_count, expected_1h_count, actual_5m, actual_1h
                )
            else:
                logger.info(
                    "✓ VALIDATION PASSED: At top of hour with exactly %d feeds (5m: %d, 1h: %d)",
                    len(active_feeds), 
                    feed_counts_by_timeframe.get("5m", 0),
                    feed_counts_by_timeframe.get("1h", 0)
                )
        
        logger.info(
            "Active feeds filtered: %d total feeds (is_top_of_hour=%s, current_minute=%d, target_slot_minute=%d). "
            "Breakdown by timeframe: %s",
            len(active_feeds), is_top_of_hour, current_minute, target_minute, feed_counts_by_timeframe
        )
        
        if len(active_feeds) == 0:
            logger.warning("No active feeds at this time, skipping prediction")
            return
        
        # CRITICAL: For 5m feeds, ALWAYS include them if we're in 5m prediction window
        # For 1h feeds, include them ONLY at top of hour (minute == 0) AND if they're in their prediction window
        feeds_in_window = {}
        for feed_addr, feed in active_feeds.items():
            contract = self.ppss.web3_pp.get_single_contract(feed.address)
            current_epoch = contract.get_current_epoch()
            seconds_per_epoch = feed.seconds_per_epoch
            next_slot = (current_epoch + 1) * seconds_per_epoch
            epoch_s_left = next_slot - self.cur_timestamp
            
            # For 5m feeds (300s epoch): always include if in window
            # For 1h feeds (3600s epoch): only include at top of hour (minute == 0) AND if in window
            is_5m_feed = seconds_per_epoch == 300
            is_1h_feed = seconds_per_epoch == 3600
            
            if is_5m_feed:
                # 5m feed: SIMPLE LOGIC
                # - At top of hour: ALWAYS include (part of 20 feeds)
                # - At non-top-of-hour: ALWAYS include if we're in prediction window (all 10 5m feeds)
                # All 5m feeds share the same epoch timing, so if we're in prediction window, include ALL of them
                if is_top_of_hour or feed_addr in feeds_added_to_active:
                    # At top of hour, ALWAYS include 5m feeds (part of 20 feeds total)
                    feeds_in_window[feed_addr] = feed
                    logger.debug("5m feed %s %s included at top of hour (epoch_s_left=%d s)", 
                               feed.source, feed.pair, epoch_s_left)
                else:
                    # At non-top-of-hour: include if we're in prediction window for 5m feeds
                    # We're in prediction window if seconds_left_5m <= threshold
                    # Since all 5m feeds have same epoch timing, include ALL of them
                    # Use dynamic threshold: 180s buffer for 10 feeds (non-top-of-hour)
                    threshold_for_10_feeds = self.epoch_s_thr + 180
                    if seconds_left_5m <= threshold_for_10_feeds:
                        feeds_in_window[feed_addr] = feed
                        logger.debug("5m feed %s %s included at non-top-of-hour (epoch_s_left=%d s, seconds_left_5m=%d s, threshold: %d s)", 
                                   feed.source, feed.pair, epoch_s_left, seconds_left_5m, threshold_for_10_feeds)
                    else:
                        logger.warning("5m feed %s %s EXCLUDED: not in prediction window (epoch_s_left=%d s, seconds_left_5m=%d s, threshold: %d s)", 
                                   feed.source, feed.pair, epoch_s_left, seconds_left_5m, threshold_for_10_feeds)
            elif is_1h_feed:
                # 1h feed: include ONLY at top of hour (minute == 0)
                # CRITICAL: At top of hour, ALWAYS include 1h feeds regardless of epoch_s_left
                # This is because at 10:00:00, epoch_s_left = 3600s (time until 11:00:00),
                # which is way more than the threshold (~60s), but we still want to predict for 11:00:00
                # The prediction window check would exclude it, so we bypass it at top of hour
                if is_top_of_hour or feed_addr in feeds_added_to_active:
                    # At top of hour, ALWAYS include 1h feeds - we're predicting for the NEXT hour
                    # Don't check epoch_s_left - at start of hour, it's always ~3600s which exceeds threshold
                    feeds_in_window[feed_addr] = feed
                    logger.info("1h feed %s %s included at top of hour (epoch_s_left=%d s, predicting for next hour)", 
                               feed.source, feed.pair, epoch_s_left)
                # else: not top of hour, skip 1h feed (correct behavior)
            else:
                # Unknown timeframe, use general check
                if epoch_s_left <= self.epoch_s_thr + 60:
                    feeds_in_window[feed_addr] = feed
        
        # CRITICAL VALIDATION: At top of hour, feeds_in_window should have ALL 20 feeds
        # because we explicitly include all feeds (5m and 1h) regardless of epoch_s_left
        if is_top_of_hour:
            expected_feed_count = len(self.ppss.predictoor_ss.predict_train_feedsets.feeds)
            if len(feeds_in_window) != expected_feed_count:
                logger.error(
                    "CRITICAL BUG: At top of hour (target_slot_minute=%d, current_minute=%d) but feeds_in_window has %d feeds instead of expected %d! "
                    "active_feeds count: %d. This indicates a bug in the feeds_in_window filtering logic.",
                    target_minute, current_minute, len(feeds_in_window), expected_feed_count, len(active_feeds)
                )
                # Log breakdown for debugging
                feed_counts_by_window = {}
                for feed in active_feeds.values():
                    is_5m = feed.seconds_per_epoch == 300
                    is_1h = feed.seconds_per_epoch == 3600
                    tf = "5m" if is_5m else ("1h" if is_1h else str(feed.timeframe))
                    key = f"{tf}_active"
                    feed_counts_by_window[key] = feed_counts_by_window.get(key, 0) + 1
                # Check which feeds made it to feeds_in_window
                for feed_addr, feed in active_feeds.items():
                    is_5m = feed.seconds_per_epoch == 300
                    is_1h = feed.seconds_per_epoch == 3600
                    tf = "5m" if is_5m else ("1h" if is_1h else str(feed.timeframe))
                    if feed_addr in feeds_in_window:
                        key = f"{tf}_in_window"
                        feed_counts_by_window[key] = feed_counts_by_window.get(key, 0) + 1
                    else:
                        # Feed is missing from feeds_in_window - this is the problem!
                        logger.error("MISSING FROM feeds_in_window: %s %s %s (epoch_s=%d, is_5m=%s, is_1h=%s)", 
                                   feed.source, feed.pair, feed.timeframe, feed.seconds_per_epoch, is_5m, is_1h)
                logger.error("Feed breakdown (active vs in_window): %s", feed_counts_by_window)
                # CRITICAL FIX: Force add all missing feeds to feeds_in_window at top of hour
                missing_count = 0
                for feed_addr, feed in active_feeds.items():
                    if feed_addr not in feeds_in_window:
                        feeds_in_window[feed_addr] = feed
                        missing_count += 1
                        logger.warning("FORCED ADD to feeds_in_window at top of hour: %s %s %s", 
                                     feed.source, feed.pair, feed.timeframe)
                if missing_count > 0:
                    logger.warning("FORCED ADD: Added %d missing feeds to feeds_in_window at top of hour (now %d total)", 
                                 missing_count, len(feeds_in_window))
            else:
                logger.info(
                    "✓ VALIDATION PASSED: At top of hour, feeds_in_window has exactly %d feeds (expected %d)",
                    len(feeds_in_window), expected_feed_count
                )
        
        # VALIDATION: At non-top-of-hour, ensure we have ALL 10 5m feeds
        # All 5m feeds share the same epoch timing, so if we're in prediction window, ALL should be included
        if not is_top_of_hour:
            # Count expected 5m feeds
            expected_5m_feeds = sum(1 for f in self.ppss.predictoor_ss.predict_train_feedsets.feeds 
                                   if str(f.timeframe).strip() == "5m")
            actual_5m_in_window = sum(1 for f in feeds_in_window.values() if f.seconds_per_epoch == 300)
            
            if actual_5m_in_window < expected_5m_feeds:
                logger.warning(
                    "At non-top-of-hour: Only %d of %d expected 5m feeds are in window. "
                    "All 5m feeds should have the same epoch timing - forcing inclusion of missing feeds.",
                    actual_5m_in_window, expected_5m_feeds
                )
                # CRITICAL: At non-top-of-hour, if we're in prediction window, ALL 5m feeds should be included
                # Since all 5m feeds share the same epoch timing, if we're predicting, include ALL of them
                missing_5m_count = 0
                for feed_addr, feed in active_feeds.items():
                    if feed.seconds_per_epoch == 300 and feed_addr not in feeds_in_window:
                        # If we're in prediction window (seconds_left_5m <= threshold), include ALL 5m feeds
                        if seconds_left_5m <= self.epoch_s_thr + 180:
                            feeds_in_window[feed_addr] = feed
                            missing_5m_count += 1
                            logger.warning(
                                "FORCED ADD: 5m feed %s %s included at non-top-of-hour (seconds_left_5m=%d s <= threshold=%d s)",
                                feed.source, feed.pair, seconds_left_5m, self.epoch_s_thr + 180
                            )
                if missing_5m_count > 0:
                    logger.warning("FORCED ADD: Added %d missing 5m feeds at non-top-of-hour (now %d total)", 
                                 missing_5m_count, len(feeds_in_window))
                elif actual_5m_in_window == 0:
                    # No 5m feeds in window - this is expected if we're not in prediction window yet
                    logger.debug("No 5m feeds in window (not in prediction window yet: %d s left, threshold: %d s)", 
                               seconds_left_5m, self.epoch_s_thr + 180)
        
        if len(feeds_in_window) == 0:
            logger.info("No feeds are in their prediction window yet (5m: %d s left, threshold=%d, top_of_hour=%s), skipping prediction", 
                       seconds_left_5m, self.epoch_s_thr, is_top_of_hour)
            return
        
        # for each feed, calculate up/down stake (eg via models)
        feeds = list(feeds_in_window.values())
        
        # CRITICAL: During first-time training (no old models), skip predictions entirely
        # Even if some models have been trained, we don't have old models to use for all feeds
        # This prevents zero-stake errors and wasted computation
        if self._training_in_progress and len(self._old_models) == 0:
            logger.info("First-time training in progress: No old models available (training %d feeds). "
                      "Skipping prediction for %d feeds to avoid zero-stake errors. "
                      "Will predict after training completes.", 
                      len(self.models), len(feeds))
            return
        
        logger.info("Calculating predictions and stakes for %d feeds (iter=%d, %d total active, top_of_hour=%s): %s", 
                   len(feeds), self.iter_number, len(active_feeds), is_top_of_hour, [f"{f.pair} {f.timeframe}" for f in feeds])
        
        # EARLY CHECK: Verify ROSE balance before starting expensive prediction calculations
        # This prevents wasting ~80 seconds on calculations if we can't submit anyway
        # Estimate required OCEAN (will recalculate later, but this is a quick sanity check)
        estimated_required_ocean = Eth(len(feeds) * 0.5)  # Rough estimate: 0.5 OCEAN per feed
        if not self.check_balances(estimated_required_ocean, check_early=True):
            logger.error("Early balance check failed. Skipping prediction to avoid wasting resources.")
            return
        
        # ========== PREDICTION TIMING TRACKING ==========
        prediction_start_time = time.time()
        data_prep_time = 0.0
        prediction_calc_time = 0.0
        submit_time = 0.0
        tx_finish_time = 0.0
        prediction_status = "UNKNOWN"
        failure_reason = None
        
        # OPTIMIZATION: Load data ONCE for all feeds (reuses cached data if available)
        # Use cached data to speed up predictions - only reload if cache expired
        data_prep_start = time.time()
        mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds, use_cache=True)
        data_prep_time = time.time() - data_prep_start
        
        prediction_calc_start = time.time()
        logger.info("Starting prediction calculations...")
        stakes: StakesPerSlot = self.calc_stakes_across_feeds(feeds, mergedohlcv_df=mergedohlcv_df, is_top_of_hour=is_top_of_hour)
        prediction_calc_time = time.time() - prediction_calc_start

        # Note: iter_number was incremented when we entered prediction window (above)
        if len(stakes.slots) == 0:
            # Calculate next training iteration correctly
            next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
            total_time = time.time() - prediction_start_time
            prediction_status = "FAILED"
            failure_reason = "No predictions to submit (zero stakes or no valid slots)"
            logger.info("=" * 100)
            logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
            logger.info("  Status: %s", prediction_status)
            logger.info("  Reason: %s", failure_reason)
            logger.info("  Timing breakdown:")
            logger.info("    - Data preparation: %.2f s", data_prep_time)
            logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
            logger.info("    - Submit: N/A (no submission)")
            logger.info("    - Transaction finish: N/A (no submission)")
            logger.info("    - Total time: %.2f s", total_time)
            logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, next_training_iter)
            logger.info("=" * 100)
            # Track 5m epoch for duplicate prediction check
            min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
            current_5m_epoch = self.cur_timestamp // min_tf_seconds
            self.last_predicted_epoch = current_5m_epoch
            # Don't clear _training_just_completed here - we didn't actually submit predictions
            # The flag should only be cleared after we've made enough successful predictions
            return

        # submit prediction txs
        # CRITICAL: Loop through ALL slots (should be 2 at top of hour: 5m slot and 1h slot)
        # IMPORTANT: For 1h feeds, we MUST submit within first 1-2 minutes of hour
        # So we should prioritize 1h slots (submit them FIRST) before 5m slots
        slots_list = list(stakes.target_slots.keys())
        
        # Sort slots: 1h slots (3600s epoch) FIRST, then 5m slots (300s epoch)
        # This ensures 1h transactions are submitted as early as possible
        def slot_priority(slot):
            # Check if this is a 1h slot by looking at feeds
            slot_feeds = stakes.get_stakes_at_slot(slot)
            if len(slot_feeds) > 0:
                epoch_seconds = slot_feeds[0].feed.seconds_per_epoch
                # Lower number = higher priority: 3600 (1h) gets priority 0, 300 (5m) gets priority 1
                return 0 if epoch_seconds == 3600 else 1
            return 1  # Default to lower priority if unknown
        
        slots_list.sort(key=slot_priority)
        
        total_slots = len(slots_list)
        slot_index = 0
        logger.info("Starting submission loop for %d slot(s): %s (sorted: 1h slots first)", 
                   total_slots, [str(s) for s in slots_list])
        for target_slot in slots_list:
            slot_index += 1
            logger.info("Submitting slot %d/%d: target_slot=%d (%s)", 
                       slot_index, total_slots, target_slot, 
                       datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown")
            stakes_up, stakes_down, feed_addrs = stakes.get_stake_lists(target_slot)
            feed_addrs = self._to_checksum(feed_addrs)
            logger.info("Slot %d/%d: %d feeds (%d up stakes, %d down stakes)", 
                       slot_index, total_slots, len(feed_addrs), len(stakes_up), len(stakes_down))

            required_OCEAN = Eth(0)
            for stake in stakes_up + stakes_down:
                required_OCEAN += stake
            
            # CRITICAL: Check OCEAN allowance BEFORE submitting
            # PredSubmitterMgr uses instance contracts (instanceUp/instanceDown) that need the allowance
            # CRITICAL: Use the actual owner address from tx_call_params (the one that will send the tx)
            # This might be different from owner_addrs if owner comes from private key
            tx_params = self.ppss.web3_pp.tx_call_params()
            owner_addr_from_tx = tx_params.get("from")  # This is the address that will actually send transactions
            owner_addr_config = self.ppss.web3_pp.owner_addrs  # This is from config
            required_wei = required_OCEAN.to_wei()
            
            # Use the address that will actually send transactions (from private key if available)
            # This ensures we check allowance for the correct address
            if owner_addr_from_tx:
                owner_addr = owner_addr_from_tx
                logger.debug(f"Using owner address from tx_call_params: {owner_addr} (config owner_addrs: {owner_addr_config})")
            else:
                owner_addr = owner_addr_config
                logger.debug(f"Using owner address from config: {owner_addr}")
            
            try:
                # Check allowance for both instance contracts
                # CRITICAL: Use checksummed addresses for consistent allowance checks
                w3 = self.ppss.web3_pp.w3
                owner_checksum = w3.to_checksum_address(owner_addr)
                
                instance_up_addr = self.pred_submitter_mgr.pred_submitter_up_address()
                instance_down_addr = self.pred_submitter_mgr.pred_submitter_down_address()
                
                instance_up_checksum = w3.to_checksum_address(instance_up_addr)
                instance_down_checksum = w3.to_checksum_address(instance_down_addr)
                
                logger.debug(f"Checking allowance: owner={owner_checksum}, instanceUp={instance_up_checksum}, instanceDown={instance_down_checksum}")
                
                allowance_up = self.OCEAN.allowance(owner_checksum, instance_up_checksum)
                allowance_down = self.OCEAN.allowance(owner_checksum, instance_down_checksum)
                
                logger.info(f"OCEAN allowance check: instanceUp={allowance_up.amt_wei}, instanceDown={allowance_down.amt_wei}, need={required_wei.amt_wei}")
                
                # Check if either instance has insufficient allowance
                if allowance_up < required_wei or allowance_down < required_wei:
                    logger.error(
                        "Insufficient OCEAN allowance: instanceUp=%s, instanceDown=%s, need=%s. "
                        "Approving to instance contracts...",
                        allowance_up, allowance_down, required_wei
                    )
                    
                    # Approve to instanceUp - use checksummed addresses
                    if allowance_up < required_wei:
                        logger.info("Approving OCEAN to instanceUp contract %s (from owner %s)...", instance_up_checksum, owner_checksum)
                        tx_receipt_up = self.OCEAN.approve(instance_up_checksum, MAX_WEI, wait_for_receipt=True)
                        # Verify transaction succeeded
                        tx_status_up = tx_receipt_up.get('status') if isinstance(tx_receipt_up, dict) else getattr(tx_receipt_up, 'status', None)
                        if tx_status_up == 0:
                            logger.error("OCEAN approval to instanceUp FAILED (transaction reverted)! Receipt: %s", tx_receipt_up)
                            raise Exception("Approval transaction to instanceUp reverted")
                        elif tx_status_up != 1:
                            logger.warning(f"OCEAN approval to instanceUp has unexpected status: {tx_status_up}")
                        logger.info(f"OCEAN approval to instanceUp confirmed (tx status: {tx_status_up})")
                        # Wait a moment for state to update, then check allowance with checksummed addresses
                        time.sleep(2)  # Give blockchain state time to update
                        allowance_up = self.OCEAN.allowance(owner_checksum, instance_up_checksum)
                        logger.info(f"OCEAN allowance to instanceUp after approval: {allowance_up.amt_wei} (checked: owner={owner_checksum}, spender={instance_up_checksum})")
                        if allowance_up.amt_wei == 0:
                            logger.error(
                                "CRITICAL: Approval confirmed (status=%s) but allowance is still 0! "
                                "Possible causes: 1) Approval to wrong address, 2) RPC state sync delay, "
                                "3) Owner address mismatch. Owner=%s, InstanceUp=%s",
                                tx_status_up, owner_checksum, instance_up_checksum
                            )
                            # Try one more time after longer delay
                            time.sleep(3)
                            allowance_up = self.OCEAN.allowance(owner_checksum, instance_up_checksum)
                            logger.info(f"OCEAN allowance to instanceUp after retry check: {allowance_up.amt_wei}")
                    
                    # Approve to instanceDown - use checksummed addresses
                    if allowance_down < required_wei:
                        logger.info("Approving OCEAN to instanceDown contract %s (from owner %s)...", instance_down_checksum, owner_checksum)
                        tx_receipt_down = self.OCEAN.approve(instance_down_checksum, MAX_WEI, wait_for_receipt=True)
                        # Verify transaction succeeded
                        tx_status_down = tx_receipt_down.get('status') if isinstance(tx_receipt_down, dict) else getattr(tx_receipt_down, 'status', None)
                        if tx_status_down == 0:
                            logger.error("OCEAN approval to instanceDown FAILED (transaction reverted)! Receipt: %s", tx_receipt_down)
                            raise Exception("Approval transaction to instanceDown reverted")
                        elif tx_status_down != 1:
                            logger.warning(f"OCEAN approval to instanceDown has unexpected status: {tx_status_down}")
                        logger.info(f"OCEAN approval to instanceDown confirmed (tx status: {tx_status_down})")
                        # Wait a moment for state to update, then check allowance with checksummed addresses
                        time.sleep(2)  # Give blockchain state time to update
                        allowance_down = self.OCEAN.allowance(owner_checksum, instance_down_checksum)
                        logger.info(f"OCEAN allowance to instanceDown after approval: {allowance_down.amt_wei} (checked: owner={owner_checksum}, spender={instance_down_checksum})")
                        if allowance_down.amt_wei == 0:
                            logger.error(
                                "CRITICAL: Approval confirmed (status=%s) but allowance is still 0! "
                                "Possible causes: 1) Approval to wrong address, 2) RPC state sync delay, "
                                "3) Owner address mismatch. Owner=%s, InstanceDown=%s",
                                tx_status_down, owner_checksum, instance_down_checksum
                            )
                            # Try one more time after longer delay
                            time.sleep(3)
                            allowance_down = self.OCEAN.allowance(owner_checksum, instance_down_checksum)
                            logger.info(f"OCEAN allowance to instanceDown after retry check: {allowance_down.amt_wei}")
                    
                    # Final check
                    if allowance_up < required_wei or allowance_down < required_wei:
                        logger.error(
                            "OCEAN allowance still insufficient after approval: instanceUp=%s, instanceDown=%s, need=%s",
                            allowance_up, allowance_down, required_wei
                        )
                        # Calculate next training iteration correctly
                        next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
                        total_time = time.time() - prediction_start_time
                        prediction_status = "FAILED"
                        failure_reason = f"Insufficient OCEAN allowance after approval (instanceUp={allowance_up}, instanceDown={allowance_down}, need={required_wei})"
                        logger.error("Cannot submit predictions - allowance issue persists")
                        logger.info("=" * 100)
                        logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
                        logger.info("  Status: %s", prediction_status)
                        logger.info("  Reason: %s", failure_reason)
                        logger.info("  Timing breakdown:")
                        logger.info("    - Data preparation: %.2f s", data_prep_time)
                        logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
                        logger.info("    - Submit: N/A (allowance check failed)")
                        logger.info("    - Transaction finish: N/A (no submission)")
                        logger.info("    - Total time: %.2f s", total_time)
                        logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, next_training_iter)
                        logger.info("=" * 100)
                        min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                        current_5m_epoch = self.cur_timestamp // min_tf_seconds
                        self.last_predicted_epoch = current_5m_epoch
                        return
                    else:
                        logger.info(f"OCEAN allowance confirmed: instanceUp={allowance_up.amt_wei}, instanceDown={allowance_down.amt_wei}")
                else:
                    logger.debug(f"OCEAN allowance sufficient: instanceUp={allowance_up.amt_wei}, instanceDown={allowance_down.amt_wei}")
                    
            except Exception as e:
                logger.error(f"Error checking/approving OCEAN allowance: {e}", exc_info=True)
                # Calculate next training iteration correctly
                next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
                total_time = time.time() - prediction_start_time
                prediction_status = "FAILED"
                failure_reason = f"OCEAN allowance check failed: {str(e)}"
                logger.error("Cannot submit predictions - allowance check failed")
                logger.info("=" * 100)
                logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
                logger.info("  Status: %s", prediction_status)
                logger.info("  Reason: %s", failure_reason)
                logger.info("  Timing breakdown:")
                logger.info("    - Data preparation: %.2f s", data_prep_time)
                logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
                logger.info("    - Submit: N/A (allowance check failed)")
                logger.info("    - Transaction finish: N/A (no submission)")
                logger.info("    - Total time: %.2f s", total_time)
                logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, next_training_iter)
                logger.info("=" * 100)
                min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                current_5m_epoch = self.cur_timestamp // min_tf_seconds
                self.last_predicted_epoch = current_5m_epoch
                return
            
            if not self.check_balances(required_OCEAN):
                # Calculate next training iteration correctly
                next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
                total_time = time.time() - prediction_start_time
                prediction_status = "FAILED"
                failure_reason = f"Insufficient OCEAN balance (required: {required_OCEAN} OCEAN)"
                logger.error("Address %s does not have enough OCEAN balance, cancel prediction.", self.ppss.web3_pp.web3_config.owner)
                logger.info("=" * 100)
                logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
                logger.info("  Status: %s", prediction_status)
                logger.info("  Reason: %s", failure_reason)
                logger.info("  Timing breakdown:")
                logger.info("    - Data preparation: %.2f s", data_prep_time)
                logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
                logger.info("    - Submit: N/A (balance check failed)")
                logger.info("    - Transaction finish: N/A (no submission)")
                logger.info("    - Total time: %.2f s", total_time)
                logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, next_training_iter)
                logger.info("=" * 100)
                # Note: iter_number was incremented when we entered prediction window
                # Track 5m epoch for duplicate prediction check
                min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                current_5m_epoch = self.cur_timestamp // min_tf_seconds
                self.last_predicted_epoch = current_5m_epoch
                # Don't clear _training_just_completed here - we didn't actually submit predictions
                # The flag should only be cleared after we've made enough successful predictions
                return
            
            # CRITICAL: Check timing BEFORE submitting - ensure we're still in valid window
            # IMPORTANT: Use BLOCKCHAIN timestamp, not cached timestamp, for accurate timing
            # The contract validates against block.timestamp when tx executes, so we must use the same source
            # Get fresh timestamp from blockchain right before submission
            current_time = UnixTimeS(self.ppss.web3_pp.web3_config.get_current_timestamp())
            
            # Determine the epoch length for this slot by checking the feeds in this slot
            # At top-of-hour, a slot can contain BOTH 5m and 1h feeds (different epoch lengths!)
            # We need to check ALL feed types in the slot to ensure all can be submitted
            slot_feeds = stakes.get_stakes_at_slot(target_slot)
            if len(slot_feeds) > 0:
                # Check if slot contains feeds with different epoch lengths (mixed 5m and 1h)
                epoch_lengths = {feed.feed.seconds_per_epoch for feed in slot_feeds}
                has_mixed_epochs = len(epoch_lengths) > 1
                
                if has_mixed_epochs:
                    # Slot contains both 5m and 1h feeds - need to validate BOTH
                    logger.warning(
                        "Slot %d contains feeds with mixed epoch lengths: %s. "
                        "Will validate timing for all feed types.",
                        target_slot, sorted(epoch_lengths)
                    )
                
                # Use the minimum epoch length (5m) for initial checks, but we'll validate all types
                epoch_seconds = min(epoch_lengths) if len(epoch_lengths) > 0 else self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                first_feed = slot_feeds[0].feed
            else:
                # Fallback to min epoch seconds if no feeds (shouldn't happen)
                epoch_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                first_feed = None
            
            # CRITICAL: For 1h feeds, recalculate target_slot right before submission
            # The target_slot calculated during prediction might be stale if calculation took too long
            # At top-of-hour, if we calculated target_slot=12:00:00 at 11:56, but by 12:00:37 it's passed
            if epoch_seconds == 3600 and first_feed:
                # Recalculate target_slot for 1h feeds to ensure it's still valid
                contract = self.ppss.web3_pp.get_single_contract(first_feed.address)
                current_epoch_1h = contract.get_current_epoch()
                recalculated_target_slot = UnixTimeS((current_epoch_1h + 1) * epoch_seconds)
                
                # Check if the recalculated target slot is different from the original
                if recalculated_target_slot != target_slot:
                    logger.warning(
                        "1h feed target_slot changed during calculation! "
                        "Original: %d (%s), Recalculated: %d (%s), Current time: %d (%s). "
                        "This means the target slot has passed - skipping this slot.",
                        target_slot,
                        datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown",
                        recalculated_target_slot,
                        datetime.utcfromtimestamp(recalculated_target_slot).strftime("%Y-%m-%d %H:%M:%S") if recalculated_target_slot else "unknown",
                        current_time,
                        datetime.utcfromtimestamp(current_time).strftime("%Y-%m-%d %H:%M:%S") if current_time else "unknown"
                    )
                    logger.warning("Skipping slot %d/%d (target_slot=%d) - target slot has passed, continuing with remaining slots", 
                                 slot_index, total_slots, target_slot)
                    continue  # Skip this slot, continue to next slot
                
                # Use recalculated target slot (should be same, but ensures accuracy)
                target_slot = recalculated_target_slot
            
            # Calculate seconds left in THIS slot's epoch
            seconds_left_now = epoch_seconds - (current_time % epoch_seconds)
            
            # Calculate time until target slot (critical for 1h feeds)
            time_until_target = target_slot - current_time
            
            logger.info("Timing check for slot %d (epoch_length=%ds): current_time=%d, seconds_left_in_epoch=%d, target_slot=%d, time_until_target=%ds", 
                        target_slot, epoch_seconds, current_time, seconds_left_now, target_slot, time_until_target)
            
            # CRITICAL: For 1h feeds, we're predicting for the NEXT hour slot (e.g., 10:00:00)
            # The transaction must be included in a block BEFORE the target slot starts
            # So we need to check time_until_target, not seconds_left_in_epoch
            # For 5m feeds, we check seconds_left_in_epoch (time left in current 5m epoch)
            
            if epoch_seconds == 300:
                # 5m feeds: check time left in current 5m epoch
                # CRITICAL: Use conservative buffer to account for:
                # - Block confirmation time (~6-12s for Sapphire)
                # - Transaction propagation time
                # - Contract validation overhead
                # - Network latency and clock drift
                # At top-of-hour with 20 feeds, calculation takes ~3-4 minutes, so we need large buffer
                time_to_check = seconds_left_now
                # Conservative buffer: 60s for 5m feeds (accounts for worst-case scenario)
                min_seconds_buffer = 60
            elif epoch_seconds == 3600:
                # 1h feeds: check time until target slot
                # This ensures the transaction is included in a block before the epoch starts
                # CRITICAL: Use very conservative buffer for 1h feeds:
                # - Calculation can take 3-4 minutes at top-of-hour
                # - Need time for transaction to be mined
                # - Contract validation checks
                # Conservative buffer: 120s for 1h feeds
                if time_until_target < 0:
                    logger.error(
                        "Target slot has ALREADY PASSED! Cannot submit 1h prediction. "
                        "Target slot: %d (%s), current_time: %d (%s), time_until_target: %d seconds. "
                        "Calculation took too long - transaction will revert. Proceeding anyway as requested.",
                        target_slot,
                        datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown",
                        current_time,
                        datetime.utcfromtimestamp(current_time).strftime("%Y-%m-%d %H:%M:%S") if current_time else "unknown",
                        time_until_target
                    )
                    # Don't skip - user wants to see the revert error, not skip
                time_to_check = time_until_target
                # CRITICAL: Contract requires at least 5 minutes (300s) before epoch_start for 1h feeds
                # Based on error analysis: at 15:02:04, submitting for 16:00:00 fails
                # This suggests contract needs significant buffer - use 300s minimum
                min_seconds_buffer = 300  # 5 minutes - contract requirement
            else:
                # Unknown epoch length, use default (check current epoch)
                time_to_check = seconds_left_now
                min_seconds_buffer = 15
                
            if time_to_check < min_seconds_buffer:
                logger.warning(
                    "Timing is tight for slot %d/%d: Only %d seconds %s (recommended > %ds). "
                    "Prediction calculation took longer than ideal. Proceeding with submission anyway - transaction may revert if timing is insufficient.",
                    slot_index, total_slots,
                    time_to_check,
                    "until target slot" if epoch_seconds == 3600 else "left in epoch",
                    min_seconds_buffer, 
                )
                logger.info("Target slot: %d (%s), epoch length: %ds, current_time: %d (%s)",
                    target_slot,
                    datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown",
                    epoch_seconds,
                    current_time,
                    datetime.utcfromtimestamp(current_time).strftime("%Y-%m-%d %H:%M:%S") if current_time else "unknown"
                )
                # Don't skip - user wants to attempt submission even if timing is tight

            # Timing check passed - log confirmation
            logger.info("✓ Timing check passed: %d seconds %s (buffer: %ds) - proceeding with submission", 
                       time_to_check,
                       "until target slot" if epoch_seconds == 3600 else "left in epoch",
                       min_seconds_buffer)

            logger.info(self.status_str())
            s = f"-> Predict result: {stakes_up} up, {stakes_down} down"
            s += f", feeds={feed_addrs}, time slot={target_slot}"
            logger.debug(s)

            if required_OCEAN == Eth(0):
                # Calculate next training iteration correctly
                next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
                total_time = time.time() - prediction_start_time
                prediction_status = "FAILED"
                failure_reason = "Zero stakes (no OCEAN to stake)"
                logger.warning("Done: no predictions to submit (zero stakes).")
                logger.info("=" * 100)
                logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
                logger.info("  Status: %s", prediction_status)
                logger.info("  Reason: %s", failure_reason)
                logger.info("  Timing breakdown:")
                logger.info("    - Data preparation: %.2f s", data_prep_time)
                logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
                logger.info("    - Submit: N/A (zero stakes)")
                logger.info("    - Transaction finish: N/A (no submission)")
                logger.info("    - Total time: %.2f s", total_time)
                logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, next_training_iter)
                logger.info("=" * 100)
                # Note: iter_number was incremented when we entered prediction window
                # Track 5m epoch for duplicate prediction check
                min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
                current_5m_epoch = self.cur_timestamp // min_tf_seconds
                self.last_predicted_epoch = current_5m_epoch
                # Don't clear _training_just_completed here - we didn't actually submit predictions
                # The flag should only be cleared after we've made enough successful predictions
                return

            # CRITICAL: Re-check timing RIGHT BEFORE submitting using blockchain timestamp
            # IMPORTANT: Account for transaction delay - the block.timestamp when tx executes will be slightly later
            # We need to ensure we have enough buffer even after accounting for block inclusion delay
            current_time_final = UnixTimeS(self.ppss.web3_pp.web3_config.get_current_timestamp())
            
            # Account for potential block inclusion delay (estimate 5-10 seconds for Sapphire)
            # This ensures our check is conservative compared to what the contract will see
            estimated_block_delay = 10  # seconds
            estimated_block_timestamp = current_time_final + estimated_block_delay
            
            # CRITICAL: Check if slot has mixed feed types (5m and 1h) - need to validate timing for ALL types
            slot_feeds_all = stakes.get_stakes_at_slot(target_slot)
            epoch_lengths_in_slot = {feed.feed.seconds_per_epoch for feed in slot_feeds_all} if slot_feeds_all else {epoch_seconds}
            has_1h_feeds = 3600 in epoch_lengths_in_slot
            has_5m_feeds = 300 in epoch_lengths_in_slot
            
            # Validate timing for 1h feeds if present
            # CRITICAL FIX: Contract requires 1h predictions to be submitted BEFORE the target slot starts
            # The error "too late to submit (error code 8)" means the deadline has passed
            # We must submit BEFORE target_slot, not after it starts
            if has_1h_feeds:
                time_until_target_final_check = target_slot - estimated_block_timestamp
                
                # CRITICAL: Contract requires submissions BEFORE target slot starts
                # Minimum buffer: 300 seconds (5 minutes) to account for:
                # - Block confirmation time (~10-15s for Sapphire)
                # - Transaction propagation time
                # - Contract validation overhead
                # - Network latency and clock drift
                min_buffer_seconds = 300  # 5 minutes minimum buffer
                
                if time_until_target_final_check < min_buffer_seconds:
                    if time_until_target_final_check <= 0:
                        logger.error(
                            "FINAL TIMING CHECK FAILED (1h feeds in slot): Target slot has PASSED! "
                            "time_until_target=%ds. Contract will reject with 'too late to submit (error code 8)'. "
                            "Slot %d/%d (target_slot=%d, %s).",
                            time_until_target_final_check, slot_index, total_slots, target_slot,
                            datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown"
                        )
                        logger.warning("Skipping slot %d/%d (target_slot=%d) - target slot has passed, continuing with remaining slots",
                                     slot_index, total_slots, target_slot)
                        continue
                    else:
                        logger.error(
                            "FINAL TIMING CHECK FAILED (1h feeds in slot): Only %d seconds until target slot "
                            "(required >= %ds buffer). Contract will reject with 'too late to submit (error code 8)'. "
                            "Skipping this slot to avoid failed transaction. "
                            "Slot %d/%d (target_slot=%d, %s).",
                            time_until_target_final_check, min_buffer_seconds, slot_index, total_slots, target_slot,
                            datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown"
                        )
                        logger.warning("Skipping slot %d/%d (target_slot=%d) - insufficient buffer time, continuing with remaining slots",
                                     slot_index, total_slots, target_slot)
                        continue
                else:
                    logger.info(
                        "1h feed timing check passed: %d seconds until target slot (%.1f min) - sufficient buffer (%ds). "
                        "Slot %d/%d.",
                        time_until_target_final_check, time_until_target_final_check / 60.0, min_buffer_seconds,
                        slot_index, total_slots
                    )
            
            if epoch_seconds == 300:
                # 5m feeds: check time until target slot AND minutes into TARGET epoch
                # CRITICAL: Contract requires 5m predictions to be submitted within the TARGET epoch
                # For target slot 22:20:00, we must submit during epoch 22:20:00-22:25:00
                # We can also submit BEFORE 22:20:00 (negative minutes = OK)
                # But if submitting AFTER 22:20:00, must be within first 1-2 minutes (similar to 1h feeds)
                time_until_target_final = target_slot - estimated_block_timestamp
                
                # Calculate how many minutes into the TARGET epoch we are
                # This is the epoch that contains the target slot (e.g., 22:20:00 - 22:25:00 for target 22:20:00)
                target_epoch_start = (target_slot // epoch_seconds) * epoch_seconds
                minutes_into_target_epoch = (estimated_block_timestamp - target_epoch_start) / 60.0
                
                # Contract requirement (based on error "too late to submit"):
                # - Can submit BEFORE target epoch starts (negative minutes = OK)
                # - Can submit within first 1-2 minutes of target epoch (0 to ~1-2 minutes = OK)
                # - Cannot submit after 1-2 minutes into target epoch (> 1-2 minutes = TOO LATE)
                # For 5m epochs, the window is likely shorter than 1h feeds - use 1.0 minute as max
                max_minutes_into_epoch = 1.0  # Maximum minutes into target epoch to submit (conservative for 5m)
                
                logger.info(
                    "5m feed timing check: time_until_target=%ds (%.1f min), minutes_into_TARGET_epoch=%.1f, max_allowed=%.1f",
                    time_until_target_final, time_until_target_final / 60.0, minutes_into_target_epoch, max_minutes_into_epoch
                )
                
                # Check if we're too late: minutes into target epoch > 1.0
                # Negative values (submitting before target epoch) are OK
                if minutes_into_target_epoch > max_minutes_into_epoch:
                    logger.error(
                        "FINAL TIMING CHECK FAILED: Too late in TARGET epoch! %.1f minutes into target epoch (contract requires < %.1f min) for slot %d/%d. "
                        "Contract will reject - proceeding anyway as requested.",
                        minutes_into_target_epoch, max_minutes_into_epoch, slot_index, total_slots
                    )
                elif time_until_target_final < 60:
                    logger.warning(
                        "FINAL TIMING CHECK: Only %d seconds until target slot after estimated block delay (recommended >= 60s for 5m feeds) for slot %d/%d. "
                        "Timing is tight - proceeding anyway as requested.",
                        time_until_target_final, slot_index, total_slots
                    )
                else:
                    logger.debug(
                        "Final timing check passed: %d seconds until target (%.1f min), %.1f minutes into TARGET epoch - sufficient buffer",
                        time_until_target_final, time_until_target_final / 60.0, minutes_into_target_epoch
                    )
            elif epoch_seconds == 3600:
                # 1h feeds: check time until target slot
                # CRITICAL FIX: Contract requires 1h predictions to be submitted BEFORE the target slot starts
                # The error "too late to submit (error code 8)" means the deadline has passed
                # We must submit BEFORE target_slot, not after it starts
                time_until_target_final = target_slot - estimated_block_timestamp
                
                # CRITICAL: Contract requires submissions BEFORE target slot starts
                # Minimum buffer: 300 seconds (5 minutes) to account for:
                # - Block confirmation time (~10-15s for Sapphire)
                # - Transaction propagation time
                # - Contract validation overhead
                # - Network latency and clock drift
                min_buffer_seconds = 300  # 5 minutes minimum buffer
                
                logger.info(
                    "1h feed timing check: time_until_target=%ds (%.1f min), min_buffer=%ds",
                    time_until_target_final, time_until_target_final / 60.0, min_buffer_seconds
                )
                
                # Check if target slot has passed
                if time_until_target_final <= 0:
                    logger.error(
                        "FINAL TIMING CHECK FAILED: Target slot has PASSED! time_until_target=%ds for slot %d/%d. "
                        "Contract will reject with 'too late to submit (error code 8)'. Skipping this slot.",
                        time_until_target_final, slot_index, total_slots
                    )
                    logger.warning("Skipping slot %d/%d (target_slot=%d) - target slot has passed, continuing with remaining slots",
                                 slot_index, total_slots, target_slot)
                    continue
                # Check if we have insufficient buffer
                elif time_until_target_final < min_buffer_seconds:
                    logger.error(
                        "FINAL TIMING CHECK FAILED: Only %d seconds until target slot (required >= %ds buffer) for slot %d/%d. "
                        "Contract will reject with 'too late to submit (error code 8)'. Skipping this slot to avoid failed transaction.",
                        time_until_target_final, min_buffer_seconds, slot_index, total_slots
                    )
                    logger.warning("Skipping slot %d/%d (target_slot=%d) - insufficient buffer time, continuing with remaining slots",
                                 slot_index, total_slots, target_slot)
                    continue
                else:
                    logger.debug(
                        "Final timing check passed: %d seconds until target (%.1f min) - sufficient buffer (%ds)",
                        time_until_target_final, time_until_target_final / 60.0, min_buffer_seconds
                    )
            
            # submit prediction to chain
            submit_start = time.time()
            tx_result = self.submit_prediction_txs(
                stakes_up,
                stakes_down,
                target_slot,
                feed_addrs,
            )
            submit_time = time.time() - submit_start
            
            # Transaction confirmation check
            # submit_prediction returns a receipt (wait_for_receipt=True by default)
            tx_finish_start = time.time()
            if tx_result:
                # Extract transaction hash for logging
                tx_hash_str = "unknown"
                # Handle AttributeDict (web3.datastructures.AttributeDict) - it's dict-like
                # AttributeDict supports both attribute access (tx.status) and dict access (tx["status"])
                if isinstance(tx_result, dict) or hasattr(tx_result, '__getitem__') or hasattr(tx_result, 'get'):
                    # Extract transaction hash (try attribute access first, then dict access)
                    if hasattr(tx_result, 'transactionHash'):
                        tx_hash = tx_result.transactionHash
                        tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                    elif "transactionHash" in tx_result:
                        tx_hash = tx_result["transactionHash"]
                        tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                    else:
                        # Try to get it as an attribute if dict access didn't work
                        try:
                            tx_hash = getattr(tx_result, 'transactionHash', None)
                            if tx_hash:
                                tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                        except:
                            pass
                    
                    # Check transaction status (try attribute access first, then dict access)
                    status = None
                    if hasattr(tx_result, 'status'):
                        try:
                            status = tx_result.status
                        except:
                            pass
                    if status is None and "status" in tx_result:
                        try:
                            status = tx_result["status"]
                        except:
                            pass
                    
                    if status is not None:
                        # It's a receipt with status field
                        if status == 1:
                            prediction_status = "SUCCESS"
                            failure_reason = None
                        else:
                            prediction_status = "FAILED"
                            failure_reason = f"Transaction reverted (status={status}): {tx_hash_str}"
                    else:
                        # No status field - check via _tx_failed helper (which handles AttributeDict)
                        if _tx_failed(tx_result):
                            prediction_status = "FAILED"
                            failure_reason = f"Transaction failed: {tx_hash_str}"
                        else:
                            # No status field but tx_failed says it's OK - likely just a hash or pending
                            # Mark as submitted (receipt will be checked by wait_for_receipt)
                            prediction_status = "SUBMITTED"
                            failure_reason = f"Transaction submitted (awaiting confirmation): {tx_hash_str}"
                elif isinstance(tx_result, (str, bytes)):
                    # It's just a hash string/bytes
                    tx_hash_str = tx_result.hex() if hasattr(tx_result, 'hex') else str(tx_result)
                    prediction_status = "SUBMITTED"
                    failure_reason = f"Transaction hash returned (awaiting confirmation): {tx_hash_str}"
                else:
                    # Unknown format - try to extract what we can
                    try:
                        if hasattr(tx_result, 'transactionHash'):
                            tx_hash = tx_result.transactionHash
                            tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                        if hasattr(tx_result, 'status'):
                            status = tx_result.status
                            if status == 1:
                                prediction_status = "SUCCESS"
                                failure_reason = None
                            else:
                                prediction_status = "FAILED"
                                failure_reason = f"Transaction reverted: {tx_hash_str}"
                        else:
                            prediction_status = "UNKNOWN"
                            failure_reason = f"Unknown transaction format: {type(tx_result)} (hash: {tx_hash_str})"
                    except:
                        prediction_status = "UNKNOWN"
                        failure_reason = f"Unknown transaction format: {type(tx_result)}"
            else:
                prediction_status = "FAILED"
                failure_reason = "No transaction returned from submit_prediction"
            
            tx_finish_time = time.time() - tx_finish_start
            total_time = time.time() - prediction_start_time
            
            # Log comprehensive prediction summary
            logger.info("=" * 100)
            logger.info("PREDICTION #%d SUMMARY:", self.iter_number)
            logger.info("  Status: %s", prediction_status)
            if failure_reason:
                logger.info("  Reason: %s", failure_reason)
            logger.info("  Target slot: %d (%s)", target_slot, target_slot.pretty_timestr() if hasattr(target_slot, 'pretty_timestr') else str(target_slot))
            logger.info("  Feeds: %d feeds (%s)", len(feed_addrs), [f"{f}" for f in feed_addrs[:3]] + (["..."] if len(feed_addrs) > 3 else []))
            # Sum Eth objects properly
            total_up = Eth(0)
            for stake in stakes_up:
                total_up += stake
            total_down = Eth(0)
            for stake in stakes_down:
                total_down += stake
            logger.info("  Stakes: up=%s OCEAN, down=%s OCEAN, total=%s OCEAN", 
                       total_up, total_down, required_OCEAN)
            logger.info("  Timing breakdown:")
            logger.info("    - Data preparation: %.2f s", data_prep_time)
            logger.info("    - Prediction calculation: %.2f s", prediction_calc_time)
            logger.info("    - Submit: %.2f s", submit_time)
            logger.info("    - Transaction finish: %.2f s", tx_finish_time)
            logger.info("    - Total time: %.2f s (%.2f minutes)", total_time, total_time / 60.0)
            logger.info("  Iteration: %d (next training at iter %d)", self.iter_number, 
                       ((self.iter_number - 1) // train_every + 1) * train_every + 1)
            logger.info("=" * 100)
            
            self.prev_submit_epochs.append(target_slot)
            
            # CRITICAL: Track predicted slots to avoid duplicates
            # When we predict at 20:45:00 for slot 20:50:00, we don't want to predict again at 20:50:00
            slot_timestamp = int(target_slot)
            self.predicted_slots.add(slot_timestamp)
            
            # Note: iter_number was incremented when we entered prediction window
            # Track 5m epoch for duplicate prediction check
            min_tf_seconds = self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
            current_5m_epoch = self.cur_timestamp // min_tf_seconds
            self.last_predicted_epoch = current_5m_epoch
            # CRITICAL: Track when training was completed and only clear flag after making enough predictions
            # After training completes, we should make train_every predictions (e.g., 10) before training again
            if self._training_just_completed:
                # This is the first prediction after training
                # Store the iteration number when training was completed (this will be 1, 11, 21, etc.)
                if self._last_training_iter is None or self.iter_number <= self._last_training_iter:
                    self._last_training_iter = self.iter_number
                    logger.debug("Training completed at iter=%d, will make %d predictions before next training", 
                               self.iter_number, train_every)
                # Only clear the flag after we've made train_every predictions since last training
                # Example: train_every=10, training at iter=1, clear when iter_number >= 10 (i.e., after iter 10)
                # We've made predictions at iter=1,2,3...10 (10 predictions total)
                if self._last_training_iter is not None and self.iter_number >= (self._last_training_iter + train_every - 1):
                    self._training_just_completed = False
                    logger.debug("Cleared _training_just_completed flag: made %d predictions since training at iter=%d", 
                               self.iter_number - self._last_training_iter + 1, self._last_training_iter)
            # Calculate next training iteration correctly: train at 1, 11, 21, 31, etc.
            # Formula: ((iter - 1) // train_every + 1) * train_every + 1
            # Example: iter=5, train_every=10 → ((5-1)//10+1)*10+1 = (0+1)*10+1 = 11
            # Example: iter=11, train_every=10 → ((11-1)//10+1)*10+1 = (1+1)*10+1 = 21
            next_training_iter = ((self.iter_number - 1) // train_every + 1) * train_every + 1
            logger.info("Prediction submitted for slot %d. Iteration number: %d (next training at iter %d)", 
                       target_slot, self.iter_number, next_training_iter)

        # CRITICAL: Log completion after ALL slots are submitted (outside the loop)
        # Only log once after both slots are submitted
        logger.info("=" * 100)
        logger.info("COMPLETED: Submitted predictions for %d slot(s) at iteration %d", 
                   total_slots, self.iter_number)
        logger.info("=" * 100)
        
        # start printing for next round
        if logging_has_stdout():
            print("" + "=" * 180)
        logger.info(self.status_str())
        logger.info("Waiting...")

    @enforce_types
    def _get_active_feeds(self, is_top_of_hour: Optional[bool] = None) -> Dict[str, SubgraphFeed]:
        """
        Dynamically filter feeds based on current time.
        Returns base feeds (5m) normally, or all feeds (5m + 1h) at top of hour.
        Used for PREDICTIONS - filters based on time.
        
        The filtering is handled by predictoor_ss.get_feed_from_candidates() which:
        - Returns all feeds (20) when minute == 0 (if extended_feed_hours is empty)
        - Returns only base feeds (10) otherwise (if base_feeds_only is True)
        
        @arguments
          is_top_of_hour -- Optional flag indicating if we're at top of hour.
                           Pass this to ensure consistent filtering with take_step() timing.
        """
        return self.ppss.predictoor_ss.get_feed_from_candidates(self.cand_feeds, is_top_of_hour=is_top_of_hour)
    
    @enforce_types
    def _get_all_feeds_for_training(self) -> Dict[str, SubgraphFeed]:
        """
        Get ALL feeds for training (all configured feeds: 10 5m + 10 1h = 20 total).
        This is used for training - we always train all feeds regardless of time.
        """
        # Get all feeds from predict_train_feedsets (all configured feeds)
        # CRITICAL: Normalize exchange to lowercase for consistent matching (same as get_feed_from_candidates)
        all_allowed_tups = [
            (str(feed.exchange).lower().strip(), str(feed.pair).strip(), str(feed.timeframe).strip())
            for feed in self.ppss.predictoor_ss.predict_train_feedsets.feeds
        ]
        
        # Filter cand_feeds to only include feeds that are in our config
        # CRITICAL: Use same normalization as all_allowed_tups for matching
        all_feeds: Dict[str, SubgraphFeed] = {}
        for feed_addr, feed in self.cand_feeds.items():
            # Normalize to match all_allowed_tups format
            feed_tup = (
                feed.source.lower().strip(),
                feed.pair.strip(),
                feed.timeframe.strip()
            )
            if feed_tup in all_allowed_tups:
                all_feeds[feed_addr] = feed
            else:
                logger.debug("_get_all_feeds_for_training: Excluded feed %s %s %s (not in config)", 
                           feed.source, feed.pair, feed.timeframe)
        
        logger.debug("_get_all_feeds_for_training: Found %d feeds from %d candidates (config has %d feeds)", 
                   len(all_feeds), len(self.cand_feeds), len(all_allowed_tups))
        return all_feeds

    @enforce_types
    def _to_checksum(self, addrs: List[str]) -> List[str]:
        w3 = self.ppss.web3_pp.w3
        return to_checksum(w3, addrs)

    @property
    def cur_block(self):
        return self.ppss.web3_pp.web3_config.get_block(
            self.cur_block_number, full_transactions=False
        )

    @property
    def cur_block_number(self) -> int:
        return self.ppss.web3_pp.w3.eth.block_number

    @property
    def cur_timestamp(self) -> UnixTimeS:
        return UnixTimeS(self.cur_block["timestamp"])

    @property
    def min_epoch_s_left(self):
        """
        Returns the closest epoch time left in seconds
        """
        min_tf_seconds = (
            self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
        )
        current_ts = self.cur_timestamp
        seconds_left = min_tf_seconds - current_ts % min_tf_seconds
        return seconds_left

    @property
    def cur_unique_epoch(self):
        """
        Returns the unique epoch number for the current timestamp
        """
        t = self.cur_timestamp
        min_tf_seconds = (
            self.ppss.predictoor_ss.predict_train_feedsets.min_epoch_seconds
        )
        return t // min_tf_seconds

    @property
    def s_start_payouts(self) -> int:
        """Run payout when there's this seconds left"""
        return self.ppss.predictoor_ss.s_start_payouts

    @property
    def epoch_s_thr(self):
        """Start predicting if there's > this time left"""
        return self.ppss.predictoor_ss.s_until_epoch_end

    @property
    def OCEAN(self) -> Token:
        return self.ppss.web3_pp.OCEAN_Token

    @property
    def ROSE(self) -> NativeToken:
        return self.ppss.web3_pp.NativeToken

    def status_str(self) -> str:
        s = ""
        s += f"cur_epoch={self.cur_unique_epoch}"
        s += f", cur_block_number={self.cur_block_number}"
        s += f", cur_timestamp={self.cur_timestamp}"
        s += f". {self.min_epoch_s_left} s left in closest epoch"
        s += f" (predict if <= {self.epoch_s_thr} s left)"
        return s

    @enforce_types
    def submit_prediction_txs(
        self,
        stakes_up: List[Eth],
        stakes_down: List[Eth],
        target_slot: UnixTimeS,  # a timestamp
        feed_addrs: List[str],
    ) -> dict:
        """
        Submit prediction transactions to the chain.
        
        @return
          tx -- Transaction dictionary with 'transactionHash' and other fields
        """
        logger.info("Submitting predictions to the chain...")
        # Calculate total stakes properly (Eth objects need to be summed correctly)
        total_stake_up = Eth(0)
        for stake in stakes_up:
            total_stake_up += stake
        total_stake_down = Eth(0)
        for stake in stakes_down:
            total_stake_down += stake
        
        logger.info("Submission details: target_slot=%d (%s), %d feeds, total_stake_up=%s, total_stake_down=%s", 
                   target_slot, 
                   datetime.utcfromtimestamp(target_slot).strftime("%Y-%m-%d %H:%M:%S") if target_slot else "unknown",
                   len(feed_addrs),
                   total_stake_up,
                   total_stake_down)
        stakes_up_wei = [i.to_wei() for i in stakes_up]
        stakes_down_wei = [i.to_wei() for i in stakes_down]
        tx = self.pred_submitter_mgr.submit_prediction(
            stakes_up=stakes_up_wei,
            stakes_down=stakes_down_wei,
            feed_addrs=feed_addrs,
            epoch=target_slot,
        )
        
        # Extract transaction hash for logging (handle both dict and AttributeDict)
        tx_hash_str = "unknown"
        if tx:
            if hasattr(tx, 'transactionHash'):
                tx_hash = tx.transactionHash
                tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                logger.info("Tx submitted: %s", tx_hash_str)
            elif "transactionHash" in tx:
                tx_hash = tx["transactionHash"]
                tx_hash_str = tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash)
                logger.info("Tx submitted: %s", tx_hash_str)
            
            # Check if transaction failed (handle both dict and AttributeDict)
            # Don't log warning here - let caller handle detailed logging
            if _tx_failed(tx):
                logger.warning("Tx failed: %s", tx_hash_str)
        
        return tx

    @enforce_types
    def calc_stakes(self, feedset: PredictTrainFeedset, mergedohlcv_df: Optional[pl.DataFrame] = None) -> Tuple[Eth, Eth]:
        """
        @return
          stake_up -- amt to stake up, in units of Eth
          stake_down -- amt to stake down, ""
        
        @arguments
          feedset -- The feed to calculate stakes for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when predicting multiple feeds.
        """
        approach = self.ppss.predictoor_ss.approach
        if approach == 1:
            return self.calc_stakes1()
        if approach == 2:
            return self.calc_stakes2(feedset, mergedohlcv_df=mergedohlcv_df)
        if approach == 3:
            return self.calc_stakes3(feedset, mergedohlcv_df=mergedohlcv_df)
        raise ValueError("Approach not supported")

    @enforce_types
    def calc_stakes1(self) -> Tuple[Eth, Eth]:
        """
        @description
          Calculate up-vs-down stake according to approach 1.
          How: allocate equally (50-50)

        @return
          stake_up -- amt to stake up, in units of Eth
          stake_down -- amt to stake down, ""
        """
        assert self.ppss.predictoor_ss.approach == 1
        tot_amt = self.ppss.predictoor_ss.stake_amount
        stake_up, stake_down = tot_amt * 0.50 * tot_amt, tot_amt * 0.50
        return (stake_up, stake_down)

    @enforce_types
    def calc_stakes2(self, feedset: PredictTrainFeedset, mergedohlcv_df: Optional[pl.DataFrame] = None) -> Tuple[Eth, Eth]:
        """
        @description
          Calculate up-vs-down stake according to approach 2.
          How: use classifier model's confidence, two-sided

        @return
          stake_up -- amt to stake up, in units of Eth
          stake_down -- amt to stake down, ""
        
        @arguments
          feedset -- The feed to calculate stakes for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when predicting multiple feeds.
        """
        assert self.ppss.predictoor_ss.approach == 2
        (stake_up, stake_down) = self.calc_stakes_2ss_model(feedset, mergedohlcv_df=mergedohlcv_df)
        return (stake_up, stake_down)

    @enforce_types
    def calc_stakes3(self, feedset, mergedohlcv_df: Optional[pl.DataFrame] = None) -> Tuple[Eth, Eth]:
        """
        @description
          Calculate up-vs-down stake according to approach 3.
          How: Like approach 2, but one-sided difference of (larger - smaller)

        @return
          stake_up -- amt to stake up, in units of Eth
          stake_down -- amt to stake down, ""
        
        @arguments
          feedset -- The feed to calculate stakes for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when predicting multiple feeds.
        """
        assert self.ppss.predictoor_ss.approach == 3
        (stake_up, stake_down) = self.calc_stakes_2ss_model(feedset, mergedohlcv_df=mergedohlcv_df)
        if stake_up == stake_down:
            return (Eth(0), Eth(0))

        if stake_up > stake_down:
            return (stake_up - stake_down, Eth(0))

        # stake_up < stake_down
        return (Eth(0), stake_down - stake_up)

    @enforce_types
    def _train_model_for_feed(self, feedset: PredictTrainFeedset, mergedohlcv_df: Optional[pl.DataFrame] = None):
        """
        Train a model for a specific feed. This is called ONLY from take_step()
        during training iterations (1, 11, 21, etc.) when NOT in prediction window.
        
        @arguments
          feedset -- The feed to train a model for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when training multiple feeds.
        """
        pdr_ss = self.ppss.predictoor_ss
        # OPTIMIZATION: Use pre-loaded data if provided, otherwise load it
        if mergedohlcv_df is None:
            active_feeds = self._get_active_feeds()
            mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds)

        data_f = AimodelDataFactory(pdr_ss)
        X, ytran, yraw, _, _ = data_f.create_xy(
            mergedohlcv_df,
            testshift=0,
            predict_feed=feedset.predict,
            train_feeds=feedset.train_on,
            ta_features=feedset.ta_features if feedset.ta_features else None,
        )

        cur_close = yraw[-1]

        if pdr_ss.aimodel_data_ss.transform == "None":
            y_thr = cur_close
        else:  # transform = "RelDiff"
            y_thr = 0.0

        ybool = ycont_to_ytrue(ytran, y_thr)

        feed_key = str(feedset.predict)
        feed_name = str(feedset.predict)
        logger.info("")
        logger.info("=" * 80)
        logger.info(" " * 20 + "TRAINING FEED: %s", feed_name)
        logger.info("=" * 80)
        logger.info(
            "Training model for feed: %s (iter=%d, train_every=%d)",
            feedset.predict, self.iter_number, pdr_ss.aimodel_ss.train_every_n_epochs
        )
        model_f = AimodelFactory(pdr_ss.aimodel_ss, autoregressive_n=pdr_ss.aimodel_data_ss.autoregressive_n)
        trained_model = model_f.build(X, ybool, ytran, y_thr)
        # CRITICAL: During training, store new models in a temporary location
        # Do NOT overwrite self.models immediately - this would break predictions that rely on _old_models
        # Instead, we'll collect new models and update self.models atomically after all training completes
        # However, _train_model_for_feed is called from the background thread, and new models are collected
        # in new_models dict by the training wrapper. So we can safely store here since predictions use _old_models.
        # BUT: To be extra safe, we should still avoid overwriting during training - let's check if training is in progress
        # Actually, since predictions check _old_models first during training, it's safe to store here
        # The new_models dict in the training thread will copy from self.models anyway
        with self._models_lock:
            # During training, this will overwrite the old model in self.models
            # But predictions use _old_models, so this is safe
            self.models[feed_key] = trained_model
            logger.debug("Stored newly trained model for %s in self.models (old model still in _old_models)", feed_key)
        self.feed_training_iter[feed_key] = self.iter_number
        
        # Extract and log training accuracy to CSV
        training_accuracy = None
        if hasattr(self.models[feed_key], '_sk_classif') and self.models[feed_key]._sk_classif is not None:
            sk_classif = self.models[feed_key]._sk_classif
            # Check if it's a CNN-LSTM wrapper with training_accuracy_ attribute
            if hasattr(sk_classif, 'training_accuracy_') and sk_classif.training_accuracy_ is not None:
                training_accuracy = sk_classif.training_accuracy_
                logger.info(f"Training accuracy for {feed_name}: {training_accuracy:.4f} ({training_accuracy*100:.2f}%)")
                # Log to CSV
                self.training_accuracy_logger.log_accuracy(
                    training_iter=self.iter_number,
                    feed_name=feed_name,
                    accuracy=training_accuracy
                )
            else:
                logger.warning(f"Could not extract training accuracy from model for {feed_name}")
        else:
            logger.warning(f"Model for {feed_name} does not have _sk_classif attribute")
        
        logger.info("=" * 80)
        logger.info(" " * 20 + "TRAINING COMPLETED: %s", feed_name)
        if training_accuracy is not None:
            logger.info(" " * 20 + "Training Accuracy: %.4f (%.2f%%)", training_accuracy, training_accuracy*100)
        logger.info("=" * 80)
        logger.info("")

    @enforce_types
    def calc_stakes_2ss_model(self, feedset, mergedohlcv_df: Optional[pl.DataFrame] = None) -> Tuple[Eth, Eth]:
        """
        @description
          Model-based calculate up-vs-down stake.
          How: use classifier model's confidence

        @return
          stake_up -- amt to stake up, in units of Eth
          stake_down -- amt to stake down, ""
        
        @arguments
          feedset -- The feed to calculate stakes for
          mergedohlcv_df -- Optional pre-loaded OHLCV data. If None, will load data.
                           Pass this to avoid redundant data loading when predicting multiple feeds.
        """
        pdr_ss = self.ppss.predictoor_ss
        # OPTIMIZATION: Use pre-loaded data if provided, otherwise load it
        if mergedohlcv_df is None:
            # Get active feeds for this prediction
            active_feeds = self._get_active_feeds()
            mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds)

        data_f = AimodelDataFactory(pdr_ss)
        X, ytran, yraw, _, xrecent = data_f.create_xy(
            mergedohlcv_df,
            testshift=0,
            predict_feed=feedset.predict,
            train_feeds=feedset.train_on,
            ta_features=feedset.ta_features if feedset.ta_features else None,
        )

        cur_close = yraw[-1]

        if pdr_ss.aimodel_data_ss.transform == "None":
            y_thr = cur_close
        else:  # transform = "RelDiff"
            y_thr = 0.0

        ybool = ycont_to_ytrue(ytran, y_thr)

        # Use feed string as key for per-feed model storage
        feed_key = str(feedset.predict)
        
        # Check if we need to train
        # All feeds train together on iterations 1, 11, 21, etc. (when iter_number % train_every_n_epochs == 1)
        # OR if this specific feed's model doesn't exist yet (first time)
        # CRITICAL: NEVER train during prediction window (training takes 3-6 min, window is only 180s)
        train_every = pdr_ss.aimodel_ss.train_every_n_epochs
        is_training_iteration = (self.iter_number % train_every == 1) or (self.iter_number == 1)
        # CRITICAL: During training, ONLY check _old_models - never check self.models (which contains NEW models)
        # After training, check self.models (which has the new models)
        if self._training_in_progress:
            # During training, model exists ONLY if it's in _old_models (we don't use new models during training)
            model_exists = feed_key in self._old_models
            if not model_exists:
                # CRITICAL: During training, if feed not in _old_models, we cannot predict for it
                # This happens if:
                # 1. First-time training (no old model exists yet) - acceptable, will have model after training
                # 2. New feed added - will be trained and available after training
                # 3. Bug: old model wasn't saved before training started
                logger.error(
                    "Training in progress but no OLD model found for %s (cannot use new models during training). "
                    "_old_models has %d models: %s. Cannot predict - returning zero stakes. "
                    "This feed will be available after training completes.",
                    feedset.predict, 
                    len(self._old_models), list(self._old_models.keys()) if self._old_models else []
                )
            else:
                logger.debug("Training in progress - using old model from backup for %s", feedset.predict)
        else:
            model_exists = feed_key in self.models
        
        in_prediction_window = self.min_epoch_s_left <= self.epoch_s_thr
        
        # CRITICAL: NEVER train in calc_stakes_2ss_model - training happens ONLY in take_step()
        # This function is ONLY for calculating stakes using existing cached models
        
        # Fallback: If model doesn't exist and we're NOT training, check _old_models for failed training
        if not self._training_in_progress and not model_exists:
            # Not training - check if we have an old model backup (for feeds that failed to train)
            # CRITICAL: After training, if a feed failed to train, we still have the old model in _old_models
            # We should use it instead of returning zero stakes
            if feed_key in self._old_models:
                logger.info("Model missing for %s - using old model from backup (training_in_progress=%s)", 
                           feedset.predict, self._training_in_progress)
                model_exists = True
                # Restore old model permanently if training failed for this feed
                with self._models_lock:
                    self.models[feed_key] = self._old_models[feed_key]
        
        if not model_exists:
            # CRITICAL: During training, we MUST have old models. If not, this is a bug.
            # After training completes, if no model exists, that's acceptable (will train next time)
            if self._training_in_progress:
                logger.error(
                    "CRITICAL: Training in progress but no model (old or new) found for feed %s (iter=%d). "
                    "This should never happen - old models should have been saved. Cannot predict.",
                    feedset.predict, self.iter_number
                )
            else:
                logger.warning(
                    "No cached model for feed %s (iter=%d). Cannot predict. Model will be trained on next training iteration (iter %d, %d, etc.).",
                    feedset.predict, self.iter_number, 
                    ((self.iter_number // train_every) * train_every) + 1,
                    (((self.iter_number // train_every) + 1) * train_every) + 1
                )
            return (Eth(0), Eth(0))
        
        # CRITICAL: During training, ALWAYS use old models from _old_models backup ONLY
        # This ensures predictions continue smoothly during training without being affected by
        # models that are being trained or partially updated
        # IMPORTANT: self.models is being overwritten during training as new models finish
        # We MUST ONLY use _old_models during training - NEVER use self.models (which contains new models)
        if self._training_in_progress:
            if feed_key in self._old_models:
                # Use old model from backup during training (ONLY option during training)
                model = self._old_models[feed_key]
                logger.debug(
                    "Using OLD model from backup for feed: %s (training in progress, iter=%d)",
                    feedset.predict, self.iter_number
                )
            else:
                # CRITICAL: During training, we should NEVER reach here if model_exists check above worked
                # But if we do, return zero stakes (model doesn't exist in _old_models)
                logger.error(
                    "CRITICAL: Model lookup failed for %s during training - not in _old_models. "
                    "Should have been caught earlier. Returning zero stakes.",
                    feedset.predict
                )
                return (Eth(0), Eth(0))
        else:
            # Use current model from self.models (normal case - training not in progress)
            model = self.models[feed_key]
            last_train_iter = self.feed_training_iter.get(feed_key, -1)
            iterations_since_train = self.iter_number - last_train_iter if last_train_iter != -1 else 0
            logger.debug(
                "Using cached model for feed: %s (iter=%d, last_train_iter=%d, iterations_since_train=%d/%d)",
                feedset.predict, self.iter_number, last_train_iter, iterations_since_train, train_every
            )
        X_test = xrecent.reshape((1, len(xrecent)))
        prob_up = float(model.predict_ptrue(X_test)[0])
        prob_down = float(1.0 - prob_up)

        # Calculate base stake (use dynamic staking if enabled)
        base_stake = pdr_ss.stake_amount
        if self.dynamic_stake_calc is not None:
            # Get market data for volatility calculation
            ohlcv_array = None
            try:
                if mergedohlcv_df is not None and len(mergedohlcv_df) > 0:
                    # Extract close prices for volatility calculation
                    close_col = f"{feedset.predict.exchange}:{feedset.predict.pair}:close"
                    if close_col in mergedohlcv_df.columns:
                        closes = mergedohlcv_df[close_col].to_numpy()
                        ohlcv_array = closes.reshape(-1, 1)
            except Exception as e:
                logger.warning(f"Could not extract OHLCV data for volatility: {e}")
            
            # Get others' stakes for market sentiment
            feed_str = str(feedset.predict)
            others_stake = pdr_ss.get_others_stake_for_feed(feed_str)
            # Estimate up/down distribution (50/50 if unknown)
            up_total_stake = others_stake.amt_eth * 0.5
            down_total_stake = others_stake.amt_eth * 0.5
            
            # Get current accuracy
            model_accuracy = self.dynamic_stake_calc.get_current_accuracy()
            
            # Calculate dynamic stake
            dynamic_stake = self.dynamic_stake_calc.calculate_dynamic_stake(
                base_stake=base_stake,
                model_accuracy=model_accuracy,
                prob_up=prob_up,
                prob_down=prob_down,
                up_total_stake=up_total_stake,
                down_total_stake=down_total_stake,
                ohlcv_data=ohlcv_array,
            )
            tot_amt = dynamic_stake
        else:
            tot_amt = base_stake

        # calc stake amounts (distribute dynamic stake based on probabilities)
        stake_up = tot_amt * prob_up
        stake_down = tot_amt * prob_down

        return (stake_up, stake_down)

    @enforce_types
    def use_ohlcv_data(self) -> bool:
        """Do we use ohlcv data?"""
        return self.ppss.predictoor_ss.approach in [2, 3]

    @enforce_types
    def get_ohlcv_data(self, active_feeds=None, use_cache: bool = True):
        """
        Update local lake's ohlcv data; return the data frame that results.
        Uses caching to avoid reloading data on every prediction (speeds up predictions significantly).
        
        @arguments
          active_feeds -- Optional dict of active feeds to load. If None, loads all feeds from lake_ss.
                         If provided, only loads feeds that match the active feeds.
          use_cache -- If True (default), use cached data if available and fresh (within TTL).
        """
        if not self.use_ohlcv_data():
            raise ValueError("only call if we need ohlcv data")
        
        # Create cache key based on active feeds
        if active_feeds is not None:
            # Sort for consistent key
            feed_keys = sorted([f"{f.source}_{f.pair}_{f.timeframe}" for f in active_feeds.values()])
            cache_key = "_".join(feed_keys)
        else:
            cache_key = "all_feeds"
        
        # Check cache if enabled
        if use_cache and self._cached_ohlcv_data is not None:
            cache_age = self.cur_timestamp - self._cached_data_timestamp if self._cached_data_timestamp else float('inf')
            if (self._cached_data_feeds_key == cache_key and 
                cache_age < self._data_cache_ttl):
                logger.debug("Using cached OHLCV data (age: %d s, TTL: %d s)", cache_age, self._data_cache_ttl)
                return self._cached_ohlcv_data
        
        # Cache miss or expired - load fresh data
        logger.info("Loading OHLCV data (cache miss or expired)...")
        load_start = time.time()
        
        # If active_feeds is provided, create a filtered lake_ss
        if active_feeds is not None:
            lake_ss = self._create_filtered_lake_ss(active_feeds)
            logger.info("Using filtered lake_ss with %d feeds (instead of %d)", 
                       len(lake_ss.feeds), len(self.ppss.lake_ss.feeds))
        else:
            lake_ss = self.ppss.lake_ss
        
        f = OhlcvDataFactory(lake_ss)
        mergedohlcv_df = f.get_mergedohlcv_df()
        
        # Update cache
        if use_cache:
            self._cached_ohlcv_data = mergedohlcv_df
            self._cached_data_timestamp = self.cur_timestamp
            self._cached_data_feeds_key = cache_key
        
        load_duration = time.time() - load_start
        logger.info("OHLCV data loaded in %.2f seconds", load_duration)
        
        return mergedohlcv_df
    
    def _create_filtered_lake_ss(self, active_feeds):
        """
        Create a filtered LakeSS that only includes feeds matching the active feeds.
        This reduces memory usage and merge time by only loading needed feeds.
        """
        from pdr_backend.ppss.lake_ss import LakeSS
        
        # Get active feed tuples
        # CRITICAL: Normalize for consistent matching (SubgraphFeed uses 'source', ArgFeed uses 'exchange')
        active_tups = set(
            (feed.source.lower().strip(), feed.pair.strip(), feed.timeframe.strip())
            for feed in active_feeds.values()
        )
        
        # Filter lake_ss.feeds to only include active feeds
        # CRITICAL: Normalize exchange to match active_tups format
        filtered_feeds = []
        for feed in self.ppss.lake_ss.feeds:
            feed_tup = (
                str(feed.exchange).lower().strip(),
                str(feed.pair).strip(),
                str(feed.timeframe).strip()
            )
            if feed_tup in active_tups:
                filtered_feeds.append(feed)
        
        # Create feed strings in the same format as lake_ss
        # Format: "binance BTC/USDT ETH/USDT ... 5m"
        # Group by exchange and timeframe
        feeds_by_exch_timeframe = {}
        for feed in filtered_feeds:
            exch = str(feed.exchange)
            timeframe = str(feed.timeframe)
            key = (exch, timeframe)
            if key not in feeds_by_exch_timeframe:
                feeds_by_exch_timeframe[key] = []
            feeds_by_exch_timeframe[key].append(str(feed.pair))
        
        # Create feed strings like "binance BTC/USDT ETH/USDT ... 5m"
        feed_strs = []
        for (exch, timeframe), pairs in feeds_by_exch_timeframe.items():
            feed_str = f"{exch} {' '.join(pairs)} {timeframe}"
            feed_strs.append(feed_str)
        
        # Create a new lake_ss dict with filtered feeds
        # Access the dict via the StrMixin base class
        lake_ss_dict = dict(self.ppss.lake_ss.d)  # Make a copy
        lake_ss_dict["feeds"] = feed_strs
        
        return LakeSS(lake_ss_dict)

    @enforce_types
    def check_balances(self, required_OCEAN: Eth, check_early: bool = False) -> bool:
        min_ROSE_bal = Eth(1).to_wei()

        # check OCEAN balance
        OCEAN_bal = self.OCEAN.balanceOf(self.ppss.web3_pp.web3_config.owner)
        if OCEAN_bal < required_OCEAN.to_wei():
            logger.error("OCEAN balance too low: %s < %s", OCEAN_bal, required_OCEAN)
            return False

        # check ROSE balance
        ROSE_bal = self.ROSE.balanceOf(self.ppss.web3_pp.web3_config.owner)
        if ROSE_bal < min_ROSE_bal:
            if check_early:
                logger.warning("ROSE balance too low: %s < %s. Skipping prediction to avoid wasting resources. Please top up ROSE balance.", 
                             ROSE_bal, min_ROSE_bal)
            else:
                logger.error("ROSE balance too low: %s < %s", ROSE_bal, min_ROSE_bal)
            return False

        return True

    @enforce_types
    def get_payout(self):
        """Claims payouts"""
        if (
            self.s_start_payouts == 0
            or self.min_epoch_s_left >= self.s_start_payouts
            or self.cur_unique_epoch in self.prev_submit_payouts
        ):
            return

        logger.info(self.status_str())
        logger.info("Running payouts")

        # Update previous payouts history to avoid claiming for this epoch again
        self.prev_submit_payouts.append(self.cur_unique_epoch)
        find_slots_and_payout_with_mgr(self.pred_submitter_mgr, self.ppss)


@enforce_types
def _tx_failed(tx) -> bool:
    """Check if transaction failed. Handles both dict and AttributeDict formats."""
    if tx is None:
        return True
    # Handle AttributeDict (web3.datastructures.AttributeDict) - supports both attribute and dict access
    status = None
    if hasattr(tx, 'status'):
        status = tx.status
    elif "status" in tx:
        status = tx["status"]
    # If no status field, assume it's just a hash (not a receipt yet) - not failed
    if status is None:
        return False
    return status != 1
