#!/usr/bin/env python3
"""
Quick diagnostic script to show what date range your simulation will cover.

This helps you understand if you're backtesting on the right time period.
"""

from datetime import datetime, timedelta
from pdr_backend.util.time_types import UnixTimeMs

def main():
    print("=" * 80)
    print("SIMULATION DATE RANGE CALCULATOR")
    print("=" * 80)
    print()
    
    # Configuration from your my_ppss.yaml
    st_timestr = "2024-11-01"  # From lake_ss.st_timestr
    test_n = 500  # From sim_ss.test_n
    
    print(f"Configuration:")
    print(f"  Start date (st_timestr): {st_timestr}")
    print(f"  Iterations (test_n): {test_n}")
    print()
    
    # Parse start date
    try:
        start_ut = UnixTimeMs.from_timestr(st_timestr)
        start_dt = start_ut.to_dt()
    except Exception as e:
        print(f"ERROR parsing start date '{st_timestr}': {e}")
        return
    
    print(f"Parsed start timestamp: {start_ut}")
    print(f"Parsed start date/time: {start_dt}")
    print()
    
    # Calculate end dates for different timeframes
    timeframes = {
        "5m": 5 * 60 * 1000,  # 5 minutes in milliseconds
        "1h": 60 * 60 * 1000,  # 1 hour in milliseconds
    }
    
    print("=" * 80)
    print("SIMULATION DATE RANGES BY TIMEFRAME:")
    print("=" * 80)
    print()
    
    for timeframe_name, timeframe_ms in timeframes.items():
        total_ms = test_n * timeframe_ms
        total_days = total_ms / (1000 * 60 * 60 * 24)
        total_hours = total_ms / (1000 * 60 * 60)
        
        end_ut = UnixTimeMs(start_ut + total_ms)
        end_dt = end_ut.to_dt()
        
        print(f"Timeframe: {timeframe_name}")
        print(f"  Start: {start_dt.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  End:   {end_dt.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  Duration: {total_days:.1f} days ({total_hours:.1f} hours)")
        print()
    
    # Check current date
    now = datetime.now()
    print("=" * 80)
    print("COMPARISON WITH CURRENT DATE:")
    print("=" * 80)
    print()
    print(f"Current date/time: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Start date:       {start_dt.strftime('%Y-%m-%d %H:%M:%S')}")
    
    days_ago = (now - start_dt).days
    print(f"Start date is:    {days_ago} days ago")
    print()
    
    # Show what iteration corresponds to current date
    print("=" * 80)
    print("ITERATION AT CURRENT DATE:")
    print("=" * 80)
    print()
    
    for timeframe_name, timeframe_ms in timeframes.items():
        time_diff_ms = UnixTimeMs.from_dt(now) - start_ut
        iterations_to_now = int(time_diff_ms / timeframe_ms)
        
        if iterations_to_now > 0 and iterations_to_now <= test_n:
            print(f"{timeframe_name} feeds: Iteration #{iterations_to_now} would be at current date")
            remaining = test_n - iterations_to_now
            print(f"  ({remaining} iterations would be in the future from {start_dt})")
        elif iterations_to_now > test_n:
            print(f"{timeframe_name} feeds: Current date is BEYOND your test_n={test_n} iterations")
            print(f"  (You'd need test_n={iterations_to_now} to reach current date)")
        else:
            print(f"{timeframe_name} feeds: Current date is BEFORE start date (shouldn't happen)")
        print()
    
    # Recommendations
    print("=" * 80)
    print("RECOMMENDATIONS:")
    print("=" * 80)
    print()
    
    if days_ago > 365:
        print("⚠️  WARNING: Your start date is more than 1 year ago!")
        print("   Consider using more recent data for better relevance.")
        print(f"   Suggested: 'st_timestr: \"{now - timedelta(days=90)}\"'")
    elif days_ago > 180:
        print("ℹ️  INFO: Your start date is 6+ months ago.")
        print("   This is fine for long-term backtesting.")
    else:
        print("✅ Your start date is recent (< 6 months ago).")
        print("   Good for testing recent market conditions.")
    
    print()
    print("=" * 80)

if __name__ == "__main__":
    main()

