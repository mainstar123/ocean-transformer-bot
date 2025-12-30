#!/usr/bin/env python3
"""
Refined st_timestr calculation that accounts for feed usage patterns.

Observation from logs:
- Most iterations: 10 feeds (5m only) - at 5:05, 5:10, 5:15, etc.
- Some iterations: 20 feeds (10 5m + 10 1h) - at 5:00, 6:00, 7:00, etc.

BUT: Training still needs ALL 20 feeds, including 1h feeds!
"""

from datetime import datetime, timedelta

def calculate_st_timestr_refined(test_n=500, current_date_str="2025-11-28"):
    """
    Calculate st_timestr with different scenarios based on feed usage.
    """
    
    # Configuration
    max_n_train = 4000
    autoregressive_n = 220
    
    current_date = datetime.strptime(current_date_str, "%Y-%m-%d")
    
    # Total candles needed
    total_candles_needed = max_n_train + autoregressive_n + test_n
    
    print("=" * 80)
    print("REFINED ST_TIMESTR CALCULATION")
    print("=" * 80)
    print()
    print(f"Configuration:")
    print(f"  max_n_train:      {max_n_train:,}")
    print(f"  autoregressive_n: {autoregressive_n:,}")
    print(f"  test_n:           {test_n:,}")
    print(f"  Current date:     {current_date_str}")
    print()
    
    # Feed usage pattern
    print("=" * 80)
    print("FEED USAGE PATTERN OBSERVED:")
    print("=" * 80)
    print()
    print("From logs:")
    print("  • Iter #61 at 05:00 → 20 feeds (10 5m + 10 1h)")
    print("  • Iter #62 at 05:05 → 10 feeds (5m only)")
    print("  • Iter #63 at 05:10 → 10 feeds (5m only)")
    print("  • Iter #64 at 05:15 → 10 feeds (5m only)")
    print()
    print("Pattern:")
    print("  • Top of hour (minute=0): 20 feeds (10 5m + 10 1h)")
    print("  • Other times: 10 feeds (5m only)")
    print()
    
    # Calculate iterations at top of hour
    # 500 iterations at 5-minute intervals
    # Iterations at :00, :05, :10, :15, :20, :25, :30, :35, :40, :45, :50, :55
    # Every 12 iterations = 1 hour
    iterations_per_hour = 12
    iterations_with_1h = test_n // iterations_per_hour + (1 if test_n % iterations_per_hour > 0 else 0)
    
    print(f"Out of {test_n} iterations:")
    print(f"  • ~{iterations_with_1h} iterations will use 1h feeds (at top of hour)")
    print(f"  • ~{test_n - iterations_with_1h} iterations will use only 5m feeds")
    print()
    
    # Scenario 1: Train and predict with ALL feeds (including 1h)
    print("=" * 80)
    print("SCENARIO 1: FULL SUPPORT (Train & Predict ALL 20 feeds)")
    print("=" * 80)
    print()
    print("Requirements:")
    print("  • Train ALL 20 feeds (10 5m + 10 1h)")
    print("  • Predict with 1h feeds at top of hours")
    print("  • Need data for 1h feeds (MOST RESTRICTIVE)")
    print()
    
    hours_1h = total_candles_needed  # 1h feeds need 1 hour per candle
    days_1h = hours_1h / 24
    start_date_1h = current_date - timedelta(hours=hours_1h)
    
    print(f"  Total candles: {total_candles_needed:,}")
    print(f"  Duration:      {days_1h:.1f} days ({hours_1h:.1f} hours)")
    print(f"  Start date:    {start_date_1h.strftime('%Y-%m-%d')}")
    print()
    print(f"  ✅ st_timestr: \"{start_date_1h.strftime('%Y-%m-%d')}\"")
    print()
    
    # Scenario 2: Only 5m feeds (ignore 1h)
    print("=" * 80)
    print("SCENARIO 2: 5M FEEDS ONLY (Ignore 1h feeds)")
    print("=" * 80)
    print()
    print("Requirements:")
    print("  • Train only 10 feeds (5m)")
    print("  • Predict only with 5m feeds")
    print("  • Skip 1h feeds entirely")
    print()
    
    hours_5m = total_candles_needed / 12  # 12 candles per hour for 5m
    days_5m = hours_5m / 24
    start_date_5m = current_date - timedelta(hours=hours_5m)
    
    print(f"  Total candles: {total_candles_needed:,}")
    print(f"  Duration:      {days_5m:.1f} days ({hours_5m:.1f} hours)")
    print(f"  Start date:    {start_date_5m.strftime('%Y-%m-%d')}")
    print()
    print(f"  ✅ st_timestr: \"{start_date_5m.strftime('%Y-%m-%d')}\"")
    print()
    
    # Scenario 3: Your suggestion (test_n iterations only)
    print("=" * 80)
    print("SCENARIO 3: TEST ITERATIONS ONLY (Your suggestion)")
    print("=" * 80)
    print()
    print("Requirements:")
    print("  • Only test_n = 500 iterations")
    print("  • Ignores training data requirements!")
    print("  • ⚠️  WILL FAIL - not enough data for training")
    print()
    
    candles_test_only = test_n
    hours_test_only_5m = candles_test_only / 12
    days_test_only_5m = hours_test_only_5m / 24
    start_date_test_only = current_date - timedelta(hours=hours_test_only_5m)
    
    print(f"  Iterations:    {test_n:,}")
    print(f"  Duration:      {days_test_only_5m:.1f} days")
    print(f"  Start date:    {start_date_test_only.strftime('%Y-%m-%d')}")
    print()
    print(f"  ❌ st_timestr: \"{start_date_test_only.strftime('%Y-%m-%d')}\"")
    print(f"     ⚠️  INSUFFICIENT - Missing {max_n_train + autoregressive_n:,} candles for training!")
    print()
    
    # Best option analysis
    print("=" * 80)
    print("BEST OPTION ANALYSIS:")
    print("=" * 80)
    print()
    
    print("Your observation:")
    print(f"  • test_n = 500 iterations")
    print(f"  • 5m feeds: 288 candles/day")
    print(f"  • 500 iterations ≈ 500/288 ≈ 1.74 days ≈ 2 days")
    print(f"  • Suggested: st_timestr = \"2025-11-26\" (2 days ago)")
    print()
    
    print("⚠️  PROBLEM with this approach:")
    print()
    print("  You're only counting TEST iterations, but forgetting:")
    print(f"    1. Training needs {max_n_train:,} candles")
    print(f"    2. Lookback needs {autoregressive_n:,} candles")
    print(f"    3. Total needed: {total_candles_needed:,} candles (not just {test_n:,})")
    print()
    
    print("  If you use st_timestr = \"2025-11-26\":")
    print(f"    • You'll have: ~576 candles (2 days × 288)")
    print(f"    • You need: {total_candles_needed:,} candles")
    print(f"    • Missing: {total_candles_needed - 576:,} candles")
    print(f"    • Result: ❌ SIMULATION WILL CRASH with 'Too little data' error!")
    print()
    
    # Recommended options
    print("=" * 80)
    print("RECOMMENDED OPTIONS:")
    print("=" * 80)
    print()
    
    print("Option A: FULL SUPPORT (Recommended)")
    print("  • Supports ALL feeds (5m + 1h)")
    print("  • Works for all use cases")
    print(f"  • st_timestr: \"{start_date_1h.strftime('%Y-%m-%d')}\"")
    print(f"  • Data range: {days_1h:.1f} days")
    print()
    
    print("Option B: 5M FEEDS ONLY (Faster, limited)")
    print("  • Only supports 5m feeds")
    print("  • Skips 1h feed predictions")
    print(f"  • st_timestr: \"{start_date_5m.strftime('%Y-%m-%d')}\"")
    print(f"  • Data range: {days_5m:.1f} days")
    print("  • Trade-off: Can't use 1h feeds at top of hours")
    print()
    
    print("Option C: HYBRID (Advanced)")
    print("  • Use shorter st_timestr for 5m only")
    print("  • Disable 1h feeds in config")
    print("  • Reduce max_n_train to fit shorter window")
    print()
    
    return {
        "full": start_date_1h.strftime("%Y-%m-%d"),
        "5m_only": start_date_5m.strftime("%Y-%m-%d"),
        "test_only": start_date_test_only.strftime("%Y-%m-%d")
    }

if __name__ == "__main__":
    results = calculate_st_timestr_refined(test_n=500, current_date_str="2025-11-28")
    
    print("=" * 80)
    print("SUMMARY:")
    print("=" * 80)
    print()
    print(f"❌ Your suggestion \"2025-11-26\": INSUFFICIENT DATA")
    print(f"✅ Option A (Full): \"{results['full']}\" - {196.7:.1f} days")
    print(f"✅ Option B (5m only): \"{results['5m_only']}\" - {16.4:.1f} days")
    print()
    print("The key insight: You need data for TRAINING, not just testing!")

