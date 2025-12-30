"""
Dynamic slot data loader for simulation.

Loads others_stake, revenue, and others_accuracy from lake_data
instead of using static config values.
"""
import logging
from typing import Dict, Optional, Tuple

import duckdb
import polars as pl
from enforce_typing import enforce_types

from pdr_backend.util.time_types import UnixTimeS

logger = logging.getLogger("dynamic_slot_data")


@enforce_types
class DynamicSlotDataLoader:
    """
    Loads dynamic slot data (others_stake, revenue, others_accuracy) from lake_data.
    
    Falls back to static config values if data is not available.
    """
    
    def __init__(self, lake_dir: str, use_dynamic: bool = True):
        """
        @arguments
          lake_dir -- Path to lake_data directory
          use_dynamic -- If False, always return None (use static config)
        """
        self.lake_dir = lake_dir
        self.use_dynamic = use_dynamic
        self._trueval_cache: Optional[pl.DataFrame] = None
        self._payout_cache: Optional[pl.DataFrame] = None
        self._cache_loaded = False
        
    def _load_cache(self):
        """Load trueval and payout data from DuckDB into memory cache."""
        if self._cache_loaded or not self.use_dynamic:
            return
            
        try:
            # Connect to DuckDB
            db_path = f"{self.lake_dir}/duckdb.db"
            conn = duckdb.connect(db_path, read_only=True)
            
            # Load truevals (contains revenue, roundSumStakes, roundSumStakesUp)
            try:
                trueval_query = """
                    SELECT 
                        token,
                        slot,
                        revenue,
                        roundSumStakes,
                        roundSumStakesUp,
                        truevalue
                    FROM pdr_truevals
                    WHERE revenue IS NOT NULL 
                      AND roundSumStakes IS NOT NULL
                    ORDER BY slot
                """
                self._trueval_cache = conn.execute(trueval_query).pl()
                logger.debug(f"Loaded {len(self._trueval_cache)} trueval records")
            except Exception as e:
                logger.warning(f"Could not load truevals: {e}")
                self._trueval_cache = pl.DataFrame()
            
            # Load payouts to calculate others_accuracy
            try:
                payout_query = """
                    SELECT 
                        token,
                        slot,
                        predvalue,
                        truevalue,
                        payout
                    FROM pdr_payouts
                    WHERE payout IS NOT NULL
                    ORDER BY slot
                """
                self._payout_cache = conn.execute(payout_query).pl()
                logger.debug(f"Loaded {len(self._payout_cache)} payout records")
            except Exception as e:
                logger.warning(f"Could not load payouts: {e}")
                self._payout_cache = pl.DataFrame()
            
            conn.close()
            self._cache_loaded = True
            
        except Exception as e:
            logger.warning(f"Could not load dynamic slot data: {e}. Using static config.")
            self._trueval_cache = pl.DataFrame()
            self._payout_cache = pl.DataFrame()
            self._cache_loaded = True
    
    @enforce_types
    def get_others_stake(
        self, 
        feed_str: str, 
        slot_ts: UnixTimeS,
        fallback_value: float
    ) -> float:
        """
        Get others_stake for a specific feed and slot.
        
        @arguments
          feed_str -- Feed string like "binance TRX/USDT c 5m"
          slot_ts -- Slot timestamp (epoch)
          fallback_value -- Value to return if data not found
        
        @return
          others_stake in OCEAN
        """
        if not self.use_dynamic:
            return fallback_value
            
        self._load_cache()
        
        if self._trueval_cache is None or len(self._trueval_cache) == 0:
            return fallback_value
        
        # Extract token from feed string (e.g., "TRX/USDT" from "binance TRX/USDT c 5m")
        token = self._extract_token(feed_str)
        if not token:
            return fallback_value
        
        # Find matching slot
        try:
            filtered = self._trueval_cache.filter(
                (pl.col("token") == token) & 
                (pl.col("slot") == int(slot_ts))
            )
            
            if len(filtered) > 0:
                roundSumStakes = filtered["roundSumStakes"][0]
                if roundSumStakes is not None and roundSumStakes > 0:
                    # Data is already in OCEAN (Float64), not wei
                    return float(roundSumStakes)
        except Exception as e:
            logger.debug(f"Error getting others_stake for {feed_str} at {slot_ts}: {e}")
        
        return fallback_value
    
    @enforce_types
    def get_revenue(
        self,
        feed_str: str,
        slot_ts: UnixTimeS,
        fallback_value: float
    ) -> float:
        """
        Get revenue for a specific feed and slot.
        
        @arguments
          feed_str -- Feed string like "binance TRX/USDT c 5m"
          slot_ts -- Slot timestamp (epoch)
          fallback_value -- Value to return if data not found
        
        @return
          revenue in OCEAN
        """
        if not self.use_dynamic:
            return fallback_value
            
        self._load_cache()
        
        if self._trueval_cache is None or len(self._trueval_cache) == 0:
            return fallback_value
        
        token = self._extract_token(feed_str)
        if not token:
            return fallback_value
        
        try:
            filtered = self._trueval_cache.filter(
                (pl.col("token") == token) & 
                (pl.col("slot") == int(slot_ts))
            )
            
            if len(filtered) > 0:
                revenue = filtered["revenue"][0]
                if revenue is not None and revenue > 0:
                    # Data is already in OCEAN (Float64), not wei
                    return float(revenue)
        except Exception as e:
            logger.debug(f"Error getting revenue for {feed_str} at {slot_ts}: {e}")
        
        return fallback_value
    
    @enforce_types
    def get_others_accuracy(
        self,
        feed_str: str,
        slot_ts: UnixTimeS,
        lookback_slots: int = 100,
        fallback_value: float = 0.5
    ) -> float:
        """
        Get others_accuracy for a specific feed.
        
        Calculates accuracy from recent payout data (lookback_slots).
        
        @arguments
          feed_str -- Feed string like "binance TRX/USDT c 5m"
          slot_ts -- Slot timestamp (epoch)
          lookback_slots -- Number of recent slots to use for accuracy calculation
          fallback_value -- Value to return if data not found
        
        @return
          others_accuracy (0.0-1.0)
        """
        if not self.use_dynamic:
            return fallback_value
            
        self._load_cache()
        
        if self._payout_cache is None or len(self._payout_cache) == 0:
            return fallback_value
        
        token = self._extract_token(feed_str)
        if not token:
            return fallback_value
        
        try:
            # Get recent payouts for this feed
            filtered = self._payout_cache.filter(
                (pl.col("token") == token) & 
                (pl.col("slot") <= int(slot_ts)) &
                (pl.col("slot") > int(slot_ts) - (lookback_slots * 300))  # Approximate: 5m = 300s
            ).sort("slot", descending=True).head(lookback_slots)
            
            if len(filtered) == 0:
                return fallback_value
            
            # Calculate accuracy: correct predictions / total predictions
            correct = filtered.filter(
                pl.col("predvalue") == pl.col("truevalue")
            )
            
            if len(filtered) > 0:
                accuracy = len(correct) / len(filtered)
                return float(accuracy)
        except Exception as e:
            logger.debug(f"Error getting others_accuracy for {feed_str} at {slot_ts}: {e}")
        
        return fallback_value
    
    @staticmethod
    def _extract_token(feed_str: str) -> Optional[str]:
        """
        Extract token pair from feed string.
        E.g., "binance TRX/USDT c 5m" -> "TRX/USDT"
        """
        try:
            parts = feed_str.split()
            # Find the part that contains "/"
            for part in parts:
                if "/" in part:
                    return part
            return None
        except Exception:
            return None

