import asyncio
import copy
import csv
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional, Union

import numpy as np
import pandas as pd
import polars as pl
from enforce_typing import enforce_types

from pdr_backend.cli.nested_arg_parser import flat_to_nested_args
from pdr_backend.lake.ohlcv_data_factory import OhlcvDataFactory
from pdr_backend.ppss.multisim_ss import MultisimSS
from pdr_backend.ppss.ppss import PPSS
from pdr_backend.sim.sim_engine import SimEngine
from pdr_backend.sim.sim_state import SimState
from pdr_backend.util.dictutil import recursive_update
from pdr_backend.util.point import Point
from pdr_backend.util.time_types import UnixTimeMs

logger = logging.getLogger("multisim_engine")
lock = asyncio.Lock()


class MultisimEngine:
    @enforce_types
    def __init__(self, d: dict):
        """
        @arguments
          d -- created via PPSS.constructor_dict()
        """
        self.d: dict = d
        self.network = "development"

        base_ppss = self.ppss
        log_dir = base_ppss.sim_ss.log_dir  # type: ignore[attr-defined]
        self.base_sim_test_n = base_ppss.sim_ss.test_n  # type: ignore[attr-defined]
        self.test_n_override: Optional[int] = base_ppss.multisim_ss.test_n_override  # type: ignore[attr-defined]
        
        # Ensure log_dir exists
        if not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
            logger.info("Created log directory: %s", log_dir)
        
        # Try to find existing CSV file to resume from
        self.csv_file = self._find_existing_csv(log_dir)
        if self.csv_file is None:
            # Create new CSV file
            filebase = f"multisim_metrics_{UnixTimeMs.now()}.csv"
            self.csv_file = os.path.join(log_dir, filebase)
            self.start_run = 0
            logger.info("Will create new multisim CSV file: %s", self.csv_file)
        else:
            # Resume from existing CSV
            self.start_run = self._get_last_run_number() + 1
            logger.info("Resuming multisim from existing CSV: %s", self.csv_file)
            logger.info(
                "Last completed run: %s, starting from run: %s",
                self.start_run - 1,
                self.start_run,
            )

        self.ohlcv_dfs: List[pl.DataFrame] = []

    @property
    def ppss(self) -> PPSS:
        return PPSS(d=self.d, network=self.network)

    @property
    def ss(self) -> MultisimSS:
        return self.ppss.multisim_ss  # type: ignore

    @enforce_types
    def run(self):
        ss = self.ss
        logger.info("Multisim engine: start. # runs = %s", ss.n_runs)
        if self.test_n_override is not None:
            logger.info(
                "Multisim override: sim_ss.test_n=%s → %s",
                self.base_sim_test_n,
                self.test_n_override,
            )
        if self.start_run == 0:
            self.initialize_csv_with_header()
        else:
            logger.info(
                "Resuming from run %s (skipping runs 0-%s)",
                self.start_run,
                self.start_run - 1,
            )
        
        logger.info("=" * 80)
        logger.info("Multisim CSV tracking file: %s", os.path.abspath(self.csv_file))
        logger.info("=" * 80)

        # Optimize: Check if all runs use the same lake_ss configuration
        # If yes, load data once and reuse for all runs
        # If no, load separately for each run
        base_ppss = self.ppss
        base_lake_ss_key = self._get_lake_ss_key(base_ppss.lake_ss)
        
        # Check if any sweep parameter affects lake_ss
        affects_lake_ss = any(
            key.startswith("lake_ss.") for key in ss.point_meta.keys()
        )
        
        if affects_lake_ss:
            # Different data needed for different runs - load separately
            logger.info("Different lake_ss configs detected - loading data for each run")
            logger.info("Data loading: Starting pre-load for %s runs (different data per run)", ss.n_runs)
            for run_i in range(ss.n_runs):
                if run_i % 100 == 0 or run_i == ss.n_runs - 1:
                    logger.info("Data loading: Progress %s/%s (%.1f%%)", run_i + 1, ss.n_runs, (run_i + 1) / ss.n_runs * 100)
                point_i = self.ss.point_i(run_i)
                point_i_ppss = self.ppss_from_point(point_i)
                # MULTISIM OPTIMIZATION: Filter to only 5m feeds for speed
                filtered_lake_ss = self._filter_lake_ss_to_5m_only(point_i_ppss.lake_ss)
                f = OhlcvDataFactory(filtered_lake_ss)
                mergedohlcv_df = f.get_mergedohlcv_df()
                self.ohlcv_dfs.append(mergedohlcv_df)
            logger.info("Data loading: Completed - loaded %s datasets", ss.n_runs)
        else:
            # All runs use same data - load once and reuse
            logger.info("=" * 60)
            logger.info("DATA LOADING: All runs use same lake_ss config")
            logger.info("  Strategy: Load data ONCE and reuse for all %s runs", ss.n_runs)
            logger.info("  Note: max_n_train values will slice from this same dataset")
            logger.info("  Data time range: %s to %s", 
                       base_ppss.lake_ss.st_timestr, 
                       base_ppss.lake_ss.fin_timestr)
            logger.info("=" * 60)
            # MULTISIM OPTIMIZATION: Filter lake_ss to only load 5m feeds (exclude 1h feeds)
            # This speeds up data loading significantly
            filtered_lake_ss = self._filter_lake_ss_to_5m_only(base_ppss.lake_ss)
            
            logger.info("Data loading: Starting single data load (5m feeds only for speed)...")
            import time
            load_start_time = time.time()
            f = OhlcvDataFactory(filtered_lake_ss)
            mergedohlcv_df = f.get_mergedohlcv_df()
            load_duration = time.time() - load_start_time
            logger.info("Data loading: Completed in %.2f seconds", load_duration)
            logger.info("Data loading: Loaded %s rows (candles) - 5m feeds only", len(mergedohlcv_df))
            logger.info("Data loading: Reusing this dataset for all %s runs", ss.n_runs)
            # Reuse same dataframe for all runs
            for run_i in range(ss.n_runs):
                self.ohlcv_dfs.append(mergedohlcv_df)
            logger.info("Data loading: All %s runs now have data reference", ss.n_runs)

        asyncio.run(self.run_async(ss.n_runs))
    
    @enforce_types
    def _find_existing_csv(self, log_dir: str) -> Union[str, None]:
        """Find the most recent multisim CSV file to resume from."""
        if not os.path.exists(log_dir):
            return None
        
        # Find all multisim CSV files
        csv_files = [f for f in os.listdir(log_dir) if f.startswith("multisim_metrics_") and f.endswith(".csv")]
        if not csv_files:
            return None
        
        # Sort by modification time (most recent first)
        csv_files.sort(key=lambda f: os.path.getmtime(os.path.join(log_dir, f)), reverse=True)
        most_recent = os.path.join(log_dir, csv_files[0])
        
        # Check if file is valid and has data
        try:
            df = pd.read_csv(most_recent)
            if len(df) > 0:
                return most_recent
        except Exception:
            pass
        
        return None
    
    @enforce_types
    def _get_last_run_number(self) -> int:
        """Get the last completed run number from CSV file."""
        try:
            df = pd.read_csv(self.csv_file)
            df.rename(columns=lambda x: x.strip(), inplace=True)
            if len(df) == 0:
                return -1
            last_run = int(df.iloc[-1]["run_number"])
            return last_run
        except Exception as e:
            logger.warning("Could not read last run number from CSV: %s", e)
            return -1
    
    @enforce_types
    def _filter_lake_ss_to_5m_only(self, lake_ss):
        """
        Filter lake_ss to only include 5m feeds (exclude 1h feeds) for faster multisim.
        Creates a new LakeSS with only 5m feeds.
        """
        from pdr_backend.ppss.lake_ss import LakeSS
        
        # Filter feeds to only include 5m feeds
        # feeds_strs is a property that returns list of feed strings
        filtered_feeds = []
        for feed_str in lake_ss.feeds_strs:
            # Feed strings are like: "binance BTC/USDT ETH/USDT ... 5m" or "... 1h"
            if feed_str.endswith(" 5m"):
                filtered_feeds.append(feed_str)
            # Skip 1h feeds
        
        if len(filtered_feeds) == 0:
            logger.warning("No 5m feeds found after filtering, using original lake_ss")
            return lake_ss
        
        # Create new LakeSS with only 5m feeds
        # LakeSS constructor takes a dict with "feeds" key (not "feeds_strs")
        filtered_lake_ss_dict = {
            "lake_dir": lake_ss.lake_dir,
            "feeds": filtered_feeds,  # List of feed strings
            "st_timestr": lake_ss.st_timestr,
            "fin_timestr": lake_ss.fin_timestr,
            "export_db_data_to_parquet_files": lake_ss.export_db_data_to_parquet_files,
            "seconds_between_parquet_exports": lake_ss.seconds_between_parquet_exports,
            "number_of_files_after_which_re_export_db": lake_ss.number_of_files_after_which_re_export_db,
            "api": lake_ss.api,
        }
        
        logger.info("Multisim: Filtered lake_ss from %d feeds to %d 5m feeds (excluded 1h feeds for speed)", 
                   len(lake_ss.feeds_strs), len(filtered_feeds))
        
        return LakeSS(filtered_lake_ss_dict)
    
    @enforce_types
    def _get_lake_ss_key(self, lake_ss) -> tuple:
        """
        Create a unique key for lake_ss configuration.
        Used to determine if two runs need the same data.
        """
        return (
            lake_ss.lake_dir,
            lake_ss.st_timestr,
            lake_ss.fin_timestr,
            tuple(str(feed) for feed in lake_ss.feeds),
            lake_ss.api,
        )

    @enforce_types
    async def run_async(self, n_runs):
        tasks = []

        for run_i in range(self.start_run, n_runs):
            tasks.append(self.run_one(run_i))

        if tasks:
            await asyncio.gather(*tasks)
        else:
            logger.info("All runs already completed (runs 0-%s)", n_runs - 1)

    @enforce_types
    async def run_one(self, run_i: int):
        point_i = self.ss.point_i(run_i)
        logger.info("Multisim run_i=%s: start. Vals=%s", run_i, point_i)
        ppss = self.ppss_from_point(point_i)
        if self.test_n_override is not None:
            ppss.sim_ss.set_test_n(self.test_n_override)
        logger.info(
            "Multisim run_i=%s: test_n=%s tradetype=%s",
            run_i,
            ppss.sim_ss.test_n,
            ppss.sim_ss.tradetype,
        )
        # BEST APPROACH: Test ALL 5m feeds to find hyperparameters that work well across all feeds
        # Filter to only include 5m timeframe feeds, exclude 1h feeds
        all_feedsets = ppss.predictoor_ss.predict_train_feedsets
        feedsets_5m = [fs for fs in all_feedsets if fs.predict.timeframe.m == 5]  # 5m = 5 minutes
        
        if len(feedsets_5m) == 0:
            logger.warning("No 5m feeds found, falling back to first feedset")
            feedsets_to_test = [all_feedsets[0]]
        else:
            # Test ALL 5m feedsets (typically 10 feeds)
            feedsets_to_test = feedsets_5m
            logger.info("Multisim run_i=%s: Testing ALL %d 5m feeds (filtered from %d total feedsets)", 
                       run_i, len(feedsets_to_test), len(all_feedsets))
        
        # PARALLEL PROCESSING: Test all feeds in parallel for faster execution
        # Determine optimal number of parallel workers based on GPU VRAM
        # RTX 3090 (24GB): Can handle 3-4 feeds simultaneously
        # RTX 4090 (24GB): Can handle 3-4 feeds simultaneously
        # Lower-end GPUs: Use 1-2 workers
        # Can be configured via environment variable MULTISIM_PARALLEL_WORKERS
        max_parallel_workers = int(os.getenv("MULTISIM_PARALLEL_WORKERS", "3"))
        total_feeds = len(feedsets_to_test)
        
        logger.info("=" * 80)
        logger.info("PARALLEL FEED TESTING: Testing %d feeds with %d parallel workers", 
                   total_feeds, max_parallel_workers)
        logger.info("Expected time: ~%.1f minutes (vs %.1f minutes sequential)", 
                   (total_feeds + max_parallel_workers - 1) / max_parallel_workers * 19, total_feeds * 19)
        logger.info("=" * 80)
        
        # Aggregate metrics across all feeds
        all_acc_ests = []
        all_acc_ls = []
        all_acc_us = []
        all_f1s = []
        all_precisions = []
        all_recalls = []
        all_losses = []
        all_yerrs = []
        total_pdr_profit_OCEAN = 0.0
        total_trader_profit_USD = 0.0
        
        def test_feed_wrapper(args):
            """Wrapper function for parallel feed testing with error handling"""
            feedset, feed_idx, run_i_local, ppss_local, ohlcv_df, total_feeds_local = args
            feed_name = f"{feedset.predict.exchange} {feedset.predict.pair} {feedset.predict.timeframe}"
            try:
                logger.info("[PARALLEL] Multisim run_i=%s: Starting feed %d/%d: %s", 
                           run_i_local, feed_idx + 1, total_feeds, feed_name)
                
                # CRITICAL: Clone DataFrame for thread safety (Polars DataFrames are not thread-safe)
                # Cloning is cheap (uses Arc internally, just increments reference count)
                ohlcv_df_clone = ohlcv_df.clone()
                
                multi_id = str(uuid.uuid4())
                sim_engine = SimEngine(ppss_local, feedset, multi_id)
                sim_engine.disable_realtime_state()
                sim_engine.run(ohlcv_df_clone)

                st = sim_engine.st
                recent_metrics = st.recent_metrics()

                # Collect metrics from this feed
                feed_metrics = {
                    "feed_name": feed_name,
                    "feed_idx": feed_idx,
                    "acc_est": recent_metrics["acc_est"],
                    "acc_l": recent_metrics["acc_l"],
                    "acc_u": recent_metrics["acc_u"],
                    "f1": np.mean(st.aim.f1s) if len(st.aim.f1s) > 0 else 0.0,
                    "precision": np.mean(st.aim.precisions[1:]) if len(st.aim.precisions) > 1 else 0.0,
                    "recall": np.mean(st.aim.recalls[1:]) if len(st.aim.recalls) > 1 else 0.0,
                    "loss": np.mean(st.aim.losses[1:]) if len(st.aim.losses) > 1 else 0.0,
                    "yerr": np.mean(st.aim.yerrs[1:]) if len(st.aim.yerrs) > 1 else 0.0,
                    "pdr_profit_OCEAN": np.sum(st.pdr_profits_OCEAN),
                    "trader_profit_USD": np.sum(st.trader_profits_USD),
                }
                
                logger.info("[PARALLEL] Multisim run_i=%s: ✓ Completed feed %d/%d (%s) - acc=%.2f%%, profit=%.2f OCEAN", 
                           run_i_local, feed_idx + 1, total_feeds_local, feed_name,
                           feed_metrics["acc_est"] * 100 if feed_metrics["acc_est"] is not None else 0.0,
                           feed_metrics["pdr_profit_OCEAN"])
                
                return feed_metrics, None
            except Exception as e:
                logger.error(f"[PARALLEL] ✗ Error testing feed {feedset}: {e}", exc_info=True)
                return None, e
        
        # Test feeds in parallel using ThreadPoolExecutor
        completed_count = 0
        failed_count = 0
        import time
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=max_parallel_workers) as executor:
            # Submit all feed testing tasks with required arguments
            future_to_feed = {
                executor.submit(test_feed_wrapper, (feedset, idx, run_i, ppss, self.ohlcv_dfs[run_i], total_feeds)): (feedset, idx)
                for idx, feedset in enumerate(feedsets_to_test)
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_feed):
                try:
                    feed_metrics, error = future.result()
                    if feed_metrics is not None and error is None:
                        # Aggregate metrics from this feed
                        if feed_metrics["acc_est"] is not None:
                            all_acc_ests.append(feed_metrics["acc_est"])
                        if feed_metrics["acc_l"] is not None:
                            all_acc_ls.append(feed_metrics["acc_l"])
                        if feed_metrics["acc_u"] is not None:
                            all_acc_us.append(feed_metrics["acc_u"])
                        
                        all_f1s.append(feed_metrics["f1"])
                        all_precisions.append(feed_metrics["precision"])
                        all_recalls.append(feed_metrics["recall"])
                        all_losses.append(feed_metrics["loss"])
                        all_yerrs.append(feed_metrics["yerr"])
                        
                        total_pdr_profit_OCEAN += feed_metrics["pdr_profit_OCEAN"]
                        total_trader_profit_USD += feed_metrics["trader_profit_USD"]
                        
                        completed_count += 1
                    else:
                        failed_count += 1
                except Exception as e:
                    logger.error(f"[PARALLEL] Unexpected error in parallel feed testing: {e}", exc_info=True)
                    failed_count += 1
        
        elapsed_time = time.time() - start_time
        logger.info("=" * 80)
        logger.info("PARALLEL FEED TESTING COMPLETED: %d feeds completed, %d failed, took %.1f minutes (%.1f seconds)",
                   completed_count, failed_count, elapsed_time / 60, elapsed_time)
        logger.info("=" * 80)

        # Calculate aggregated metrics (average across all feeds)
        # Handle None values by converting to 0.0 for CSV compatibility
        aggregated_metrics = {
            "acc_est": float(np.mean(all_acc_ests)) if all_acc_ests else 0.0,
            "acc_l": float(np.mean(all_acc_ls)) if all_acc_ls else 0.0,
            "acc_u": float(np.mean(all_acc_us)) if all_acc_us else 0.0,
            "f1": float(np.mean(all_f1s)) if all_f1s else 0.0,
            "precision": float(np.mean(all_precisions)) if all_precisions else 0.0,
            "recall": float(np.mean(all_recalls)) if all_recalls else 0.0,
            "loss": float(np.mean(all_losses)) if all_losses else 0.0,
            "yerr": float(np.mean(all_yerrs)) if all_yerrs else 0.0,
            "pdr_profit_OCEAN": float(total_pdr_profit_OCEAN),
            "trader_profit_USD": float(total_trader_profit_USD),
        }
        
        logger.info("Multisim run_i=%s: Aggregated metrics across %d feeds - avg_acc=%.2f%%, total_profit=%.2f OCEAN", 
                   run_i, len(feedsets_to_test),
                   aggregated_metrics["acc_est"] * 100,
                   aggregated_metrics["pdr_profit_OCEAN"])
        
        run_metrics_list = list(aggregated_metrics.values())
        
        # Add timestamp when this run completed
        import time
        timestamp_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        
        async with lock:
            self.update_csv(run_i, run_metrics_list, point_i, timestamp_str)
            logger.info("Multisim run_i=%s: done (tested %d feeds)", run_i, len(feedsets_to_test))

        logger.info("Multisim engine: done. Output file: %s", self.csv_file)

    def ppss_from_point(self, point_i: Point) -> PPSS:
        """
        @description
          Compute PPSS for sim_engine run #i

        @arguments
          point_i -- value of each sweep param
        """
        nested_args = flat_to_nested_args(point_i)
        d = copy.deepcopy(self.d)
        recursive_update(d, nested_args)
        ppss = PPSS(d=d, network=self.network)
        return ppss

    @enforce_types
    def csv_header(self) -> List[str]:
        # put metrics first, because point_meta names/values can be superlong
        header = []
        header += ["run_number"]
        header += ["timestamp"]  # Add timestamp column
        header += SimState.recent_metrics_names()
        header += list(self.ss.point_meta.keys())
        return header

    @enforce_types
    def spaces(self) -> List[int]:
        buf = 3
        spaces = []
        spaces += [len("run_number") + buf]
        spaces += [len("timestamp") + buf]  # Add space for timestamp column
        spaces += [max(len(name), 6) + buf for name in SimState.recent_metrics_names()]

        for var, cand_vals in self.ss.point_meta.items():
            var_len = len(var)
            max_val_len = max(len(str(cand_val)) for cand_val in cand_vals)
            space = max(var_len, max_val_len) + buf
            spaces.append(space)

        return spaces

    @enforce_types
    def initialize_csv_with_header(self):
        if os.path.exists(self.csv_file):
            logger.warning("CSV file already exists: %s. Will append to it.", self.csv_file)
            return
        
        # Ensure directory exists
        csv_dir = os.path.dirname(self.csv_file)
        if csv_dir and not os.path.exists(csv_dir):
            os.makedirs(csv_dir, exist_ok=True)
            logger.info("Created directory for CSV file: %s", csv_dir)
        
        try:
            spaces = self.spaces()
            with open(self.csv_file, "w") as f:
                writer = csv.writer(f)
                row = self.csv_header()
                writer.writerow([name.rjust(space) for name, space in zip(row, spaces)])
            logger.info("Multisim CSV file created: %s", self.csv_file)
            logger.info("CSV file absolute path: %s", os.path.abspath(self.csv_file))
            # Verify file was created
            if os.path.exists(self.csv_file):
                file_size = os.path.getsize(self.csv_file)
                logger.info("CSV file exists, size: %d bytes", file_size)
            else:
                logger.error("CSV file was not created at: %s", self.csv_file)
        except Exception as e:
            logger.error("Failed to create CSV file %s: %s", self.csv_file, e, exc_info=True)
            raise

    @enforce_types
    def update_csv(
        self,
        run_i: int,
        run_metrics: List[Union[int, float]],
        point_i: Point,
        timestamp_str: Optional[str] = None,
    ):
        """
        @description
          Update csv with metrics from a given sim run

        @arguments
          run_i - it's run #i
          run_metrics -- output of SimState.recent_metrics() for run #i
          point_i -- value of each sweep param, for run #i
        """
        if not os.path.exists(self.csv_file):
            logger.error("CSV file does not exist: %s. Cannot update.", self.csv_file)
            raise FileNotFoundError(f"CSV file not found: {self.csv_file}")
        
        spaces = self.spaces()

        def _val2str(val):
            if isinstance(val, (float, int)):
                return f"{val:.4f}"
            return str(val)

        try:
            with open(self.csv_file, "a") as f:
                writer = csv.writer(f)
                # Add timestamp after run_number
                if timestamp_str is None:
                    import time
                    timestamp_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
                row = [str(run_i)] + [timestamp_str] + run_metrics + list(point_i.values())
                assert len(row) == len(self.csv_header()), f"Row length {len(row)} != header length {len(self.csv_header())}"
                writer.writerow(
                    [_val2str(val).rjust(space) for val, space in zip(row, spaces)]
                )
                f.flush()  # Ensure data is written to disk immediately
                os.fsync(f.fileno())  # Force write to disk
            logger.debug("Updated CSV file with run %d data", run_i)
        except Exception as e:
            logger.error("Failed to update CSV file %s for run %d: %s", self.csv_file, run_i, e, exc_info=True)
            raise

    @enforce_types
    def load_csv(self) -> pd.DataFrame:
        """Load csv as a pandas Dataframe."""
        df = pd.read_csv(self.csv_file)
        df.rename(columns=lambda x: x.strip(), inplace=True)  # strip whitespace
        return df
