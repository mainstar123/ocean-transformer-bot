#!/usr/bin/env python3
"""
Quick script to fetch sufficient OHLCV data for training.
Fetches recent data in large batches to reach the required 15,500+ samples per feed.
"""

import os
import time
import pandas as pd
from datetime import datetime, timedelta
import ccxt
import polars as pl
from pathlib import Path

def fetch_recent_data(exchange, symbol, timeframe, days_back=365):
    """Fetch recent data going back specified days"""
    try:
        # Calculate start time
        start_time = datetime.now() - timedelta(days=days_back)
        since = int(start_time.timestamp() * 1000)

        # Fetch data in chunks to avoid API limits
        all_data = []
        current_since = since
        max_requests = 50  # Limit API calls

        for i in range(max_requests):
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=current_since, limit=1000)

            if not ohlcv:
                break

            all_data.extend(ohlcv)

            # Move to next chunk
            last_timestamp = ohlcv[-1][0]
            current_since = last_timestamp + 1  # Start from next millisecond

            # Stop if we have enough data
            if len(all_data) >= 20000:  # Target 20k samples
                break

            # Rate limiting
            time.sleep(0.1)

        return all_data

    except Exception as e:
        print(f"Error fetching {symbol} {timeframe}: {e}")
        return []

def main():
    # Configuration - all 20 feeds
    feeds = [
        ('BTC/USDT', '5m'), ('BTC/USDT', '1h'),
        ('ETH/USDT', '5m'), ('ETH/USDT', '1h'),
        ('BNB/USDT', '5m'), ('BNB/USDT', '1h'),
        ('XRP/USDT', '5m'), ('XRP/USDT', '1h'),
        ('ADA/USDT', '5m'), ('ADA/USDT', '1h'),
        ('DOGE/USDT', '5m'), ('DOGE/USDT', '1h'),
        ('SOL/USDT', '5m'), ('SOL/USDT', '1h'),
        ('LTC/USDT', '5m'), ('LTC/USDT', '1h'),
        ('TRX/USDT', '5m'), ('TRX/USDT', '1h'),
        ('DOT/USDT', '5m'), ('DOT/USDT', '1h'),
    ]

    # Data directory
    data_dir = Path('lake_data')
    data_dir.mkdir(exist_ok=True)

    # Initialize exchange
    exchange = ccxt.binance({
        'enableRateLimit': True,
        'options': {'adjustForTimeDifference': True}
    })

    print(f"🚀 Starting quick data fetch for {len(feeds)} feeds...")
    print("Target: 15,500+ samples per feed for training")

    total_fetched = 0
    sufficient_feeds = 0

    for i, (symbol, timeframe) in enumerate(feeds, 1):
        print(f"\n[{i}/{len(feeds)}] Fetching {symbol} {timeframe}...")

        filename = data_dir / f"binance_{symbol.replace('/', '-')}_{timeframe}.parquet"

        # Load existing data
        existing_data = []
        if filename.exists():
            try:
                existing_df = pl.read_parquet(filename)
                existing_data = existing_df.to_pandas().values.tolist()
            except:
                existing_data = []

        # Fetch recent data (last 365 days should give us plenty)
        new_data = fetch_recent_data(exchange, symbol, timeframe, days_back=365)

        if new_data:
            # Combine and deduplicate
            all_data = existing_data + new_data
            seen_timestamps = set()
            unique_data = []
            for row in all_data:
                ts = row[0]
                if ts not in seen_timestamps:
                    seen_timestamps.add(ts)
                    unique_data.append(row)

            # Sort by timestamp
            unique_data.sort(key=lambda x: x[0])

            # Save
            df = pd.DataFrame(unique_data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df['datetime'] = df['timestamp'].dt.strftime('%Y-%m-%d_%H:%M:%S.%f')

            pl_df = pl.from_pandas(df)
            pl_df.write_parquet(filename)

            rows = len(unique_data)
            total_fetched += 1

            # Check if sufficient
            if rows >= 15500:
                sufficient_feeds += 1
                status = "✅ SUFFICIENT"
            else:
                status = "⚠️  INSUFFICIENT"

            print(f"  {status}: {rows} rows ({len(new_data)} new)")

        else:
            rows = len(existing_data)
            print(f"  ❌ FAILED: {rows} rows (no new data)")

    print("
📊 FINAL RESULTS:"    print(f"  Feeds processed: {total_fetched}/{len(feeds)}")
    print(f"  Feeds with sufficient data (≥15,500): {sufficient_feeds}/{len(feeds)}")

    if sufficient_feeds == len(feeds):
        print("🎉 SUCCESS: All feeds ready for training!")
        print("\nYou can now run training without 'Too little data' errors.")
    else:
        print(f"⚠️  WARNING: {len(feeds) - sufficient_feeds} feeds still need more data")
        print("Consider running again or checking API limits.")

if __name__ == "__main__":
    main()
