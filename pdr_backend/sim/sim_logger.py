import logging
from datetime import datetime

import numpy as np
from enforce_typing import enforce_types

from pdr_backend.util.strutil import compactSmallNum

logger = logging.getLogger("sim_engine")


@enforce_types
# pylint: disable=too-many-instance-attributes
class SimLogLine:
    def __init__(
        self, 
        ppss, 
        st, 
        test_i, 
        ut, 
        acct_up_profit, 
        acct_down_profit, 
        stake_up=None, 
        stake_down=None, 
        total_stake=None,
        base_stake=None,
        final_stake=None,
        dynamic_stake_multipliers=None,
        current_model_accuracy=None,
        others_stake=None,
        revenue=None,
        others_accuracy=None,
        up_total_stake=None,
        down_total_stake=None,
        num_feeds_participating=None,
        num_5m_feeds=None,
        num_1h_feeds=None,
    ):
        self.st = st

        self.test_n = ppss.sim_ss.test_n
        self.test_i = test_i
        self.ut = ut
        # Convert numpy types to Python floats for type checking
        self.acct_up_profit = float(acct_up_profit)
        self.acct_down_profit = float(acct_down_profit)
        self.stake_up = float(stake_up) if stake_up is not None else None
        self.stake_down = float(stake_down) if stake_down is not None else None
        self.total_stake = float(total_stake) if total_stake is not None else None
        self.base_stake = float(base_stake) if base_stake is not None else None
        self.final_stake = float(final_stake) if final_stake is not None else None
        self.dynamic_stake_multipliers = dynamic_stake_multipliers
        self.current_model_accuracy = float(current_model_accuracy) if current_model_accuracy is not None else None
        self.others_stake = float(others_stake) if others_stake is not None else None
        self.revenue = float(revenue) if revenue is not None else None
        self.others_accuracy = float(others_accuracy) if others_accuracy is not None else None
        self.up_total_stake = float(up_total_stake) if up_total_stake is not None else None
        self.down_total_stake = float(down_total_stake) if down_total_stake is not None else None
        
        # Calculate number of configured feeds
        self.num_feeds = len(ppss.predictoor_ss.predict_train_feedsets)
        # Number of feeds that actually participated in this iteration
        self.num_feeds_participating = num_feeds_participating if num_feeds_participating is not None else self.num_feeds
        # Feed type counts
        self.num_5m_feeds = num_5m_feeds if num_5m_feeds is not None else 0
        self.num_1h_feeds = num_1h_feeds if num_1h_feeds is not None else 0

        # Calculate accuracy from cumulative state
        # CRITICAL: Use EXACT same calculation as sim_engine.py line 503 to ensure consistency
        # The state (st.ytrues and st.probs_up) accumulates predictions across ALL iterations
        # We need to calculate n_correct and n_trials from the FULL accumulated lists
        
        # Get the accumulated lists (these grow with each prediction that has valid ground truth)
        ytrues_list = st.ytrues  # List of actual outcomes (True/False)
        
        # ytrues_hat is a property that computes predictions from probs_up
        # Since it's a property, it will always reflect the current state of probs_up
        ytrues_hat_list = st.ytrues_hat  # List of predictions (True/False), computed from probs_up
        
        # Both lists should always have the same length (appended together in sim_engine.py line 490-491)
        # Use EXACT same calculation as sim_engine.py line 503:
        # n_correct = sum(np.array(st.ytrues) == np.array(st.ytrues_hat))
        if len(ytrues_list) == 0:
            # No predictions made yet (all had constant prices or no valid predictions)
            self.n_trials = 0
            self.n_correct = 0
        else:
            # Convert to numpy arrays and compare - this is the EXACT same logic as sim_engine.py line 503
            ytrues_array = np.array(ytrues_list, dtype=bool)
            ytrues_hat_array = np.array(ytrues_hat_list, dtype=bool)
            
            # Ensure arrays have same length (they should, but defensive check)
            if len(ytrues_array) == len(ytrues_hat_array):
                # Use EXACT same calculation as sim_engine.py line 503:
                # n_correct = sum(np.array(st.ytrues) == np.array(st.ytrues_hat))
                # Note: Using Python's built-in sum() on numpy boolean array (same as sim_engine.py)
                comparison_array = ytrues_array == ytrues_hat_array
                self.n_correct = int(sum(comparison_array))  # Match exact method from sim_engine.py
                self.n_trials = len(ytrues_array)
            else:
                # Edge case: arrays have different lengths (shouldn't happen, but handle it)
                min_len = min(len(ytrues_array), len(ytrues_hat_array))
                if min_len > 0:
                    comparison_array = ytrues_array[:min_len] == ytrues_hat_array[:min_len]
                    self.n_correct = int(sum(comparison_array))  # Match exact method
                    self.n_trials = min_len
                else:
                    self.n_trials = 0
                    self.n_correct = 0

        for key, item in st.recent_metrics(extras=["prob_up"]).items():
            setattr(self, key, item)

        # unused for now, but supports future configuration from ppss
        self.format = "compact"

    def log_line(self):
        # Use ASCII-compatible separator instead of Unicode box-drawing character
        # to avoid encoding errors on Windows (cp1252)
        separator = " | "
        
        # Format timestamp as [HH:MM] (Hour:Minute only)
        dt = self.ut.to_dt()
        hhmm = dt.strftime("%H:%M")
        date_only = dt.strftime("%Y-%m-%d")
        
        # Use st.iter_number instead of test_i+1 to show actual iteration cycle
        # (test_i is the data slice index, which may skip iterations due to training)
        # iter_number tracks the actual prediction/training cycle and is synced across all feeds
        iter_num = getattr(self.st, 'iter_number', self.test_i + 1)
        s = f"Iter #{iter_num}/{self.test_n}"
        # Show number of feeds participating in this iteration with breakdown
        if self.num_feeds > 1 and self.num_feeds_participating is not None:
            if self.num_1h_feeds > 0:
                # Show breakdown: "20 feeds (10 5m + 10 1h)"
                s += f" ({self.num_feeds_participating} feeds ({self.num_5m_feeds} 5m + {self.num_1h_feeds} 1h))"
            else:
                # Only 5m feeds: "10 feeds"
                s += f" ({self.num_feeds_participating} feeds)"
        s += f" ut={self.ut}"
        s += f" dt={date_only} [{hhmm}]"  # Date only, then [HH:MM] format
        s += separator

        # For aggregated logs, prob_up is averaged (or we could show range, but showing average is simpler)
        # Calculate average prob_up from aggregated probs_up if available
        if hasattr(self.st, 'probs_up') and len(self.st.probs_up) > 0:
            # Use the most recent prob_up from aggregated state (which is the average across feeds for this iteration)
            avg_prob_up = self.st.probs_up[-1] if len(self.st.probs_up) > 0 else self.prob_up
        else:
            avg_prob_up = self.prob_up
        s += f" prob_up={avg_prob_up:.3f}"
        
        # Log stake amounts if available
        if self.stake_up is not None and self.stake_down is not None:
            total_stake = self.stake_up + self.stake_down
            # Check if this is aggregated (multiple feeds) or single feed
            if self.num_feeds > 1:
                # Aggregated: Show total stake for all feeds
                s += f" stake={compactSmallNum(total_stake)} OCEAN"
                s += f" (up:{compactSmallNum(self.stake_up)} down:{compactSmallNum(self.stake_down)})"
                s += f" | total_all_feeds={compactSmallNum(total_stake)} OCEAN (processing {self.num_feeds} feeds)"
            else:
                # Single feed: Show per-feed stake
                s += f" stake={compactSmallNum(total_stake)} OCEAN/feed"
                s += f" (up:{compactSmallNum(self.stake_up)} down:{compactSmallNum(self.stake_down)})"
        s += " pdr_profit="
        s += f"{compactSmallNum(self.acct_up_profit)} up"
        s += f" + {compactSmallNum(self.acct_down_profit)} down"
        s += f" = {compactSmallNum(self.pdr_profit_OCEAN)} OCEAN"
        # Cumulative is the sum of all profits from all iterations
        # For aggregated logs, self.st.pdr_profits_OCEAN contains the cumulative total as a single element
        # For single-feed logs, it contains a list of per-iteration profits
        cumul_pdr_profit = sum(self.st.pdr_profits_OCEAN) if self.st.pdr_profits_OCEAN else 0.0
        s += f" (cumul {compactSmallNum(cumul_pdr_profit)} OCEAN)"
        s += separator

        # Handle case where no valid predictions have been made yet (n_trials=0)
        if self.n_trials == 0:
            s += f" Acc=N/A (no valid predictions yet - all had constant prices)"
        else:
            s += f" Acc={self.n_correct:4d}/{self.n_trials:4d} "
            # Handle None values gracefully (can happen when accuracy calculation is skipped)
            if self.acc_est is not None:
                s += f"= {self.acc_est*100:6.2f}% [{self.acc_l*100:5.1f}%, {self.acc_u*100:5.1f}%]"
            else:
                s += f"= N/A (skipped)"
        if self.precision is not None:
            s += f" prcsn={self.precision:.3f} recall={self.recall:.3f}"
            s += f" f1={self.f1:.3f}"
        else:
            s += f" prcsn=N/A recall=N/A f1=N/A"
        if self.loss is not None:
            s += f" loss={self.loss:.3f}"
        else:
            s += f" loss=N/A"
        s += separator

        s += f" tdr_profit=${self.trader_profit_USD:6.2f}"
        # Cumulative trader profit - same logic as pdr_profit
        cumul_trader_profit = sum(self.st.trader_profits_USD) if self.st.trader_profits_USD else 0.0
        s += f" (cumul ${cumul_trader_profit:6.2f})"
        
        # Log dynamic staking multipliers if available
        if self.dynamic_stake_multipliers is not None:
            mults = self.dynamic_stake_multipliers
            s += separator
            s += f" dyn_stake: base={compactSmallNum(self.base_stake)}"
            if self.final_stake is not None:
                s += f" final={compactSmallNum(self.final_stake)}"
            s += f" mults: acc={mults['accuracy_mult']:.3f} vol={mults['volatility_mult']:.3f}"
            s += f" conf={mults['confidence_mult']:.3f} perf={mults['performance_mult']:.3f}"
            s += f" sales={mults['sales_mult']:.3f} total={mults['total_mult']:.3f}"
            if self.current_model_accuracy is not None:
                s += f" model_acc={self.current_model_accuracy*100:.2f}%"
        
        # Log dynamic slot data if available
        if self.others_stake is not None or self.revenue is not None or self.others_accuracy is not None:
            s += separator
            s += " slot_data:"
            if self.others_stake is not None:
                s += f" others_stake={compactSmallNum(self.others_stake)}"
            if self.revenue is not None:
                s += f" revenue={compactSmallNum(self.revenue)}"
            if self.others_accuracy is not None:
                s += f" others_acc={self.others_accuracy*100:.2f}%"
            if self.up_total_stake is not None and self.down_total_stake is not None:
                s += f" market: up={compactSmallNum(self.up_total_stake)} down={compactSmallNum(self.down_total_stake)}"

        logger.info(s)
