#!/usr/bin/env python3
"""
Calculate the most recent st_timestr for simulation given test_n and current date.

Formula based on aimodel_data_factory.py:
  required_data = max_n_train + autoregressive_n + test_n
  
Where:
  - max_n_train: Training data size
  - autoregressive_n: Lookback window for model
  - test_n: Number of backtest iterations
"""

from datetime import datetime, timedelta

def calculate_st_timestr(test_n=500, current_date_str="2025-11-28"):
    """
    Calculate the most recent st_timestr that provides enough data for backtesting.
    
    Args:
        test_n: Number of backtest iterations (default: 500)
        current_date_str: Current date as string "YYYY-MM-DD" (default: "2025-11-28")
    
    Returns:
        Dictionary with calculations for both 5m and 1h timeframes
    """
    
    # Configuration from my_ppss.yaml
    max_n_train = 4000
    autoregressive_n = 220
    
    # Parse current date
    current_date = datetime.strptime(current_date_str, "%Y-%m-%d")
    
    # Calculate total data points needed
    # Formula from aimodel_data_factory.py line 161-167:
    #   maxshift = testshift + autoregressive_n
    #   In mainnet_validation_mode: testshift = 0
    #   Required: maxshift + max_n_train = autoregressive_n + max_n_train
    #   Plus test_n iterations for backtesting
    total_candles_needed = max_n_train + autoregressive_n + test_n
    
    print("=" * 80)
    print("ST_TIMESTR CALCULATION")
    print("=" * 80)
    print()
    print(f"Configuration:")
    print(f"  max_n_train:      {max_n_train:,} candles (training data)")
    print(f"  autoregressive_n: {autoregressive_n:,} candles (lookback window)")
    print(f"  test_n:           {test_n:,} iterations (backtest)")
    print(f"  Current date:     {current_date_str}")
    print()
    
    print(f"Total candles needed: {max_n_train:,} + {autoregressive_n:,} + {test_n:,} = {total_candles_needed:,}")
    print()
    
    results = {}
    
    # Calculate for 5-minute feeds
    timeframe_5m = {
        "name": "5-minute",
        "minutes_per_candle": 5,
        "candles_per_hour": 12,
        "candles_per_day": 288
    }
    
    hours_5m = total_candles_needed / timeframe_5m["candles_per_hour"]
    days_5m = hours_5m / 24
    weeks_5m = days_5m / 7
    
    start_date_5m = current_date - timedelta(hours=hours_5m)
    
    results["5m"] = {
        "total_candles": total_candles_needed,
        "hours": hours_5m,
        "days": days_5m,
        "weeks": weeks_5m,
        "start_date": start_date_5m,
        "st_timestr": start_date_5m.strftime("%Y-%m-%d")
    }
    
    # Calculate for 1-hour feeds (MOST RESTRICTIVE - determines the limit)
    timeframe_1h = {
        "name": "1-hour",
        "minutes_per_candle": 60,
        "candles_per_hour": 1,
        "candles_per_day": 24
    }
    
    hours_1h = total_candles_needed / timeframe_1h["candles_per_hour"]
    days_1h = hours_1h / 24
    weeks_1h = days_1h / 7
    
    start_date_1h = current_date - timedelta(hours=hours_1h)
    
    results["1h"] = {
        "total_candles": total_candles_needed,
        "hours": hours_1h,
        "days": days_1h,
        "weeks": weeks_1h,
        "start_date": start_date_1h,
        "st_timestr": start_date_1h.strftime("%Y-%m-%d")
    }
    
    # Print results
    print("=" * 80)
    print("CALCULATION RESULTS BY TIMEFRAME:")
    print("=" * 80)
    print()
    
    for tf_key in ["5m", "1h"]:
        tf_name = timeframe_5m["name"] if tf_key == "5m" else timeframe_1h["name"]
        r = results[tf_key]
        
        print(f"{tf_name.upper()} FEEDS:")
        print(f"  Total candles needed: {r['total_candles']:,}")
        print(f"  Duration:            {r['hours']:.1f} hours = {r['days']:.1f} days = {r['weeks']:.1f} weeks")
        print(f"  Start date:          {r['st_timestr']}")
        print(f"  Start datetime:      {r['start_date'].strftime('%Y-%m-%d %H:%M:%S')}")
        print()
    
    # The 1h feeds are MOST RESTRICTIVE (need the most time)
    most_recent_st_timestr = results["1h"]["st_timestr"]
    
    print("=" * 80)
    print("RECOMMENDATION:")
    print("=" * 80)
    print()
    print(f"✅ Use 1h timeframe calculation (MOST RESTRICTIVE):")
    print(f"   st_timestr: \"{most_recent_st_timestr}\"")
    print()
    print(f"This ensures you have enough data for BOTH 5m and 1h feeds.")
    print(f"The 1h feeds need {results['1h']['days']:.1f} days, which is MORE than")
    print(f"5m feeds need ({results['5m']['days']:.1f} days), so use the 1h calculation.")
    print()
    
    # Add buffer recommendation
    buffer_days = 7  # 1 week buffer
    safe_start_date = start_date_1h - timedelta(days=buffer_days)
    safe_st_timestr = safe_start_date.strftime("%Y-%m-%d")
    
    print("=" * 80)
    print("SAFE RECOMMENDATION (with buffer):")
    print("=" * 80)
    print()
    print(f"✅ Recommended st_timestr (with {buffer_days}-day buffer):")
    print(f"   st_timestr: \"{safe_st_timestr}\"")
    print()
    
    return results

if __name__ == "__main__":
    # Current date from user query
    results = calculate_st_timestr(test_n=500, current_date_str="2025-11-28")
    
    print("=" * 80)
    print("EXPLANATION:")
    print("=" * 80)
    print()
    print("Why is this calculated?")
    print()
    print("The simulation needs enough historical data to:")
    print("1. Train the model on max_n_train samples (4000 candles)")
    print("2. Provide autoregressive_n lookback window (220 candles)")
    print("3. Run test_n iterations of backtesting (500 iterations)")
    print()
    print("Formula: total_candles = max_n_train + autoregressive_n + test_n")
    print()
    print("The 1-hour timeframe is MOST RESTRICTIVE because:")
    print("- Same number of candles needed, but each candle = 1 hour")
    print("- Therefore needs the MOST TIME (days/weeks)")
    print("- If you have enough data for 1h, you definitely have enough for 5m")
    print()
    print("This ensures your simulation has sufficient data for all feeds!")

