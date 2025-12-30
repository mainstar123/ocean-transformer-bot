#!/usr/bin/env python3
"""
Script to fetch complete historical OHLCV data for all configured feeds.
This ensures we have sufficient data for training (15,000+ samples per feed).
"""

import os
import sys
import time
import pandas as pd
from datetime import datetime, timedelta
import ccxt
import polars as pl
from pathlib import Path

def fetch_ohlcv_data(exchange, symbol, timeframe, since, limit=1000):
    """Fetch OHLCV data from exchange"""
    try:
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=since, limit=limit)
        return ohlcv
    except Exception as e:
        print(f"Error fetching {symbol} {timeframe}: {e}")
        return []

def save_to_parquet(data, filename):
    """Save data to parquet format"""
    if not data:
        return False

    # Convert to DataFrame
    df = pd.DataFrame(data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

    # Convert timestamp to datetime
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
    df['datetime'] = df['timestamp'].dt.strftime('%Y-%m-%d_%H:%M:%S.%f')

    # Convert to polars and save
    pl_df = pl.from_pandas(df)
    pl_df.write_parquet(filename)
    return True

def main():
    # Configuration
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

    print(f"Starting comprehensive data fetch for {len(feeds)} feeds...")

    # Target: Fetch from January 2023 to now
    # For each feed, we'll fetch data in chunks to avoid API limits
    total_fetched = 0

    for symbol, timeframe in feeds:
        print(f"\nFetching {symbol} {timeframe}...")

        filename = data_dir / f"binance_{symbol.replace('/', '-')}_{timeframe}.parquet"

        # Load existing data
        existing_data = []
        if filename.exists():
            try:
                existing_df = pl.read_parquet(filename)
                existing_data = existing_df.to_pandas().values.tolist()
                print(f"  Existing data: {len(existing_data)} rows")
            except Exception as e:
                print(f"  Error loading existing data: {e}")
                existing_data = []

        # Calculate how much more data we need
        target_rows = 20000  # Target more than the 15,500 minimum
        current_rows = len(existing_data)

        if current_rows >= target_rows:
            print(f"  ✓ Already has {current_rows} rows (target: {target_rows})")
            continue

        # Fetch historical data in chunks
        all_data = existing_data.copy()
        chunks_fetched = 0

        # Start from January 2023 and work forward
        start_date = datetime(2023, 1, 1)
        current_fetch_date = start_date

        max_chunks = 50  # Limit to avoid infinite loops
        chunk_size = 1000  # Binance max per request

        while current_rows < target_rows and chunks_fetched < max_chunks and current_fetch_date < datetime.now():
            try:
                # Fetch chunk
                since = int(current_fetch_date.timestamp() * 1000)
                new_data = fetch_ohlcv_data(exchange, symbol, timeframe, since, limit=chunk_size)

                if not new_data:
                    print(f"  No more data available from {current_fetch_date.date()}")
                    break

                # Add to collection
                all_data.extend(new_data)
                chunks_fetched += 1

                # Remove duplicates and sort
                seen_timestamps = set()
                unique_data = []
                for row in all_data:
                    ts = row[0]
                    if ts not in seen_timestamps:
                        seen_timestamps.add(ts)
                        unique_data.append(row)

                # Sort by timestamp
                unique_data.sort(key=lambda x: x[0])
                all_data = unique_data
                current_rows = len(all_data)

                print(f"  Chunk {chunks_fetched}: {len(new_data)} new rows, total: {current_rows}")

                # Save progress every 5 chunks
                if chunks_fetched % 5 == 0:
                    if save_to_parquet(all_data, filename):
                        print(f"  Progress saved: {current_rows} rows")
                    else:
                        print("  Failed to save progress")

                # Move to next chunk (based on timeframe)
                if timeframe == '5m':
                    current_fetch_date += timedelta(days=7)  # 7 days worth of 5m data
                else:  # 1h
                    current_fetch_date += timedelta(days=30)  # 30 days worth of 1h data

                # Rate limiting
                time.sleep(0.2)

            except Exception as e:
                print(f"  Error fetching chunk {chunks_fetched}: {e}")
                break

        # Final save
        if current_rows > len(existing_data):
            if save_to_parquet(all_data, filename):
                print(f"  ✓ Final: {current_rows} rows saved")
                total_fetched += 1
            else:
                print("  ✗ Failed to save final data"
        else:
            print(f"  - No new data fetched")

    print(f"\nData fetching completed! {total_fetched} feeds updated.")

    # Final verification
    print("\nFinal data summary:")
    total_rows = 0
    sufficient_feeds = 0

    for symbol, timeframe in feeds:
        filename = data_dir / f"binance_{symbol.replace('/', '-')}_{timeframe}.parquet"
        if filename.exists():
            try:
                df = pl.read_parquet(filename)
                rows = len(df)
                total_rows += rows
                status = "✓" if rows >= 15500 else "✗"
                if rows >= 15500:
                    sufficient_feeds += 1
                print(f"  {status} {symbol} {timeframe}: {rows} rows")
            except Exception as e:
                print(f"  ✗ {symbol} {timeframe}: Error - {e}")

    print(f"\nSUMMARY:")
    print(f"  Total data points: {total_rows}")
    print(f"  Average per feed: {total_rows // len(feeds)}")
    print(f"  Feeds with sufficient data (≥15,500): {sufficient_feeds}/{len(feeds)}")

    if sufficient_feeds == len(feeds):
        print("🎉 ALL FEEDS READY FOR TRAINING!")
    else:
        print(f"⚠️  {len(feeds) - sufficient_feeds} feeds still need more data")

if __name__ == "__main__":
    main()
