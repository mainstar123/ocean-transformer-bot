import logging
import sys

from enforce_typing import enforce_types

from pdr_backend.analytics.check_network import check_network_main
from pdr_backend.analytics.get_predictions_info import (
    get_predictions_info_main,
    get_predictoors_info_main,
    get_traction_info_main,
)
from pdr_backend.cli.cli_arguments import (
    do_help_long,
    do_help_short,
    get_arg_parser,
    print_args,
)
from pdr_backend.deployer.deployer import main as deployer_main
from pdr_backend.dfbuyer.dfbuyer_agent import DFBuyerAgent
from pdr_backend.cli.cli_arguments_lake import LAKE_SUBCOMMANDS
from pdr_backend.cli.cli_module_lake import do_lake_subcommand
from pdr_backend.lake.ohlcv_data_factory import OhlcvDataFactory
from pdr_backend.payout.payout import do_ocean_payout, do_rose_payout
from pdr_backend.ppss.ppss import PPSS
from pdr_backend.pred_submitter.deploy import deploy_pred_submitter_mgr_contract
from pdr_backend.predictoor.predictoor_agent import PredictoorAgent
from pdr_backend.publisher.publish_assets import publish_assets
from pdr_backend.sim.multisim_engine import MultisimEngine
from pdr_backend.sim.sim_dash import sim_dash
from pdr_backend.sim.sim_engine import SimEngine
from pdr_backend.sim.sim_logger import SimLogLine
from pdr_backend.sim.sim_state import SimState
from pdr_backend.statutil.arima_dash import arima_dash
from pdr_backend.pdr_dashboard.predictoor_dash import predictoor_dash
from pdr_backend.trader.approach1.trader_agent1 import TraderAgent1
from pdr_backend.trader.approach2.trader_agent2 import TraderAgent2
from pdr_backend.trueval.trueval_agent import TruevalAgent
from pdr_backend.util.core_accounts import fund_accounts_with_OCEAN
from pdr_backend.util.currency_types import Eth
from pdr_backend.util.topup import topup_main
from pdr_backend.util.web3_accounts import (
    create_accounts,
    fund_accounts,
    print_balances,
)

import numpy as np
from sklearn.metrics import log_loss, precision_recall_fscore_support
from statsmodels.stats.proportion import proportion_confint

logger = logging.getLogger("cli")


# Global variables to track cumulative profits across all iterations
_aggregated_cumulative_pdr_profit = 0.0
_aggregated_cumulative_trader_profit = 0.0

@enforce_types
def _log_aggregated_metrics(all_metrics: list, ppss, iter_number: int, test_i: int, test_n: int, current_ut=None):
    """Aggregate metrics across all feeds and log once per iteration.
    
    Aggregates:
    - Accuracy: Total correct predictions / Total predictions across all feeds
    - Profit: Sum of iteration profits from all feeds
    - Stake: Sum of stakes from all feeds
    - Others_stake: Sum of others_stake from all feeds
    - Revenue: Sum of revenue from all feeds
    """
    global _aggregated_cumulative_pdr_profit, _aggregated_cumulative_trader_profit
    
    if not all_metrics:
        return
    
    # Get first metric for common values (needed later in function)
    first_metric = all_metrics[0]
    
    # Use the provided current_ut if available (calculated from iteration number)
    # Otherwise fall back to first metric's timestamp
    if current_ut is not None:
        ut = current_ut
    else:
        ut = first_metric['ut']
    
    # Aggregate accuracy: Combine all ytrues and probs_up from all feeds
    aggregated_ytrues = []
    aggregated_probs_up = []
    
    # Aggregate financial metrics
    total_acct_up_profit = 0.0
    total_acct_down_profit = 0.0
    total_stake_up = 0.0
    total_stake_down = 0.0
    total_base_stake = 0.0
    total_final_stake = 0.0
    total_others_stake = 0.0
    total_revenue = 0.0
    total_pdr_profit = 0.0  # Profit for THIS iteration only (sum across all feeds)
    total_trader_profit_this_iter = 0.0  # Trader profit for THIS iteration only
    total_up_total_stake = 0.0
    total_down_total_stake = 0.0
    
    # For averaging
    num_feeds_with_dynamic = 0
    avg_others_accuracy = 0.0
    avg_model_accuracy = 0.0
    
    # Track per-feed metrics for detailed logging
    feed_metrics = []
    
    # Count feeds that actually participated in this iteration (have stakes)
    num_feeds_participating = 0
    num_5m_feeds = 0
    num_1h_feeds = 0
    
    # Determine if 1h feeds should be active (at top of hour, minute == 0)
    from datetime import datetime
    dt = ut.to_dt()
    is_top_of_hour = dt.minute == 0
    
    # Collect all predictions from all feeds for aggregate accuracy
    for metric in all_metrics:
        st = metric['st']
        feed_str = metric['feed_str']
        
        # Calculate this feed's individual accuracy
        feed_num_predictions = len(st.ytrues)
        feed_num_correct = 0
        if feed_num_predictions > 0:
            feed_ytrues_array = np.array(st.ytrues, dtype=bool)
            feed_ytrues_hat_array = np.array([p > 0.5 for p in st.probs_up], dtype=bool)
            if len(feed_ytrues_array) == len(feed_ytrues_hat_array):
                feed_num_correct = int(sum(feed_ytrues_array == feed_ytrues_hat_array))
        
        # Track if this feed's most recent prediction was correct
        feed_current_correct = None
        if feed_num_predictions > 0:
            # Check the last prediction (current iteration)
            last_ytrues = st.ytrues[-1]
            last_ytrues_hat = (st.probs_up[-1] > 0.5) if len(st.probs_up) > 0 else None
            if last_ytrues_hat is not None:
                feed_current_correct = (last_ytrues == last_ytrues_hat)
        
        feed_metrics.append({
            'feed_str': feed_str,
            'num_predictions': feed_num_predictions,
            'num_correct': feed_num_correct,
            'current_correct': feed_current_correct,
            'feed_accuracy': feed_num_correct / feed_num_predictions if feed_num_predictions > 0 else 0.0,
        })
        
        # Aggregate all predictions from this feed
        # Each feed's st.ytrues and st.probs_up accumulate predictions across all iterations
        # So each feed contributes all its historical predictions to the aggregate
        aggregated_ytrues.extend(st.ytrues)
        aggregated_probs_up.extend(st.probs_up)
        
        # Count feeds that participated (have stakes in this iteration)
        feed_stake_total = metric['stake_up'] + metric['stake_down']
        if feed_stake_total > 0:
            num_feeds_participating += 1
            # Count by feed type
            if '5m' in feed_str:
                num_5m_feeds += 1
            elif '1h' in feed_str:
                num_1h_feeds += 1
        
        # Aggregate financial metrics (sum across all feeds)
        total_acct_up_profit += metric['acct_up_profit']
        total_acct_down_profit += metric['acct_down_profit']
        total_stake_up += metric['stake_up']
        total_stake_down += metric['stake_down']
        total_base_stake += metric['base_stake']
        total_final_stake += metric['final_stake']
        total_others_stake += metric['others_stake'] or 0.0
        total_revenue += metric['revenue'] or 0.0
        # metric['pdr_profit_OCEAN'] is the profit for THIS iteration only for this feed
        total_pdr_profit += metric['pdr_profit_OCEAN']
        if metric['up_total_stake'] is not None:
            total_up_total_stake += metric['up_total_stake']
        if metric['down_total_stake'] is not None:
            total_down_total_stake += metric['down_total_stake']
        
        # Aggregate trader profit for this iteration
        # Each feed's st.trader_profits_USD accumulates profits, we want the most recent (this iteration)
        if metric['st'].trader_profits_USD and len(metric['st'].trader_profits_USD) > 0:
            total_trader_profit_this_iter += metric['st'].trader_profits_USD[-1]
        
        # Average others_accuracy and model_accuracy
        if metric['others_accuracy'] is not None:
            avg_others_accuracy += metric['others_accuracy']
        if metric['current_model_accuracy'] is not None:
            avg_model_accuracy += metric['current_model_accuracy']
            num_feeds_with_dynamic += 1
    
    # Calculate aggregated accuracy across all feeds
    # Each feed accumulates predictions in its own SimState.ytrues and SimState.probs_up lists
    # We combine all predictions from all feeds to get the aggregate accuracy
    
    # Verify: Check how many predictions each feed has contributed
    predictions_per_feed = [len(metric['st'].ytrues) for metric in all_metrics]
    expected_predictions = iter_number - 1  # Subtract 1 because iter #1 is training (no predictions yet)
    if len(set(predictions_per_feed)) > 1:
        # Not all feeds have the same number (some may have skipped due to constant prices)
        logger.debug(f"Iter #{iter_number}: Predictions per feed vary: {predictions_per_feed}")
    elif all(p == expected_predictions for p in predictions_per_feed):
        # All feeds have expected number of predictions
        logger.debug(f"Iter #{iter_number}: All {len(all_metrics)} feeds have {expected_predictions} predictions each (as expected)")
    
    total_correct = 0
    total_trials = 0
    if len(aggregated_ytrues) > 0 and len(aggregated_probs_up) > 0:
        ytrues_array = np.array(aggregated_ytrues, dtype=bool)
        ytrues_hat_array = np.array([p > 0.5 for p in aggregated_probs_up], dtype=bool)
        if len(ytrues_array) == len(ytrues_hat_array):
            comparison_array = ytrues_array == ytrues_hat_array
            total_correct = int(sum(comparison_array))
            total_trials = len(ytrues_array)
            
            # Calculate how many feeds were correct in THIS iteration
            current_iter_correct_count = sum(1 for fm in feed_metrics if fm['current_correct'] is True)
            current_iter_incorrect_count = sum(1 for fm in feed_metrics if fm['current_correct'] is False)
            current_iter_total = current_iter_correct_count + current_iter_incorrect_count
            
            # Log detailed per-feed information only every 10 iterations or on first/last iteration
            # This significantly speeds up simulation (detailed logging is expensive)
            should_log_detailed = (
                iter_number == 1 or  # Always log first iteration
                iter_number == test_n or  # Always log last iteration
                iter_number % 10 == 0 or  # Log every 10 iterations
                iter_number % 50 == 0  # Also log every 50 iterations (for longer runs)
            )
            
            if should_log_detailed:
                logger.info("")
                logger.info("=" * 100)
                logger.info(f"ITERATION #{iter_number} - DETAILED PREDICTION BREAKDOWN")
                logger.info("=" * 100)
                logger.info(f"Total Feeds: {len(all_metrics)}")
                logger.info(f"Current Iteration: {current_iter_correct_count} correct, {current_iter_incorrect_count} incorrect out of {current_iter_total} predictions")
                logger.info(f"Aggregate Totals (All Iterations): {total_correct} correct / {total_trials} total = {total_correct/total_trials*100:.2f}%")
                logger.info("")
                logger.info("Per-Feed Status (Current Iteration + Cumulative):")
                logger.info("-" * 100)
                
                # Group feeds by status for cleaner display
                correct_feeds = [fm for fm in feed_metrics if fm['current_correct'] is True]
                incorrect_feeds = [fm for fm in feed_metrics if fm['current_correct'] is False]
                no_prediction_feeds = [fm for fm in feed_metrics if fm['current_correct'] is None]
                
                if correct_feeds:
                    logger.info(f"CORRECT ({len(correct_feeds)} feeds):")
                    for fm in sorted(correct_feeds, key=lambda x: x['feed_str']):
                        logger.info(f"  ✓ {fm['feed_str']:40s} | Current: CORRECT | Cumulative: {fm['num_correct']:3d}/{fm['num_predictions']:3d} = {fm['feed_accuracy']*100:5.1f}%")
                
                if incorrect_feeds:
                    logger.info(f"INCORRECT ({len(incorrect_feeds)} feeds):")
                    for fm in sorted(incorrect_feeds, key=lambda x: x['feed_str']):
                        logger.info(f"  ✗ {fm['feed_str']:40s} | Current: INCORRECT | Cumulative: {fm['num_correct']:3d}/{fm['num_predictions']:3d} = {fm['feed_accuracy']*100:5.1f}%")
                
                if no_prediction_feeds:
                    logger.info(f"NO PREDICTION ({len(no_prediction_feeds)} feeds - likely constant prices or skipped):")
                    for fm in sorted(no_prediction_feeds, key=lambda x: x['feed_str']):
                        logger.info(f"  - {fm['feed_str']:40s} | Current: N/A | Cumulative: {fm['num_correct']:3d}/{fm['num_predictions']:3d} = {fm['feed_accuracy']*100:5.1f}%")
                
                logger.info("-" * 100)
                logger.info(f"VERIFICATION: Current iter correct count ({current_iter_correct_count}) should match increment in total correct")
                logger.info(f"             Previous total: {total_correct - current_iter_correct_count if total_correct >= current_iter_correct_count else 'N/A'}")
                logger.info(f"             Current total: {total_correct}")
                logger.info(f"             Increment: {current_iter_correct_count}")
                logger.info("=" * 100)
                logger.info("")
            else:
                # Quick summary for non-detailed iterations
                logger.debug(f"Iter #{iter_number}: {current_iter_correct_count} correct, {current_iter_incorrect_count} incorrect | Total: {total_correct}/{total_trials} = {total_correct/total_trials*100:.2f}%")
    
    # Calculate averages
    num_feeds = len(all_metrics)
    avg_others_accuracy = avg_others_accuracy / num_feeds if num_feeds > 0 else 0.0
    avg_model_accuracy = avg_model_accuracy / num_feeds_with_dynamic if num_feeds_with_dynamic > 0 else None
    
    # Accumulate cumulative profits (sum of all profits from all previous iterations)
    # total_pdr_profit is the profit from THIS iteration only (already summed across all feeds)
    # We add it to the cumulative total
    _aggregated_cumulative_pdr_profit += total_pdr_profit
    _aggregated_cumulative_trader_profit += total_trader_profit_this_iter
    
    # Create synthetic SimState with aggregated predictions
    aggregated_st = SimState()
    aggregated_st.iter_number = iter_number
    aggregated_st.ytrues = aggregated_ytrues
    aggregated_st.probs_up = aggregated_probs_up
    
    # Store cumulative profits in the state so the logger can access them for cumulative calculation
    # The logger will use sum(st.pdr_profits_OCEAN) for cumulative, so we store the cumulative total
    # However, recent_metrics() reads st.pdr_profits_OCEAN[-1] for current profit
    # So we need to store BOTH: all individual profits OR store cumulative and override current
    
    # Store cumulative profit (for sum() calculation in logger)
    aggregated_st.pdr_profits_OCEAN = [_aggregated_cumulative_pdr_profit]
    aggregated_st.trader_profits_USD = [_aggregated_cumulative_trader_profit]
    
    # Calculate metrics for aggregated state
    if len(aggregated_ytrues) > 0:
        n_correct = total_correct
        n_trials = total_trials
        acc_est = n_correct / n_trials if n_trials > 0 else 0.0
        acc_l, acc_u = proportion_confint(count=n_correct, nobs=n_trials) if n_trials > 0 else (0.0, 0.0)
        (precision, recall, f1, _) = precision_recall_fscore_support(
            aggregated_ytrues, [p > 0.5 for p in aggregated_probs_up], average="binary", zero_division=0.0
        )
        if len(aggregated_ytrues) > 0 and min(aggregated_ytrues) == max(aggregated_ytrues):
            loss = 3.0
        else:
            loss = log_loss(aggregated_ytrues, aggregated_probs_up)
        aggregated_st.aim.update(acc_est, acc_l, acc_u, f1, precision, recall, loss, 0.0)
    
    # Get dynamic stake multipliers from first feed (or average if needed)
    first_dynamic_multipliers = first_metric['dynamic_stake_multipliers']
    
    # Handle approach 3 (one-sided) aggregation: show net stake on the side with higher total
    # For approach 3, each feed stakes only on one side, but when aggregating across feeds,
    # some feeds stake up and others stake down. We show the net stake (difference).
    pdr_ss = ppss.predictoor_ss
    approach = pdr_ss.approach
    if isinstance(approach, str):
        approach = int(approach)
    
    aggregated_stake_up = total_stake_up
    aggregated_stake_down = total_stake_down
    
    if approach == 3:
        # Approach 3: One-sided - show net stake on the side with higher total
        epsilon = 1e-10
        if total_stake_up > total_stake_down + epsilon:
            # Net stake is on UP side
            aggregated_stake_up = total_stake_up - total_stake_down
            aggregated_stake_down = 0.0
        elif total_stake_down > total_stake_up + epsilon:
            # Net stake is on DOWN side
            aggregated_stake_up = 0.0
            aggregated_stake_down = total_stake_down - total_stake_up
        else:
            # Equal stakes (within epsilon) = no net stake
            aggregated_stake_up = 0.0
            aggregated_stake_down = 0.0
        
        # Ensure exactly zero (not just close to zero)
        if abs(aggregated_stake_up) < epsilon:
            aggregated_stake_up = 0.0
        if abs(aggregated_stake_down) < epsilon:
            aggregated_stake_down = 0.0
    
    # Create aggregated log line
    # Note: SimLogLine.__init__ will set self.pdr_profit_OCEAN from st.recent_metrics()
    # which reads st.pdr_profits_OCEAN[-1]. Since we stored cumulative there,
    # we need to override it after initialization
    log_line = SimLogLine(
        ppss, aggregated_st, test_i, ut,
        total_acct_up_profit, total_acct_down_profit,
        stake_up=aggregated_stake_up, stake_down=aggregated_stake_down,
        base_stake=total_base_stake, final_stake=total_final_stake,
        dynamic_stake_multipliers=first_dynamic_multipliers,
        current_model_accuracy=avg_model_accuracy,
        others_stake=total_others_stake, revenue=total_revenue,
        others_accuracy=avg_others_accuracy,
        up_total_stake=total_up_total_stake if total_up_total_stake > 0 else None,
        down_total_stake=total_down_total_stake if total_down_total_stake > 0 else None,
        num_feeds_participating=num_feeds_participating,
        num_5m_feeds=num_5m_feeds,
        num_1h_feeds=num_1h_feeds,
    )
    
    # Override the current iteration profit (recent_metrics() would have read cumulative)
    # total_pdr_profit is the profit for THIS iteration only
    # The cumulative is already stored correctly in aggregated_st.pdr_profits_OCEAN
    log_line.pdr_profit_OCEAN = total_pdr_profit  # Current iteration profit
    log_line.trader_profit_USD = total_trader_profit_this_iter  # Current iteration trader profit
    
    log_line.log_line()


# ========================================================================
# actual cli implementations. Given in same order as HELP_LONG


# do_help() is implemented in cli_arguments and imported, so nothing needed here


@enforce_types
def do_sim(args, nested_args=None):
    # Set log file for sim mode (both service and manual runs)
    import os
    os.environ["OUTPUT_LOG_FILE"] = "output_sim.txt"
    
    ppss = PPSS(
        yaml_filename=args.PPSS_FILE,
        network="development",
        nested_override_args=nested_args,
    )
    if not ppss.sim_ss.use_own_model:
        ppss = PPSS(
            yaml_filename=args.PPSS_FILE,
            network="sapphire-mainnet",
            nested_override_args=nested_args,
        )
    
    # Process ALL feedsets (matching mainnet behavior)
    feedsets = ppss.predictoor_ss.predict_train_feedsets
    if len(feedsets) == 0:
        raise ValueError("No predict_train_feedsets configured")
    
    logger.info("Simulation will process %d feed(s): %s", 
                len(feedsets), [str(fs.predict) for fs in feedsets])
    
    # Create SimEngine instances for all feedsets
    sim_engines = [SimEngine(ppss, feedset) for feedset in feedsets]
    
    # Load data once for all feeds (optimization)
    f = OhlcvDataFactory(ppss.lake_ss)
    mergedohlcv_df = f.get_mergedohlcv_df()
    logger.info("OHLCV data loaded: %d rows", len(mergedohlcv_df))
    
    # Initialize all engines
    for engine in sim_engines:
        engine._init_loop_attributes()
    
    # Log simulation mode
    if ppss.sim_ss.mainnet_validation_mode:
        logger.info("=" * 80)
        logger.info(" " * 20 + "SIMULATION MODE: MAINNET VALIDATION")
        logger.info(" " * 20 + "Using testshift=0 (like mainnet) on recent data slices")
        logger.info(" " * 20 + "Processing all feeds: Train ALL first, then Predict ALL")
        logger.info("=" * 80)
    else:
        logger.info("=" * 80)
        logger.info(" " * 20 + "SIMULATION MODE: TRADITIONAL BACKTESTING")
        logger.info(" " * 20 + "Using testshift for historical backtesting")
        logger.info(" " * 20 + "Processing all feeds: Train ALL first, then Predict ALL")
        logger.info("=" * 80)
    
    # Reset global cumulative profit counters for new simulation
    global _aggregated_cumulative_pdr_profit, _aggregated_cumulative_trader_profit
    _aggregated_cumulative_pdr_profit = 0.0
    _aggregated_cumulative_trader_profit = 0.0
    
    # Main loop: Match mainnet behavior - train all feeds first, then predict all feeds
    test_n = ppss.sim_ss.test_n
    base_timeframe_ms = 5 * 60 * 1000  # 5 minutes in milliseconds
    
    for test_i in range(test_n):
        # Check if training is due for any feed (use first engine's iter_number as reference)
        # All engines should have the same iter_number, so we check the first one
        first_engine = sim_engines[0]
        first_engine.st.iter_number += 1  # Increment once for all engines
        iter_number = first_engine.st.iter_number
        
        # Sync iter_number across all engines
        for engine in sim_engines[1:]:
            engine.st.iter_number = iter_number
        
        # Calculate the current timestamp for this iteration
        # Each iteration advances by 5 minutes from the start timestamp
        # iter_number - 1 because iter #1 is training (no prediction yet)
        from pdr_backend.util.time_types import UnixTimeMs
        if iter_number > 1:
            # Calculate timestamp: start + (iter_number - 1) * 5 minutes
            current_ut = UnixTimeMs(ppss.lake_ss.st_timestamp + (iter_number - 1) * base_timeframe_ms)
        else:
            # First iteration (training), use start timestamp
            current_ut = ppss.lake_ss.st_timestamp
        
        # Determine which feeds to process based on time (matching live bot logic)
        # Use extended feeds (1h) only at top of hour (minute == 0)
        from datetime import datetime
        dt = current_ut.to_dt()
        is_top_of_hour = dt.minute == 0
        
        # Filter feedsets based on time
        pdr_ss = ppss.predictoor_ss
        try:
            base_feed_count = pdr_ss.base_feed_count
            base_feeds_only = pdr_ss.base_feeds_only
        except (AttributeError, KeyError):
            # Defaults if not configured
            base_feed_count = 10
            base_feeds_only = True
        
        if is_top_of_hour:
            # At top of hour: process all feeds (5m + 1h)
            active_engines = sim_engines
        elif base_feeds_only:
            # Not at top of hour: process only base feeds (5m)
            active_engines = sim_engines[:base_feed_count]
        else:
            # Process all feeds if base_feeds_only is False
            active_engines = sim_engines
        
        # Check if training is due (matching mainnet pattern)
        train_every = ppss.predictoor_ss.aimodel_ss.train_every_n_epochs
        training_due = (
            any(engine.model is None for engine in sim_engines) or
            (iter_number - 1) % train_every == 0
        )
        
        if training_due:
            # TRAIN ALL FEEDS FIRST (matching mainnet)
            # Note: Always train all feeds, but only predict active feeds
            import time
            from concurrent.futures import ThreadPoolExecutor, as_completed
            training_start_time = time.time()
            
            logger.info("")
            logger.info("=" * 80)
            logger.info(" " * 20 + "TRAINING CYCLE: Iter #%d (train_every=%d)", iter_number, train_every)
            logger.info(" " * 20 + "Training all %d feed(s)...", len(sim_engines))
            logger.info("=" * 80)
            
            # OPTIMIZATION: Train feeds in parallel to match mainnet behavior (3 workers for RTX 3090)
            max_parallel_workers = 3  # Train 3 feeds simultaneously (same as mainnet)
            total_feeds = len(sim_engines)
            
            logger.info("PARALLEL TRAINING MODE: Training %d feeds with %d parallel workers", 
                       total_feeds, max_parallel_workers)
            logger.info("Expected time: ~%d minutes (vs %d minutes sequential)", 
                       (total_feeds + max_parallel_workers - 1) // max_parallel_workers * 2, total_feeds * 2)
            logger.info("=" * 80)
            
            def train_feed_wrapper(feed_data):
                """Wrapper function for parallel training with error handling"""
                feed_idx, engine = feed_data
                try:
                    logger.info("[PARALLEL] Starting training feed %d/%d: %s", 
                              feed_idx, total_feeds, engine.predict_feed)
                    # Clone DataFrame for thread safety (Polars DataFrames use Arc internally)
                    mergedohlcv_df_clone = mergedohlcv_df.clone()
                    engine._train_one_iter(test_i, mergedohlcv_df_clone)
                    logger.info("[PARALLEL] ✓ Completed training feed %d/%d: %s", 
                              feed_idx, total_feeds, engine.predict_feed)
                    return engine, feed_idx, None
                except Exception as e:
                    logger.error(f"[PARALLEL] ✗ Error training feed {feed_idx}/{total_feeds} ({engine.predict_feed}): {e}", exc_info=True)
                    return engine, feed_idx, e
            
            # Prepare feed data list for parallel execution
            feed_data_list = [(idx, engine) for idx, engine in enumerate(sim_engines, 1)]
            
            # Train feeds in parallel using ThreadPoolExecutor
            # Threading works well here because TensorFlow releases GIL during GPU operations
            trained_count = 0
            failed_count = 0
            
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
                            engine, feed_idx, error = future.result()
                            if error is None:
                                trained_count += 1
                            else:
                                failed_count += 1
                        except Exception as e:
                            logger.error(f"[PARALLEL] Unexpected error in parallel training: {e}", exc_info=True)
                            failed_count += 1
            except Exception as e:
                logger.error(f"Critical error in parallel training setup: {e}", exc_info=True)
                # Fallback to sequential training if parallel fails
                logger.warning("Falling back to sequential training...")
                for feed_idx, engine in enumerate(sim_engines, 1):
                    try:
                        engine._train_one_iter(test_i, mergedohlcv_df)
                        trained_count += 1
                    except Exception as e2:
                        logger.error(f"Error training feed {feed_idx}/{len(sim_engines)} ({engine.predict_feed}): {e2}", exc_info=True)
                        failed_count += 1
            
            training_end_time = time.time()
            training_duration = training_end_time - training_start_time
            
            logger.info("=" * 80)
            logger.info(" " * 20 + "TRAINING COMPLETED for all %d feed(s)", len(sim_engines))
            logger.info(" " * 20 + "Success: %d, Failed: %d", trained_count, failed_count)
            logger.info(" " * 20 + "Total Training Time: %.2f seconds (%.2f minutes)", 
                       training_duration, training_duration / 60.0)
            logger.info("=" * 80)
            logger.info("")
            # After training, continue to prediction logic below (predict immediately after training)
            # This matches mainnet behavior: train → check if in prediction window → predict if possible
            # Don't skip predictions after training - models are now ready
        
        # PREDICT ALL FEEDS (matching mainnet) - Collect metrics for aggregation
        all_metrics = []
        for feed_idx, engine in enumerate(active_engines, 1):
            try:
                # Collect metrics without logging (log=False)
                metrics = engine._predict_one_iter(test_i, mergedohlcv_df, log=False)
                if metrics:
                    # Override timestamp with calculated current_ut for consistency
                    metrics['ut'] = current_ut
                    all_metrics.append(metrics)
            except Exception as e:
                logger.error(f"Error predicting feed {feed_idx}/{len(active_engines)} ({engine.predict_feed}): {e}", exc_info=True)
        
        # Aggregate metrics across all feeds and log once per iteration
        if all_metrics:
            _log_aggregated_metrics(all_metrics, ppss, iter_number, test_i, test_n, current_ut=current_ut)
    
    logger.info("Done all iters.")


@enforce_types
# pylint: disable=unused-argument
def do_predictoor(args, nested_args=None):
    ppss = args.PPSS
    agent = PredictoorAgent(ppss)
    agent.run()


@enforce_types
# pylint: disable=unused-argument
def do_trader(args, nested_args=None):
    ppss = args.PPSS
    approach = args.APPROACH

    if approach == 1:
        agent = TraderAgent1(ppss)
    elif approach == 2:
        agent = TraderAgent2(ppss)
    else:
        raise ValueError(f"Unknown trader approach {approach}")

    agent.run()


@enforce_types
def do_claim_OCEAN(args, nested_args=None):
    ppss = PPSS(
        yaml_filename=args.PPSS_FILE,
        network="sapphire-mainnet",
        nested_override_args=nested_args,
    )
    do_ocean_payout(ppss)


@enforce_types
def do_claim_ROSE(args, nested_args=None):
    ppss = PPSS(
        yaml_filename=args.PPSS_FILE,
        network="sapphire-mainnet",
        nested_override_args=nested_args,
    )
    do_rose_payout(ppss)


@enforce_types
def do_multisim(args, nested_args=None):
    # Set log file for multisim mode (both service and manual runs)
    import os
    os.environ["OUTPUT_LOG_FILE"] = "output_multi_sim.txt"
    
    d = PPSS.constructor_dict(
        yaml_filename=args.PPSS_FILE,
        nested_override_args=nested_args,
    )
    multisim_engine = MultisimEngine(d=d)
    multisim_engine.run()


@enforce_types
# pylint: disable=unused-argument
def do_deployer(args, nested_args=None):
    deployer_main(args)


@enforce_types
# pylint: disable=unused-argument
def do_ohlcv(args, nested_args=None):
    ppss = args.PPSS
    ohlcv_data_factory = OhlcvDataFactory(ppss.lake_ss)
    df = ohlcv_data_factory.get_mergedohlcv_df()
    print(df)


@enforce_types
# pylint: disable=unused-argument
def do_get_predictoors_info(args, nested_args=None):
    """
    @description
        The following args are post-lake filters:
        ST = Start time string (e.g. "2021-01-01")
        END = End time string (e.g. "2022-01-01")
        PDRS = List of predictoor addresses to filter on (e.g. ["0x1", "0x2"])
    """
    ppss = args.PPSS
    pdrs = args.PDRS or []
    get_predictoors_info_main(ppss, args.ST, args.END, pdrs)


@enforce_types
# pylint: disable=unused-argument
def do_get_predictions_info(args, nested_args=None):
    """
    @description
        The following args are post-lake filters:
        ST = Start time string (e.g. "2021-01-01")
        END = End time string (e.g. "2022-01-01")
        PDRS = List of feed addresses to filter on (e.g. ["0x1", "0x2"])
    """
    ppss = args.PPSS
    feeds = args.FEEDS or []
    get_predictions_info_main(ppss, args.ST, args.END, feeds)


@enforce_types
# pylint: disable=unused-argument
def do_get_traction_info(args, nested_args=None):
    """
    @description
        PQDIR = overrides lake parquet dir

        The following args are post-lake filters:
        ST = Start time string (e.g. "2021-01-01")
        END = End time string (e.g. "2022-01-01")
    """
    ppss = args.PPSS
    ppss.lake_ss.d["lake_dir"] = args.PQDIR
    get_traction_info_main(ppss, args.ST, args.END)


@enforce_types
# pylint: disable=unused-argument
def do_check_network(args, nested_args=None):
    ppss = args.PPSS
    check_network_main(ppss, args.LOOKBACK_HOURS)


@enforce_types
# pylint: disable=unused-argument
def do_trueval(args, nested_args=None, testing=False):
    ppss = args.PPSS
    predictoor_batcher_addr = ppss.web3_pp.get_address("PredictoorHelper")
    agent = TruevalAgent(ppss, predictoor_batcher_addr)

    agent.run(testing)


@enforce_types
# pylint: disable=unused-argument
def do_dfbuyer(args, nested_args=None):
    ppss = args.PPSS
    agent = DFBuyerAgent(ppss)
    agent.run()


@enforce_types
# pylint: disable=unused-argument
def do_publisher(args, nested_args=None):
    ppss = args.PPSS

    if ppss.web3_pp.network == "development":
        fund_accounts_with_OCEAN(ppss.web3_pp)
    publish_assets(ppss.web3_pp, ppss.publisher_ss)


@enforce_types
# pylint: disable=unused-argument
def do_topup(args, nested_args=None):
    ppss = args.PPSS
    topup_main(ppss)


@enforce_types
# pylint: disable=unused-argument
def do_create_accounts(args, nested_args=None):
    create_accounts(args.NUM)


@enforce_types
# pylint: disable=unused-argument
def do_print_balances(args, nested_args=None):
    ppss = args.PPSS
    account = args.ACCOUNT
    print_balances(account, ppss.web3_pp)


@enforce_types
# pylint: disable=unused-argument
def do_fund_accounts(args, nested_args=None):
    ppss = args.PPSS
    to_accounts = args.ACCOUNTS
    fund_accounts(Eth(args.TOKEN_AMOUNT), to_accounts, ppss.web3_pp, args.NATIVE_TOKEN)


@enforce_types
# pylint: disable=unused-argument
def do_deploy_pred_submitter_mgr(args, nested_args=None):
    ppss = args.PPSS
    contract_address = deploy_pred_submitter_mgr_contract(ppss.web3_pp)
    logger.info(
        "Prediction Submitter Manager Contract deployed at %s", contract_address
    )


@enforce_types
# pylint: disable=unused-argument
def do_sim_plots(args, nested_args=None):
    sim_dash(args)


@enforce_types
# pylint: disable=unused-argument
def do_arima_plots(args, nested_args=None):
    ppss = PPSS(
        yaml_filename=args.PPSS_FILE,
        network="development",
        nested_override_args=nested_args,
    )
    arima_dash(ppss, args.debug_mode)


@enforce_types
# pylint: disable=unused-argument
def do_dashboard(args, nested_args=None):
    predictoor_dash(args.PPSS, args.debug_mode)


@enforce_types
def _do_main():
    if len(sys.argv) <= 1 or sys.argv[1] == "help":
        do_help_short(0)
    if sys.argv[1] == "help_long":
        do_help_long(0)

    if sys.argv[1] == "lake" and sys.argv[2] in LAKE_SUBCOMMANDS:
        do_lake_subcommand(sys.argv[2:])
        return

    func_name = f"do_{sys.argv[1]}"
    func = globals().get(func_name)
    if func is None:
        do_help_long(1)

    parser = get_arg_parser(func_name)
    args, nested_args = parser.parse_known_args()

    do_log_args = func_name != "do_print_balances"
    if do_log_args:
        print_args(args, nested_args)

    func(args, nested_args)
