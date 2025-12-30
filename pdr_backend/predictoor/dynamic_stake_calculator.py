"""
Dynamic Stake Calculator for Ocean Protocol Predictoor Bot

Implements multi-factor dynamic staking that adjusts base stake based on:
- Model accuracy
- Market volatility
- Prediction confidence
- Recent performance momentum
- Data Farming rewards availability
"""
import logging
from typing import Dict, List, Optional, Tuple
import numpy as np
from enforce_typing import enforce_types

from pdr_backend.util.currency_types import Eth

logger = logging.getLogger("dynamic_stake_calculator")


@enforce_types
class DynamicStakeCalculator:
    """
    Calculates dynamic stake amounts based on multiple factors.
    """
    
    def __init__(self, config: Dict):
        """
        @arguments
          config -- Dictionary with dynamic staking configuration
        """
        self.config = config
        self.performance_history: List[bool] = []  # Track recent prediction results
        self.accuracy_history: List[float] = []  # Track accuracy over time
        
    def calculate_dynamic_stake(
        self,
        base_stake: Eth,
        model_accuracy: Optional[float] = None,
        prob_up: Optional[float] = None,
        prob_down: Optional[float] = None,
        up_total_stake: Optional[float] = None,
        down_total_stake: Optional[float] = None,
        ohlcv_data: Optional[np.ndarray] = None,
        available_balance: Optional[Eth] = None,
    ) -> Eth:
        """
        Calculate dynamic stake amount based on multiple factors.
        
        @arguments
          base_stake -- Base stake amount from config
          model_accuracy -- Current model accuracy (0.0-1.0)
          prob_up -- Model's probability of up prediction (0.0-1.0)
          prob_down -- Model's probability of down prediction (0.0-1.0)
          up_total_stake -- Total OCEAN staked on up by others
          down_total_stake -- Total OCEAN staked on down by others
          ohlcv_data -- OHLCV data for volatility calculation (optional)
          available_balance -- Available wallet balance (optional)
        
        @return
          dynamic_stake -- Calculated stake amount in Eth
        """
        # Get multipliers
        accuracy_mult = self.get_accuracy_multiplier(model_accuracy)
        volatility_mult = self.get_volatility_factor(ohlcv_data)
        confidence_mult = self.get_confidence_factor(
            prob_up, prob_down, up_total_stake, down_total_stake
        )
        performance_mult = self.get_performance_factor()
        sales_mult = self.get_sales_influence()
        
        # Calculate dynamic stake
        dynamic_stake_amt = (
            base_stake.amt_eth
            * accuracy_mult
            * volatility_mult
            * confidence_mult
            * performance_mult
            * sales_mult
        )
        
        # Apply safety bounds
        max_multiplier = self.config.get("max_stake_multiplier", 3.0)
        min_multiplier = self.config.get("min_stake_multiplier", 0.1)
        risk_tolerance = self.config.get("risk_tolerance", 0.02)
        
        max_stake = base_stake.amt_eth * max_multiplier
        min_stake = base_stake.amt_eth * min_multiplier
        
        # Wallet limit
        if available_balance is not None:
            wallet_limit = available_balance.amt_eth * risk_tolerance
            max_stake = min(max_stake, wallet_limit)
        
        final_stake_amt = max(min_stake, min(dynamic_stake_amt, max_stake))
        
        # Convert to Python float (in case it's numpy.float32/float64)
        final_stake_amt = float(final_stake_amt)
        
        # Log decision factors at debug level (main iteration log will show these at INFO level)
        total_mult = accuracy_mult * volatility_mult * confidence_mult * performance_mult * sales_mult
        logger.debug(
            f"Dynamic stake: base={base_stake.amt_eth:.2f} OCEAN, "
            f"multipliers: acc={accuracy_mult:.3f} vol={volatility_mult:.3f} conf={confidence_mult:.3f} "
            f"perf={performance_mult:.3f} sales={sales_mult:.3f}, "
            f"total_mult={total_mult:.3f}, final={final_stake_amt:.2f} OCEAN"
        )
        
        return Eth(final_stake_amt)
    
    def get_accuracy_multiplier(self, accuracy: Optional[float]) -> float:
        """
        Calculate accuracy-based multiplier.
        
        @arguments
          accuracy -- Model accuracy (0.0-1.0), None if unknown
        
        @return
          multiplier -- Accuracy multiplier (typically 0.1-2.0)
        """
        if accuracy is None:
            return 1.0  # Neutral if unknown
        
        thresholds = self.config.get("accuracy_thresholds", {})
        minimum = thresholds.get("minimum", 0.48)
        target = thresholds.get("target", 0.55)
        excellent = thresholds.get("excellent", 0.65)
        
        if accuracy > excellent:
            # Excellent accuracy: scale up aggressively
            return 1.0 + ((accuracy - 0.50) * 4.0)
        elif accuracy > target:
            # Good accuracy: moderate increase
            return 1.0 + ((accuracy - 0.50) * 3.0)
        elif accuracy > 0.52:
            # Above breakeven: slight increase
            return 1.0 + ((accuracy - 0.50) * 2.0)
        elif accuracy >= 0.50:
            # Breakeven: neutral
            return 1.0
        elif accuracy >= minimum:
            # Below breakeven but above minimum: reduce
            return max(0.5, accuracy * 2.0)
        else:
            # Very poor accuracy: minimal stake
            return 0.1
    
    def get_volatility_factor(self, ohlcv_data: Optional[np.ndarray]) -> float:
        """
        Calculate volatility-based adjustment factor.
        
        @arguments
          ohlcv_data -- OHLCV data array (optional)
        
        @return
          multiplier -- Volatility factor (typically 0.3-1.2)
        """
        if ohlcv_data is None or len(ohlcv_data) < 20:
            return 1.0  # Neutral if no data
        
        try:
            # Calculate simple volatility from returns
            if ohlcv_data.ndim == 2 and ohlcv_data.shape[1] >= 4:
                # Assume columns are: open, high, low, close
                closes = ohlcv_data[:, 3] if ohlcv_data.shape[1] >= 4 else ohlcv_data[:, 0]
            else:
                closes = ohlcv_data.flatten()
            
            # Calculate returns
            returns = np.diff(closes) / closes[:-1]
            vol_score = np.std(returns[-200:]) if len(returns) >= 200 else np.std(returns)
            
            # Normalize volatility score (0-1 range, where 0.5 is neutral)
            # Typical crypto volatility: 0.01-0.05 daily returns std
            # Convert to Python float to avoid numpy type issues
            vol_normalized = float(min(vol_score * 20, 1.0))  # Scale to 0-1
            
        except Exception as e:
            logger.warning(f"Error calculating volatility: {e}, using neutral factor")
            return 1.0
        
        thresholds = self.config.get("volatility_thresholds", {})
        low_threshold = thresholds.get("low", 0.3)
        high_threshold = thresholds.get("high", 0.7)
        extreme_threshold = thresholds.get("extreme", 0.9)
        
        if vol_normalized < low_threshold:
            return 1.2  # Low volatility - increase stake
        elif vol_normalized < high_threshold:
            return 1.0  # Normal volatility
        elif vol_normalized < extreme_threshold:
            return 0.7  # High volatility - reduce stake
        else:
            return 0.3  # Extreme volatility - minimal stake
    
    def get_confidence_factor(
        self,
        prob_up: Optional[float],
        prob_down: Optional[float],
        up_total_stake: Optional[float],
        down_total_stake: Optional[float],
    ) -> float:
        """
        Calculate confidence-based multiplier from model prediction and market sentiment.
        
        @arguments
          prob_up -- Model's probability of up (0.0-1.0)
          prob_down -- Model's probability of down (0.0-1.0)
          up_total_stake -- Total OCEAN staked on up by others
          down_total_stake -- Total OCEAN staked on down by others
        
        @return
          multiplier -- Confidence factor (typically 0.5-1.5)
        """
        if prob_up is None:
            return 1.0  # Neutral if unknown
        
        # Model confidence: distance from neutral (0.5)
        model_confidence = abs(max(prob_up, prob_down) - 0.5) * 2.0
        
        # Market sentiment analysis
        contrarian_bonus = 1.0
        if up_total_stake is not None and down_total_stake is not None:
            total_market_stake = up_total_stake + down_total_stake
            if total_market_stake > 0:
                market_skew = abs(up_total_stake - down_total_stake) / total_market_stake
                
                # Counter-trend opportunity (when model disagrees with crowd)
                if (prob_up > 0.6 and down_total_stake > up_total_stake * 1.5) or \
                   (prob_down > 0.6 and up_total_stake > down_total_stake * 1.5):
                    contrarian_bonus = 1.3
            else:
                market_skew = 0.0
        else:
            market_skew = 0.0
        
        # Confidence factor (0.5 to 1.5 range)
        confidence = 0.5 + (model_confidence * 0.4) + (market_skew * 0.3) * contrarian_bonus
        return min(confidence, 1.5)
    
    def get_performance_factor(self) -> float:
        """
        Calculate performance momentum factor based on recent prediction history.
        
        @return
          multiplier -- Performance factor (typically 0.5-1.8)
        """
        momentum_window = self.config.get("momentum_window", 20)
        
        if len(self.performance_history) < 10:
            return 1.0  # Not enough history
        
        # Calculate rolling accuracy
        recent_predictions = self.performance_history[-momentum_window:]
        accuracy_10 = sum(recent_predictions[-10:]) / min(10, len(recent_predictions))
        accuracy_all = sum(recent_predictions) / len(recent_predictions)
        
        # Performance momentum
        if accuracy_10 > 0.65 and accuracy_all > 0.60:
            return 1.8  # Hot streak
        elif accuracy_10 > 0.55 and accuracy_all > 0.52:
            return 1.3  # Consistent good performance
        elif accuracy_10 < 0.45 or accuracy_all < 0.48:
            return 0.5  # Poor recent performance
        else:
            return 1.0  # Neutral/mixed performance
    
    def get_sales_influence(self) -> float:
        """
        Calculate Data Farming rewards influence factor.
        
        @return
          multiplier -- Sales factor (typically 0.7-1.2)
        """
        # Current DF parameters (as of November 2025)
        weekly_df_ocean = 3750  # OCEAN per week from DF
        total_feeds = 20  # Available feeds
        epochs_per_week = 2016  # 5-min epochs in a week
        
        # DF reward per epoch per feed
        df_reward_per_epoch = weekly_df_ocean / (total_feeds * epochs_per_week)
        
        # Sales influence factor
        if df_reward_per_epoch > 0.1:
            return 1.2  # Good reward epoch
        elif df_reward_per_epoch > 0.05:
            return 1.0  # Average rewards
        else:
            return 0.7  # Low rewards - reduce risk
    
    def update_performance(self, was_correct: bool):
        """
        Update performance history with a new prediction result.
        
        @arguments
          was_correct -- True if prediction was correct, False otherwise
        """
        self.performance_history.append(was_correct)
        momentum_window = self.config.get("momentum_window", 20)
        
        # Keep only recent history
        if len(self.performance_history) > momentum_window * 2:
            self.performance_history = self.performance_history[-momentum_window * 2:]
    
    def get_current_accuracy(self) -> Optional[float]:
        """
        Get current accuracy from performance history.
        
        @return
          accuracy -- Current accuracy (0.0-1.0) or None if no history
        """
        if len(self.performance_history) == 0:
            return None
        return sum(self.performance_history) / len(self.performance_history)

