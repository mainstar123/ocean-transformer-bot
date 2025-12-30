import logging
import os
import uuid
from typing import Optional, Dict

import numpy as np
import polars as pl
from enforce_typing import enforce_types
from sklearn.metrics import log_loss, precision_recall_fscore_support
from statsmodels.stats.proportion import proportion_confint

from pdr_backend.aimodel.aimodel import Aimodel
from pdr_backend.aimodel.aimodel_data_factory import AimodelDataFactory
from pdr_backend.aimodel.aimodel_factory import AimodelFactory
from pdr_backend.aimodel.aimodel_plotdata import AimodelPlotdata
from pdr_backend.aimodel.ycont_to_ytrue import ycont_to_ytrue
from pdr_backend.predictoor.dynamic_stake_calculator import DynamicStakeCalculator
from pdr_backend.sim.dynamic_slot_data import DynamicSlotDataLoader
from pdr_backend.cli.arg_feed import ArgFeed
from pdr_backend.cli.arg_timeframe import ArgTimeframe
from pdr_backend.cli.predict_train_feedsets import PredictTrainFeedset
from pdr_backend.lake.ohlcv_data_factory import OhlcvDataFactory
from pdr_backend.ppss.ppss import PPSS
from pdr_backend.sim.sim_chain_predictions import SimChainPredictions
from pdr_backend.sim.sim_logger import SimLogLine
from pdr_backend.sim.sim_plotter import SimPlotter
from pdr_backend.sim.sim_trader import SimTrader
from pdr_backend.sim.sim_state import SimState
from pdr_backend.util.currency_types import Eth
from pdr_backend.util.strutil import shift_one_earlier
from pdr_backend.util.time_types import UnixTimeMs, UnixTimeS

logger = logging.getLogger("sim_engine")


# pylint: disable=too-many-instance-attributes
class SimEngine:
    @enforce_types
    def __init__(
        self,
        ppss: PPSS,
        predict_train_feedset: PredictTrainFeedset,
        multi_id: Optional[str] = None,
    ):
        self.predict_train_feedset = predict_train_feedset
        assert isinstance(self.predict_feed, ArgFeed)
        assert self.predict_feed.signal == "close", "only operates on close predictions"
        self.ppss = ppss

        # can be disabled by calling disable_realtime_state()
        self.do_state_updates = True

        self.st = SimState()

        self.trader = SimTrader(ppss, self.predict_feed)

        self.sim_plotter = SimPlotter()

        self.logfile = ""

        if multi_id:
            self.multi_id = multi_id
        else:
            self.multi_id = str(uuid.uuid4())

        # timestamp -> prob up
        self.chain_predictions_map: Dict[int, float] = {}
        self.model: Optional[Aimodel] = None
        
        # Initialize dynamic stake calculator if enabled
        self.dynamic_stake_calc = None
        dynamic_config = ppss.predictoor_ss.dynamic_staking_config
        if dynamic_config and dynamic_config.get("enabled", False):
            self.dynamic_stake_calc = DynamicStakeCalculator(dynamic_config)
            logger.info("Dynamic staking enabled in simulation")
        
        # Initialize dynamic slot data loader if enabled
        self.dynamic_slot_loader = None
        sim_config = ppss.predictoor_ss.d.get("sim_only", {})
        use_dynamic_slot_data = sim_config.get("use_dynamic_slot_data", False)
        if use_dynamic_slot_data:
            self.dynamic_slot_loader = DynamicSlotDataLoader(
                ppss.lake_ss.lake_dir,
                use_dynamic=True
            )
            logger.info("Dynamic slot data loading enabled in simulation")

    @property
    def predict_feed(self) -> ArgFeed:
        return self.predict_train_feedset.predict

    @enforce_types
    def _init_loop_attributes(self):
        # Use fixed log filename from environment variable
        # Default to output_sim.txt if not set (should always be set by CLI functions)
        output_log_file = os.environ.get("OUTPUT_LOG_FILE", "output_sim.txt")
        
        # If full path provided, use it; otherwise use log_dir
        if os.path.isabs(output_log_file):
            base_logfile = output_log_file
        else:
            base_logfile = os.path.join(self.ppss.sim_ss.log_dir, output_log_file)
        
        # In multisim mode (parallel execution), use unique log files per feed to avoid permission errors
        # Check if we're in multisim mode by checking if OUTPUT_LOG_FILE contains "multi_sim"
        is_multisim = "multi_sim" in output_log_file.lower()
        if is_multisim and self.multi_id:
            # Use unique log file per feed using multi_id
            base_name, ext = os.path.splitext(base_logfile)
            self.logfile = f"{base_name}_{self.multi_id[:8]}{ext}"
        else:
            self.logfile = base_logfile

        # Check if a file handler for this log file already exists to avoid duplicate handlers
        # This prevents permission errors when multiple threads try to write to the same file
        handler_exists = False
        for handler in logger.handlers:
            if isinstance(handler, logging.FileHandler) and handler.baseFilename == self.logfile:
                handler_exists = True
                break
        
        if not handler_exists:
            fh = logging.FileHandler(self.logfile)
            fh.setLevel(logging.INFO)
            logger.addHandler(fh)

        self.st.init_loop_attributes()
        logger.info("Initialize plot data.")
        self.sim_plotter.init_state(self.multi_id)

        # fetch predictions data
        if not self.ppss.sim_ss.use_own_model:
            self.load_chain_prediction_data()

    @enforce_types
    def load_chain_prediction_data(self):
        SimChainPredictions.verify_use_chain_data_in_syms_dependencies(self.ppss)
        if not SimChainPredictions.verify_prediction_data(self.ppss):
            raise Exception("Couldn't get prediction data")
        self.chain_predictions_map = SimChainPredictions.get_predictions_data(
            UnixTimeMs(self.ppss.lake_ss.st_timestamp).to_seconds(),
            UnixTimeMs(self.ppss.lake_ss.fin_timestamp).to_seconds(),
            self.ppss,
            self.predict_feed,
        )

    @enforce_types
    def run(self, mergedohlcv_df: Optional[pl.DataFrame] = None):
        logger.info("Start run")
        self._init_loop_attributes()

        if mergedohlcv_df is None:
            f = OhlcvDataFactory(self.ppss.lake_ss)
            mergedohlcv_df = f.get_mergedohlcv_df()

        # Log simulation mode
        if self.ppss.sim_ss.mainnet_validation_mode:
            logger.info("=" * 80)
            logger.info(" " * 20 + "SIMULATION MODE: MAINNET VALIDATION")
            logger.info(" " * 20 + "Using testshift=0 (like mainnet) on recent data slices")
            logger.info("=" * 80)
        else:
            logger.info("=" * 80)
            logger.info(" " * 20 + "SIMULATION MODE: TRADITIONAL BACKTESTING")
            logger.info(" " * 20 + "Using testshift for historical backtesting")
            logger.info("=" * 80)

        # main loop!
        for test_i in range(self.ppss.sim_ss.test_n):
            self.run_one_iter(test_i, mergedohlcv_df)

        logger.info("Done all iters.")

    # pylint: disable=too-many-statements# pylint: disable=too-many-statements
    @enforce_types
    def run_one_iter(self, test_i: int, mergedohlcv_df: pl.DataFrame):
        """Legacy method - kept for backward compatibility. 
        For new code, use _train_one_iter and _predict_one_iter separately."""
        ppss, pdr_ss, st = self.ppss, self.ppss.predictoor_ss, self.st
        
        # iter_number is 1-indexed (matches display: Iter #1, #2, #3, ...)
        # Increment it before checking (so first iteration is 1, not 0)
        self.st.iter_number += 1
        
        # Train on first iteration (Iter #1) and every train_every_n_epochs
        training_due = (
            self.model is None
            or (self.st.iter_number - 1) % pdr_ss.aimodel_ss.train_every_n_epochs == 0
        )
        
        if training_due:
            self._train_one_iter(test_i, mergedohlcv_df)
            return
        
        self._predict_one_iter(test_i, mergedohlcv_df)
    
    @enforce_types
    def _prepare_data(self, test_i: int, mergedohlcv_df: pl.DataFrame):
        """Helper method to prepare data for training or prediction. Returns common data structures."""
        ppss, pdr_ss = self.ppss, self.ppss.predictoor_ss
        
        # MAINNET VALIDATION MODE: Use testshift=0 (like mainnet) on recent data slices
        if ppss.sim_ss.mainnet_validation_mode:
            test_n = ppss.sim_ss.test_n
            rows_to_exclude = test_n - test_i
            if rows_to_exclude > 0 and rows_to_exclude < len(mergedohlcv_df):
                historical_df = mergedohlcv_df[:-rows_to_exclude]
            else:
                historical_df = mergedohlcv_df
            testshift = 0
            working_df = historical_df
        else:
            testshift = ppss.sim_ss.test_n - test_i - 1
            working_df = mergedohlcv_df
        
        data_f = AimodelDataFactory(pdr_ss)  # type: ignore[arg-type]
        predict_feed = self.predict_train_feedset.predict
        feed_str = str(predict_feed)
        train_feeds = self.predict_train_feedset.train_on
        features = self.predict_train_feedset.ta_features
        
        X, ytran, yraw, x_df, _ = data_f.create_xy(
            working_df, testshift, predict_feed, train_feeds, ta_features=features
        )
        
        st_, fin = 0, X.shape[0] - 1
        X_train, X_test = X[st_:fin, :], X[fin : fin + 1, :]
        ytran_train, _ = ytran[st_:fin], ytran[fin : fin + 1]
        
        cur_close = yraw[-1] if len(yraw) > 0 else 0.0
        cur_high, cur_low = data_f.get_highlow(working_df, predict_feed, testshift)
        
        # Get next_close for accuracy calculation
        if ppss.sim_ss.mainnet_validation_mode:
            close_col = f"{predict_feed.exchange}:{predict_feed.pair}:close"
            if rows_to_exclude > 0 and rows_to_exclude < len(mergedohlcv_df) and close_col in mergedohlcv_df.columns:
                # Get the timestamp of the last row in working_df (current prediction time)
                if "timestamp" in working_df.columns and len(working_df) > 0 and "timestamp" in mergedohlcv_df.columns:
                    try:
                        current_timestamp = int(working_df["timestamp"][len(working_df) - 1])
                        timeframe = predict_feed.timeframe
                        next_timestamp = current_timestamp + timeframe.ms
                        
                        # Use Polars to find the row with the next timestamp (more efficient and accurate)
                        next_row = mergedohlcv_df.filter(
                            pl.col("timestamp") >= next_timestamp
                        ).head(1)
                        
                        if len(next_row) > 0 and close_col in next_row.columns:
                            next_close = float(next_row[close_col][0])
                        else:
                            # Fallback: use index-based calculation (add 1 to get the next row)
                            true_next_idx = len(mergedohlcv_df) - rows_to_exclude
                            if true_next_idx >= 0 and true_next_idx < len(mergedohlcv_df):
                                next_close = float(mergedohlcv_df[close_col][true_next_idx])
                            else:
                                next_close = cur_close
                    except Exception as e:
                        logger.debug(f"Error calculating next_close using timestamp: {e}, falling back to index-based")
                        # Fallback: use index-based calculation
                        true_next_idx = len(mergedohlcv_df) - rows_to_exclude
                        if true_next_idx >= 0 and true_next_idx < len(mergedohlcv_df):
                            next_close = float(mergedohlcv_df[close_col][true_next_idx])
                        else:
                            next_close = cur_close
                else:
                    # Fallback if timestamp columns missing
                    true_next_idx = len(mergedohlcv_df) - rows_to_exclude
                    if true_next_idx >= 0 and true_next_idx < len(mergedohlcv_df):
                        next_close = float(mergedohlcv_df[close_col][true_next_idx])
                    else:
                        next_close = cur_close
            else:
                next_close = cur_close
        else:
            next_close = yraw[-1] if len(yraw) > 0 else cur_close
        
        transform = pdr_ss.aimodel_data_ss.transform
        if transform == "None":
            y_thr = cur_close
        else:
            y_thr = 0.0
        ytrue = ycont_to_ytrue(ytran, y_thr)
        ytrue_train, _ = ytrue[st_:fin], ytrue[fin : fin + 1]
        
        return {
            'working_df': working_df,
            'testshift': testshift,
            'X_train': X_train,
            'X_test': X_test,
            'ytran_train': ytran_train,
            'ytrue_train': ytrue_train,
            'yraw': yraw,
            'cur_close': cur_close,
            'next_close': next_close,
            'cur_high': cur_high,
            'cur_low': cur_low,
            'y_thr': y_thr,
            'transform': transform,
            'feed_str': feed_str,
            'x_df': x_df,
        }
    
    @enforce_types
    def _train_one_iter(self, test_i: int, mergedohlcv_df: pl.DataFrame):
        """Train the model for this feed. Called when training is due."""
        ppss, pdr_ss, st = self.ppss, self.ppss.predictoor_ss, self.st
        data = self._prepare_data(test_i, mergedohlcv_df)
        
        feed_str = data['feed_str']
        X_train = data['X_train']
        ytran_train = data['ytran_train']
        ytrue_train = data['ytrue_train']
        y_thr = data['y_thr']
        
        # Diagnostic logging before training
        n_True_train = int(sum(ytrue_train))
        n_False_train = int(len(ytrue_train) - n_True_train)
        ytran_min = float(np.min(ytran_train)) if len(ytran_train) > 0 else 0.0
        ytran_max = float(np.max(ytran_train)) if len(ytran_train) > 0 else 0.0
        ytran_mean = float(np.mean(ytran_train)) if len(ytran_train) > 0 else 0.0
        ytran_std = float(np.std(ytran_train)) if len(ytran_train) > 0 else 0.0
        
        # Match mainnet logging format with banner-style logs
        logger.info("")
        logger.info("=" * 80)
        logger.info(" " * 20 + "TRAINING FEED: %s", feed_str)
        logger.info("=" * 80)
        logger.info(
            "Training model for feed: %s (iter=%d, train_every=%d, test_i=%d)",
            feed_str, self.st.iter_number, pdr_ss.aimodel_ss.train_every_n_epochs, test_i
        )
        logger.info(
            "Training data: %d samples, n_True=%d, n_False=%d, "
            "ytran range=[%.6f, %.6f], mean=%.6f, std=%.6f, "
            "y_thr=%.6f, transform=%s",
            len(ytrue_train), n_True_train, n_False_train,
            ytran_min, ytran_max, ytran_mean, ytran_std,
            y_thr, data['transform']
        )
        if n_True_train == 0 or n_False_train == 0:
            logger.warning(
                "WARNING: Training data has only one class! "
                "This will cause fallback to DummyClassifier (0%% accuracy). "
                "Check data preprocessing and ytrue generation."
            )
        model_f = AimodelFactory(pdr_ss.aimodel_ss, autoregressive_n=pdr_ss.aimodel_data_ss.autoregressive_n)
        self.model = model_f.build(X_train, ytrue_train, ytran_train, y_thr)
        logger.info("=" * 80)
        logger.info(" " * 20 + "TRAINING COMPLETED: %s", feed_str)
        logger.info("=" * 80)
        logger.info("")
    
    @enforce_types
    def _predict_one_iter(self, test_i: int, mergedohlcv_df: pl.DataFrame, log: bool = True):
        """Make prediction for this feed. Called when prediction is due.
        
        @arguments
          log: If True, log immediately (legacy behavior). If False, return metrics for aggregation.
        """
        ppss, pdr_ss, st = self.ppss, self.ppss.predictoor_ss, self.st
        transform = pdr_ss.aimodel_data_ss.transform
        stake_amt = pdr_ss.stake_amount.amt_eth
        
        data = self._prepare_data(test_i, mergedohlcv_df)
        
        working_df = data['working_df']
        testshift = data['testshift']
        X_test = data['X_test']
        cur_close = data['cur_close']
        next_close = data['next_close']
        cur_high = data['cur_high']
        cur_low = data['cur_low']
        feed_str = data['feed_str']
        x_df = data['x_df']
        
        predict_feed = self.predict_train_feedset.predict
        pdr_ss = self.ppss.predictoor_ss
        
        # Get static fallback values
        static_others_stake = pdr_ss.get_others_stake_for_feed(feed_str).amt_eth
        static_revenue = pdr_ss.revenue.amt_eth
        static_others_accuracy = pdr_ss.get_others_accuracy_for_feed(feed_str)
        
        # Calculate slot timestamp for dynamic slot data
        close_col = f"{predict_feed.exchange}:{predict_feed.pair}:close"
        slot_ts = UnixTimeS(0)
        timeframe: ArgTimeframe = predict_feed.timeframe  # type: ignore
        if close_col in working_df.columns and "timestamp" in working_df.columns:
            df_len = len(working_df)
            if testshift < df_len:
                row_idx = df_len - testshift - 1
                if row_idx >= 0 and row_idx < df_len:
                    timestamp_ms = int(working_df["timestamp"][row_idx])
                    timestamp_s = timestamp_ms // 1000
                    if timestamp_s > 0:
                        prev_slot_ts = timestamp_s - timeframe.s
                        if prev_slot_ts > 0:
                            slot_ts = UnixTimeS(prev_slot_ts)
        
        # Use dynamic values if available
        if self.dynamic_slot_loader is not None and slot_ts > 0:
            others_stake = self.dynamic_slot_loader.get_others_stake(
                feed_str, slot_ts, static_others_stake
            )
            revenue = self.dynamic_slot_loader.get_revenue(
                feed_str, slot_ts, static_revenue
            )
        else:
            others_stake = static_others_stake
            revenue = static_revenue
        
        # Current time
        if ppss.sim_ss.mainnet_validation_mode:
            # In mainnet validation mode, calculate timestamp based on test_i position
            # We predict backward from the most recent available data (or current time)
            # test_i=0 predicts for the most recent timestamp
            # test_i=test_n-1 predicts for test_n-1 timeframes before the most recent
            test_n = ppss.sim_ss.test_n
            
            # CRITICAL FIX: Use the latest of (current time, last data timestamp)
            # This ensures we predict recent data, but also works if data doesn't extend to "now"
            if "timestamp" in mergedohlcv_df.columns and len(mergedohlcv_df) > 0:
                last_data_timestamp = int(mergedohlcv_df["timestamp"].to_list()[-1])
                current_time = UnixTimeMs.now()
                # Use the more recent of the two (current time or last data timestamp)
                # UnixTimeMs is an int subclass, so we can compare directly
                reference_timestamp = max(last_data_timestamp, int(current_time))
            else:
                # Fallback: use current time if no data available
                reference_timestamp = int(UnixTimeMs.now())
            
            # Calculate how many timeframes back from the reference we should predict
            # test_i=0: predict for reference time (0 timeframes back)
            # test_i=1: predict for 1 timeframe before reference
            # etc.
            timeframes_back = test_n - test_i - 1
            prediction_offset = timeframes_back * timeframe.ms
            ut = UnixTimeMs(reference_timestamp - prediction_offset)
        else:
            recent_ut = UnixTimeMs(int(working_df["timestamp"].to_list()[-1]))
            ut = UnixTimeMs(recent_ut - testshift * timeframe.ms)
        
        # Predict price direction
        prob_up: float = 0.0
        if self.ppss.sim_ss.use_own_model:
            prob_up = float(self.model.predict_ptrue(X_test)[0])
        else:
            ut_seconds = ut.to_seconds()
            if not ut_seconds in self.chain_predictions_map:
                logger.error("No prediction found at time %s", ut_seconds)
                return
            prob_up = float(self.chain_predictions_map[ut_seconds])
        
        prob_down: float = 1.0 - prob_up
        conf_up = float((prob_up - 0.5) * 2.0)
        conf_down = float((prob_down - 0.5) * 2.0)
        conf_threshold = self.ppss.trader_ss.sim_confidence_threshold
        pred_up: bool = prob_up > 0.5 and conf_up > conf_threshold
        pred_down: bool = prob_up < 0.5 and conf_down > conf_threshold
        # Don't append to probs_up here - wait until we know if we have ground truth
        # This ensures probs_up and ytrues stay in sync
        
        # Calculate stake amount (use dynamic staking if enabled)
        acct_up_profit = acct_down_profit = 0.0
        base_stake = Eth(stake_amt)
        dynamic_stake_multipliers = None
        current_model_accuracy = None
        up_total_stake = None
        down_total_stake = None
        
        if self.dynamic_stake_calc is not None:
            ohlcv_array = None
            try:
                if close_col in working_df.columns:
                    closes = working_df[close_col].to_numpy()
                    ohlcv_array = closes.reshape(-1, 1)
            except Exception as e:
                logger.warning(f"Could not extract OHLCV data for volatility: {e}")
            
            up_total_stake = others_stake * 0.5
            down_total_stake = others_stake * 0.5
            current_model_accuracy = self.dynamic_stake_calc.get_current_accuracy()
            
            accuracy_mult = self.dynamic_stake_calc.get_accuracy_multiplier(current_model_accuracy)
            volatility_mult = self.dynamic_stake_calc.get_volatility_factor(ohlcv_array)
            confidence_mult = self.dynamic_stake_calc.get_confidence_factor(
                prob_up, prob_down, up_total_stake, down_total_stake
            )
            performance_mult = self.dynamic_stake_calc.get_performance_factor()
            sales_mult = self.dynamic_stake_calc.get_sales_influence()
            total_mult = accuracy_mult * volatility_mult * confidence_mult * performance_mult * sales_mult
            
            dynamic_stake_multipliers = {
                "accuracy_mult": accuracy_mult,
                "volatility_mult": volatility_mult,
                "confidence_mult": confidence_mult,
                "performance_mult": performance_mult,
                "sales_mult": sales_mult,
                "total_mult": total_mult,
            }
            
            dynamic_stake = self.dynamic_stake_calc.calculate_dynamic_stake(
                base_stake=base_stake,
                model_accuracy=current_model_accuracy,
                prob_up=prob_up,
                prob_down=prob_down,
                up_total_stake=up_total_stake,
                down_total_stake=down_total_stake,
                ohlcv_data=ohlcv_array,
            )
            stake_amt = dynamic_stake.amt_eth
        
        # Calculate stakes based on approach
        pdr_ss = self.ppss.predictoor_ss
        approach = pdr_ss.approach
        
        # CRITICAL: Ensure approach is an integer (not string)
        if isinstance(approach, str):
            approach = int(approach)
        
        # Debug logging for approach 3
        if approach == 3:
            logger.debug(f"Approach 3 detected: type={type(approach)}, value={approach}, prob_up={prob_up:.3f}, stake_amt={stake_amt:.3f}")
        
        if approach == 1:
            # Approach 1: 50/50 split
            stake_up = stake_amt * 0.5
            stake_down = stake_amt * 0.5
        elif approach == 2:
            # Approach 2: Two-sided model-based (prob_up vs prob_down)
            stake_up = stake_amt * prob_up
            stake_down = stake_amt * (1.0 - prob_up)
        elif approach == 3:
            # Approach 3: One-sided model-based
            # First calculate like approach 2 (two-sided)
            stake_up_temp = stake_amt * prob_up
            stake_down_temp = stake_amt * (1.0 - prob_up)
            
            # Then make it one-sided: stake only on the side with higher stake
            # CRITICAL: Use explicit comparison with small epsilon to handle floating point precision
            epsilon = 1e-10
            if stake_up_temp > stake_down_temp + epsilon:
                # Stake only on UP side - stake the difference
                stake_up = stake_up_temp - stake_down_temp
                stake_down = 0.0
            elif stake_down_temp > stake_up_temp + epsilon:
                # Stake only on DOWN side - stake the difference
                stake_up = 0.0
                stake_down = stake_down_temp - stake_up_temp
            else:
                # Equal stakes (within epsilon) = no stake (uncertain)
                stake_up = 0.0
                stake_down = 0.0
            
            # CRITICAL: Ensure exactly zero (not just close to zero) for one-sided approach
            # This prevents any floating point precision issues from showing non-zero values
            if abs(stake_up) < epsilon:
                stake_up = 0.0
            if abs(stake_down) < epsilon:
                stake_down = 0.0
            
            # Debug logging to verify one-sided staking
            logger.debug(f"Approach 3 stakes: stake_up={stake_up:.6f}, stake_down={stake_down:.6f}, stake_up_temp={stake_up_temp:.6f}, stake_down_temp={stake_down_temp:.6f}")
        else:
            # Default to approach 2 if approach is invalid
            logger.warning(f"Unknown approach {approach}, defaulting to approach 2")
            stake_up = stake_amt * prob_up
            stake_down = stake_amt * (1.0 - prob_up)
        
        acct_up_profit -= stake_up
        acct_down_profit -= stake_down
        
        profit = self.trader.trade_iter(
            cur_close, pred_up, pred_down, conf_up, conf_down, cur_high, cur_low
        )
        st.trader_profits_USD.append(profit)
        
        # Observe true price
        if abs(next_close - cur_close) < 1e-10:
            logger.debug(
                f"Iter #{self.st.iter_number} (test_i={test_i}) for feed {feed_str}: "
                f"Constant prices or missing next_close (cur_close={cur_close:.6f}, next_close={next_close:.6f}). "
                f"Skipping accuracy calculation for this iteration."
            )
            true_up = None
            # Don't append to probs_up or ytrues when prices are constant
        else:
            true_up = next_close > cur_close
            # Only append to both when we have valid ground truth
            # This ensures probs_up and ytrues stay in sync
            st.probs_up.append(prob_up)
            st.ytrues.append(true_up)
        
        # Update dynamic stake calculator
        if self.dynamic_stake_calc is not None and true_up is not None:
            pred_up_bool = prob_up > 0.5
            was_correct = (pred_up_bool and true_up) or (not pred_up_bool and not true_up)
            self.dynamic_stake_calc.update_performance(was_correct)
        
        # Update classifier metrics
        if true_up is not None:
            # Now that we only append to probs_up when we also append to ytrues,
            # they should always have the same length
            n_correct = sum(np.array(st.ytrues) == np.array(st.ytrues_hat))
            n_trials = len(st.ytrues)
            acc_est = n_correct / n_trials if n_trials > 0 else 0.0
            acc_l, acc_u = proportion_confint(count=n_correct, nobs=n_trials) if n_trials > 0 else (0.0, 0.0)
            (precision, recall, f1, _) = precision_recall_fscore_support(
                st.ytrues, st.ytrues_hat, average="binary", zero_division=0.0
            )
            if len(st.ytrues) > 0 and min(st.ytrues) == max(st.ytrues):
                loss = 3.0
            elif len(st.ytrues) > 0:
                loss = log_loss(st.ytrues, st.probs_up)
            else:
                loss = 3.0
            yerr = 0.0
            if self.model.do_regr:
                pred_ycont = self.model.predict_ycont(X_test)[0]
                if transform == "None":
                    pred_next_close = pred_ycont
                else:
                    relchange = pred_ycont
                    pred_next_close = cur_close + relchange * cur_close
                yerr = next_close - pred_next_close
            st.aim.update(acc_est, acc_l, acc_u, f1, precision, recall, loss, yerr)
        else:
            recent = st.recent_metrics()
            if recent["acc_est"] is None:
                st.aim.update(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 3.0, 0.0)
            else:
                st.aim.update(
                    recent["acc_est"], recent["acc_l"], recent["acc_u"],
                    recent["f1"], recent["precision"], recent["recall"],
                    recent["loss"], recent["yerr"]
                )
        
        # Track predictoor profit
        tot_stake = others_stake + stake_amt
        if self.dynamic_slot_loader is not None and slot_ts > 0:
            others_accuracy = self.dynamic_slot_loader.get_others_accuracy(
                feed_str, slot_ts, lookback_slots=100, fallback_value=static_others_accuracy
            )
        else:
            others_accuracy = static_others_accuracy
        others_stake_correct = others_stake * others_accuracy
        
        if true_up is not None:
            if true_up:
                tot_stake_correct = others_stake_correct + stake_up
                percent_to_me = stake_up / tot_stake_correct
                acct_up_profit += (revenue + tot_stake) * percent_to_me
            else:
                tot_stake_correct = others_stake_correct + stake_down
                percent_to_me = stake_down / tot_stake_correct
                acct_down_profit += (revenue + tot_stake) * percent_to_me
        pdr_profit_OCEAN = acct_up_profit + acct_down_profit
        st.pdr_profits_OCEAN.append(pdr_profit_OCEAN)
        
        # Return metrics for aggregation (caller will log once per iteration across all feeds)
        metrics = {
            'ppss': ppss,
            'st': st,
            'test_i': test_i,
            'ut': ut,
            'acct_up_profit': float(acct_up_profit),
            'acct_down_profit': float(acct_down_profit),
            'stake_up': float(stake_up),
            'stake_down': float(stake_down),
            'base_stake': base_stake.amt_eth,
            'final_stake': stake_amt,
            'dynamic_stake_multipliers': dynamic_stake_multipliers,
            'current_model_accuracy': current_model_accuracy,
            'others_stake': others_stake,
            'revenue': revenue,
            'others_accuracy': others_accuracy,
            'up_total_stake': up_total_stake,
            'down_total_stake': down_total_stake,
            'feed_str': feed_str,
            'pdr_profit_OCEAN': float(pdr_profit_OCEAN),
        }
        
        # Log immediately if requested (legacy behavior)
        # New code in cli_module.py will set log=False and aggregate metrics across all feeds
        if log:
            SimLogLine(
                ppss, st, test_i, ut, float(acct_up_profit), float(acct_down_profit),
                stake_up=stake_up, stake_down=stake_down,
                base_stake=base_stake.amt_eth, final_stake=stake_amt,
                dynamic_stake_multipliers=dynamic_stake_multipliers,
                current_model_accuracy=current_model_accuracy,
                others_stake=others_stake, revenue=revenue,
                others_accuracy=others_accuracy,
                up_total_stake=up_total_stake, down_total_stake=down_total_stake,
            ).log_line()
        
        # Return metrics for aggregation (can be ignored by legacy code)
        return metrics
        
        # Save state
        save_state, is_final_state = self.save_state(test_i, self.ppss.sim_ss.test_n)
        if save_state:
            colnames = [shift_one_earlier(colname) for colname in list(x_df.columns)]
            most_recent_x = data['X_train'][-1, :] if len(data['X_train']) > 0 else X_test[0, :]
            d = AimodelPlotdata(
                self.model, data['X_train'], data['ytrue_train'], data['ytran_train'],
                data['y_thr'], colnames, most_recent_x
            )
            self.sim_plotter.save_state(self.st, d, is_final_state)

    def disable_realtime_state(self):
        self.do_state_updates = False

    @enforce_types
    def save_state(self, i: int, N: int):
        "Save state on this iteration Y/N?"
        if self.ppss.sim_ss.is_final_iter(i):
            return True, True

        # don't save if disabled
        if not self.do_state_updates:
            return False, False

        # don't save first 5 iters -> not interesting
        # then save the next 5 -> "stuff's happening!"
        # then save every 5th iter, to balance "stuff's happening" w/ speed
        do_update = i >= 5 and (i < 10 or i % 5 == 0 or (i + 1) == N)
        if not do_update:
            return False, False

        return True, False
