from typing import Dict, List, Optional
from datetime import datetime
import logging

from enforce_typing import enforce_types

logger = logging.getLogger("predictoor_ss")

from pdr_backend.cli.predict_train_feedsets import (
    PredictTrainFeedset,
    PredictTrainFeedsets,
)
from pdr_backend.ppss.aimodel_data_ss import (
    AimodelDataSS,
    aimodel_data_ss_test_dict,
)
from pdr_backend.ppss.aimodel_ss import (
    AimodelSS,
    aimodel_ss_test_dict,
)
from pdr_backend.subgraph.subgraph_feed import SubgraphFeed
from pdr_backend.util.currency_types import Eth
from pdr_backend.util.strutil import StrMixin

# Approaches:
#  1: Two-sided: Allocate up-vs-down stake equally (50-50). Baseline.
#  2: Two-sided: Allocate up-vs-down stake on model prediction confidence.
#  3: One sided: If up, allocate 2's up-minus-down stake. If down, vice versa.
CAND_APPROACHES = [1, 2, 3]


class PredictoorSS(StrMixin):
    __STR_OBJDIR__ = ["d"]

    @enforce_types
    def __init__(self, d: dict):
        self.d = d
        self.aimodel_data_ss = AimodelDataSS(d["aimodel_data_ss"])
        self.aimodel_ss = AimodelSS(d["aimodel_ss"])

        if self.approach not in CAND_APPROACHES:
            s = f"Allowed approaches={CAND_APPROACHES}, got {self.approach}"
            raise ValueError(s)

    # ------------------------------------------------------------------
    # yaml properties
    @property
    def predict_train_feedsets(self) -> PredictTrainFeedsets:
        feedset_list: List[dict] = self.d["predict_train_feedsets"]
        return PredictTrainFeedsets.from_list_of_dict(feedset_list)

    @property
    def approach(self) -> int:
        return self.d["approach"]

    @property
    def stake_amount(self) -> Eth:
        """
        @description
          Total bot stake amount, per epoch, per feed. In OCEAN.
        """
        return Eth(self.d["stake_amount"])

    @property
    def others_stake(self) -> Eth:
        """
        @description
          How much all others' bots stake. Per epoch, per feed. In OCEAN.
          Simulation only.
          Can be a single number (applies to all feeds) or a dict mapping feed strings to values.
        """
        stake_val = self.d["sim_only"]["others_stake"]
        if isinstance(stake_val, dict):
            # If it's a dict, return a default value (will use get_others_stake_for_feed instead)
            # This property is kept for backward compatibility
            return Eth(10000)  # Default fallback
        return Eth(stake_val)
    
    @enforce_types
    def get_others_stake_for_feed(self, feed_str: str) -> Eth:
        """
        @description
          Get others_stake for a specific feed.
          If others_stake is a dict, returns the value for this feed (or a default).
          If others_stake is a number, returns that number for all feeds.
        @arguments
          feed_str -- Feed string like "binance TRX/USDT c 5m"
        """
        stake_val = self.d["sim_only"]["others_stake"]
        if isinstance(stake_val, dict):
            # Try exact match first
            if feed_str in stake_val:
                return Eth(stake_val[feed_str])
            # Try without signal (c/o) for backward compatibility
            feed_str_no_signal = feed_str.replace(" c ", " ").replace(" o ", " ")
            if feed_str_no_signal in stake_val:
                return Eth(stake_val[feed_str_no_signal])
            # Fallback to average or default
            if stake_val:
                avg = sum(stake_val.values()) / len(stake_val)
                return Eth(avg)
            return Eth(10000)  # Ultimate fallback
        # Single value for all feeds
        return Eth(stake_val)

    @property
    def others_accuracy(self) -> float:
        """
        @description
          What % of others' bots stake is correct? Return val in range [0.0,1.0]
          Simulation only.
          Can be a single number (applies to all feeds) or a dict mapping feed strings to values.
        """
        acc_val = self.d["sim_only"]["others_accuracy"]
        if isinstance(acc_val, dict):
            # If it's a dict, return a default value (will use get_others_accuracy_for_feed instead)
            # This property is kept for backward compatibility
            return 0.50001  # Default fallback
        return float(acc_val)
    
    @enforce_types
    def get_others_accuracy_for_feed(self, feed_str: str) -> float:
        """
        @description
          Get others_accuracy for a specific feed.
          If others_accuracy is a dict, returns the value for this feed (or a default).
          If others_accuracy is a number, returns that number for all feeds.
        @arguments
          feed_str -- Feed string like "binance TRX/USDT c 5m"
        """
        acc_val = self.d["sim_only"]["others_accuracy"]
        if isinstance(acc_val, dict):
            # Try exact match first
            if feed_str in acc_val:
                return float(acc_val[feed_str])
            # Try without signal (c/o) for backward compatibility
            feed_str_no_signal = feed_str.replace(" c ", " ").replace(" o ", " ")
            if feed_str_no_signal in acc_val:
                return float(acc_val[feed_str_no_signal])
            # Fallback to average or default
            if acc_val:
                avg = sum(acc_val.values()) / len(acc_val)
                return float(avg)
            return 0.50001  # Ultimate fallback
        # Single value for all feeds
        return float(acc_val)

    @property
    def dynamic_staking_config(self) -> Optional[dict]:
        """
        @description
          Dynamic staking configuration dictionary, or None if not configured.
        """
        return self.d.get("dynamic_staking", None)

    @property
    def revenue(self) -> Eth:
        """
        @description
          Sales revenue going towards predictoors. Per epoch, per feed. OCEAN.
          Simulation only.
        """
        return Eth(self.d["sim_only"]["revenue"])

    @property
    def s_start_payouts(self) -> int:
        if "s_start_payouts" not in self.d["bot_only"]:
            return 0
        return self.d["bot_only"]["s_start_payouts"]

    @property
    def s_until_epoch_end(self) -> int:
        return self.d["bot_only"]["s_until_epoch_end"]

    @property
    def pred_submitter_mgr(self) -> str:
        return self.d["bot_only"]["pred_submitter_mgr"]

    @property
    def payout_batch_size(self) -> int:
        return self.d["bot_only"].get("payout_batch_size", 8)

    @property
    def min_payout_slots(self) -> int:
        return self.d["bot_only"].get("min_payout_slots", 0)

    @property
    def my_addresses(self) -> List[str]:
        return self.d.get("my_addresses", [])

    @property
    def extended_feed_hours(self) -> List[int]:
        """
        @description
          Hours of the day when extended feeds should be active.
          Returns list of hours (0-23) when all feeds should be used.
          If empty, only base feeds are used.
        """
        return self.d.get("bot_only", {}).get("extended_feed_hours", [])

    @property
    def base_feeds_only(self) -> bool:
        """
        @description
          If True, only use base feeds (first N feeds in predict_train_feedsets).
          If False, use all feeds.
        """
        return self.d.get("bot_only", {}).get("base_feeds_only", False)

    @property
    def base_feed_count(self) -> int:
        """
        @description
          Number of base feeds to use when base_feeds_only is True.
          Default: 10
        """
        return self.d.get("bot_only", {}).get("base_feed_count", 10)

    # --------------------------------
    # setters (add as needed)
    @enforce_types
    def set_approach(self, approach: int):
        if approach not in CAND_APPROACHES:
            s = f"Allowed approaches={CAND_APPROACHES}, got {self.approach}"
            raise ValueError(s)
        self.d["approach"] = approach

    @enforce_types
    def set_my_addresses(self, my_addresses: List[str]):
        self.d["my_addresses"] = my_addresses

    # ------------------------------------------------------------------
    # 'predict_train_feedsets' workers
    @enforce_types
    def get_predict_train_feedset(
        self,
        exchange_str: str,
        pair_str: str,
        timeframe_str: str,
    ) -> Optional[PredictTrainFeedset]:
        """Eg return a feedset given ("binance", "BTC/USDT", "5m" """
        return self.predict_train_feedsets.get_feedset(
            exchange_str,
            pair_str,
            timeframe_str,
        )

    @enforce_types
    def get_feed_from_candidates(
        self,
        cand_feeds: Dict[str, SubgraphFeed],
        is_top_of_hour: Optional[bool] = None,
    ) -> Dict[str, SubgraphFeed]:
        """
        @description
          Filter down the input cand_feeds to the ones we're supposed to predict

          More precisely: return a set of feeds as the intersection of
          (1) candidate feeds read from chain, ie the input SubgraphFeeds,
          and (2) self's feeds to predict, ie input by PPSS

          If extended_feed_hours is configured, checks current hour and
          only includes extended feeds during specified hours.

        @arguments
          cand_feeds -- dict of [feed_addr] : SubgraphFeed
          is_top_of_hour -- Optional flag indicating if we're at top of hour.
                           If None, will determine from current time.
                           This allows caller to pass the same determination used elsewhere.

        @return
          filtered_feeds -- dict of [feed_addr] : SubgraphFeed
        """
        filtered_feeds: Dict[str, SubgraphFeed] = {}

        # Get all allowed feeds from config
        # CRITICAL: Normalize exchange to lowercase for consistent matching
        # SubgraphFeed uses 'source' (lowercase string), ArgFeed uses 'exchange' (ArgExchange object)
        # When converted to string, they should match, but normalize to be safe
        all_allowed_tups = [
            (str(feed.exchange).lower().strip(), str(feed.pair).strip(), str(feed.timeframe).strip())
            for feed in self.predict_train_feedsets.feeds
        ]

        # Determine which feeds to use based on time
        # Use extended feeds at the start of every hour (when minutes = 0)
        # CRITICAL: Use passed flag if provided, otherwise check time directly
        # This ensures consistency with the determination made in take_step()
        if is_top_of_hour is not None:
            # Use the flag passed by caller (more accurate - avoids timing mismatches)
            use_extended_feeds = is_top_of_hour
            logger.debug("get_feed_from_candidates: Using passed is_top_of_hour flag: %s", is_top_of_hour)
        else:
            # Fallback: check time directly (used during initialization)
            current_time = datetime.utcnow()
            current_minute = current_time.minute
            
            # Check if we're in extended feed hours (specific hours) OR at start of any hour
            if self.extended_feed_hours:
                # If extended_feed_hours is set, check if current hour is in the list
                use_extended_feeds = current_time.hour in self.extended_feed_hours
                logger.debug("get_feed_from_candidates: Checking extended_feed_hours, hour=%d, use_extended=%s", 
                           current_time.hour, use_extended_feeds)
            else:
                # If extended_feed_hours is empty, use extended feeds at start of every hour
                # CRITICAL: Use minute <= 2 to match predictoor_agent.py logic exactly
                # This ensures consistency between take_step() and get_feed_from_candidates()
                # If we used <= 4 here but <= 2 in agent, there could be timing mismatches
                use_extended_feeds = current_minute <= 2
                logger.debug("get_feed_from_candidates: Fallback time check, minute=%d, use_extended=%s", 
                           current_minute, use_extended_feeds)

        if use_extended_feeds:
            # Use all feeds during extended hours
            allowed_tups = all_allowed_tups
            logger.debug("get_feed_from_candidates: Using extended feeds mode (all %d feeds)", len(allowed_tups))
        elif self.base_feeds_only:
            # Use only base feeds (first N feeds)
            base_count = min(self.base_feed_count, len(all_allowed_tups))
            allowed_tups = all_allowed_tups[:base_count]
            logger.debug("get_feed_from_candidates: Using base feeds only (first %d of %d feeds)", 
                       base_count, len(all_allowed_tups))
        else:
            # Use all feeds by default
            allowed_tups = all_allowed_tups
            logger.debug("get_feed_from_candidates: Using all feeds (no filtering)")

        # Match feeds: normalize source for comparison
        for feed_addr, feed in cand_feeds.items():
            assert isinstance(feed, SubgraphFeed)
            # Normalize feed attributes to match normalized allowed_tups
            feed_tup = (feed.source.lower().strip(), feed.pair.strip(), feed.timeframe.strip())

            if feed_tup in allowed_tups:
                filtered_feeds[feed_addr] = feed
            else:
                logger.debug("get_feed_from_candidates: Excluded feed %s %s %s (not in allowed_tups)", 
                           feed.source, feed.pair, feed.timeframe)

        logger.debug("get_feed_from_candidates: Filtered %d feeds from %d candidates (allowed: %d, got: %d)", 
                   len(filtered_feeds), len(cand_feeds), len(allowed_tups), len(filtered_feeds))
        return filtered_feeds


# =========================================================================
# utilities for testing


@enforce_types
def feedset_test_list() -> list:
    feedset_list = [
        {
            "predict": "binance BTC/USDT c 5m",
            "train_on": "binance BTC/USDT c 5m",
        },
        {
            "predict": "kraken ETH/USDT c 5m",
            "train_on": "kraken ETH/USDT c 5m",
        },
    ]
    return feedset_list


@enforce_types
def predictoor_ss_test_dict(
    feedset_list: Optional[List] = None,
    pred_submitter_mgr="",
    aimodel_data_ss_dict: Optional[dict] = None,
    aimodel_ss_dict: Optional[dict] = None,
    my_addresses: Optional[List] = None,
) -> dict:
    """Use this function's return dict 'd' to construct PredictoorSS(d)"""
    feedset_list = feedset_list or feedset_test_list()
    d = {
        "predict_train_feedsets": feedset_list,
        "approach": 1,
        "stake_amount": 1,
        "sim_only": {
            "others_stake": 2313.0,
            "others_accuracy": 0.50001,
            "revenue": 0.93007,
        },
        "bot_only": {
            "pred_submitter_mgr": pred_submitter_mgr,
            "s_until_epoch_end": 60,
            "s_start_payouts": 0,
        },
        "aimodel_data_ss": aimodel_data_ss_dict or aimodel_data_ss_test_dict(),
        "aimodel_ss": aimodel_ss_dict or aimodel_ss_test_dict(),
        "my_addresses": my_addresses or [],
    }
    return d
