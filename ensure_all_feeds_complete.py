#!/usr/bin/env python3
"""
Script to ensure all feeds reach the required data threshold before proceeding.
This monitors data completion and can be used to verify all feeds have sufficient data.
"""

import pandas as pd
import os
import time
import sys

REQUIRED_POINTS = 10500

def check_data_completion():
    """Check how many feeds have sufficient data"""
    data_dir = 'lake_data'
    files = [f for f in os.listdir(data_dir) if f.endswith('.parquet')]
    
    complete_feeds = []
    incomplete_feeds = []
    
    for f in sorted(files):
        try:
            df = pd.read_parquet(f'{data_dir}/{f}')
            current = len(df)
            if current >= REQUIRED_POINTS:
                complete_feeds.append(f)
            else:
                needed = REQUIRED_POINTS - current
                incomplete_feeds.append((f, current, needed))
        except Exception as e:
            print(f"Error reading {f}: {e}")
    
    return complete_feeds, incomplete_feeds

def main():
    print("🔍 Ensuring All Feeds Reach Required Data Threshold")
    print("=" * 60)
    print(f"Target: {REQUIRED_POINTS:,} data points per feed")
    print()
    
    while True:
        complete_feeds, incomplete_feeds = check_data_completion()
        
        print(f"📊 Status: {len(complete_feeds)}/{len(complete_feeds) + len(incomplete_feeds)} feeds complete")
        
        if incomplete_feeds:
            print("\n⏳ INCOMPLETE FEEDS:")
            for feed, current, needed in incomplete_feeds:
                print(f"  • {feed}: {current:,} points (needs {needed:,} more)")
            print(f"\n💡 Bot should continue fetching data automatically...")
            print("   Monitor with: tail -f logs/output_mainnet.txt | grep 'appended.*rows'")
        else:
            print("\n🎉 ALL FEEDS COMPLETE!")
            print("✅ All feeds have sufficient data for training")
            break
            
        print("\n⏰ Checking again in 30 seconds... (Ctrl+C to stop)")
        time.sleep(30)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n👋 Monitoring stopped by user")
        sys.exit(0)
