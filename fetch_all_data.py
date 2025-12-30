#!/usr/bin/env python3
"""Comprehensive script to fetch sufficient OHLCV data for all feeds"""

import ccxt
import pandas as pd
import polars as pl
from datetime import datetime, timedelta
import time
import os
from pathlib import Path

def fetch_feed_data(exchange, symbol, timeframe):
    """Fetch sufficient data for one feed"""

    # Calculate days back needed for sufficient data
    if timeframe == '5m':
        days_back = 80  # 5m data: ~80 days for 20,000+ samples
        target_samples = 20000
    else:  # 1h
        days_back = 900  # 1h data: ~900 days (2.5 years) for 20,000+ samples
        target_samples = 20000

    start_time = datetime.now() - timedelta(days=days_back)
    since = int(start_time.timestamp() * 1000)

    all_data = []
    current_since = since
    max_requests = 200  # Should be enough for all data

    for i in range(max_requests):
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=current_since, limit=1000)

            if not ohlcv or len(ohlcv) == 0:
                break

            all_data.extend(ohlcv)

            # Move to next batch
            last_timestamp = ohlcv[-1][0]
            current_since = last_timestamp + 1

            # Stop if we have enough
            if len(all_data) >= target_samples:
                break

            time.sleep(0.1)  # Rate limiting

        except Exception as e:
            print(f"  Error on request {i+1}: {e}")
            break

    return all_data

def save_feed_data(data, symbol, timeframe, data_dir):
    """Save feed data to parquet"""
    if not data:
        return False

    # Convert to DataFrame
    df = pd.DataFrame(data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

    # Handle timestamps - try to convert from milliseconds, fallback to direct conversion
    try:
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
    except Exception:
        # Already datetime strings or objects, convert directly
        df['timestamp'] = pd.to_datetime(df['timestamp'])

    df['datetime'] = df['timestamp'].dt.strftime('%Y-%m-%d_%H:%M:%S.%f')

    # Convert to polars and save
    pl_df = pl.from_pandas(df)
    filename = data_dir / f"binance_{symbol.replace('/', '-')}_{timeframe}.parquet"
    pl_df.write_parquet(filename)

    return len(data)

def main():
    # All feeds from configuration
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

    print(f"🚀 Starting comprehensive data fetch for {len(feeds)} feeds...")
    print("Target: 16,000+ samples per feed for training")

    total_fetched = 0
    sufficient_feeds = 0
    total_samples = 0

    for i, (symbol, timeframe) in enumerate(feeds, 1):
        print(f"\n[{i}/{len(feeds)}] Fetching {symbol} {timeframe}...")

        # Load existing data if any
        filename = data_dir / f"binance_{symbol.replace('/', '-')}_{timeframe}.parquet"
        existing_samples = 0
        if filename.exists():
            try:
                existing_df = pl.read_parquet(filename)
                existing_samples = len(existing_df)
                print(f"  Existing data: {existing_samples} samples")
            except:
                existing_samples = 0

        # Fetch new data
        new_data = fetch_feed_data(exchange, symbol, timeframe)

        if new_data:
            # Combine with existing if needed
            if existing_samples > 0:
                # Load existing and combine
                existing_df = pl.read_parquet(filename)
                # Only keep OHLCV columns (exclude datetime column if present)
                if 'datetime' in existing_df.columns:
                    existing_df = existing_df.drop('datetime')
                existing_data = existing_df.to_pandas().values.tolist()

                # Combine and deduplicate
                all_data = existing_data + new_data
                seen_timestamps = set()
                unique_data = []
                for row in all_data:
                    # Convert timestamp to int for comparison (handles both int and Timestamp)
                    if hasattr(row[0], 'timestamp'):  # pandas Timestamp
                        ts = int(row[0].timestamp() * 1000)  # Convert to milliseconds
                    else:  # already int
                        ts = int(row[0])
                    if ts not in seen_timestamps:
                        seen_timestamps.add(ts)
                        # Keep original row data
                        unique_data.append(row)
                # Sort by timestamp
                unique_data.sort(key=lambda x: int(x[0].timestamp() * 1000) if hasattr(x[0], 'timestamp') else int(x[0]))
                final_samples = save_feed_data(unique_data, symbol, timeframe, data_dir)
            else:
                # Save new data only
                final_samples = save_feed_data(new_data, symbol, timeframe, data_dir)

            if final_samples:
                total_fetched += 1
                total_samples += final_samples

                # Check if sufficient
                if final_samples >= 15500:
                    sufficient_feeds += 1
                    status = "✅ SUFFICIENT"
                else:
                    status = "⚠️  INSUFFICIENT"

                print(f"  {status}: {final_samples} samples ({len(new_data)} new)")

        else:
            final_samples = existing_samples
            print(f"  ❌ FAILED: {final_samples} samples (no new data)")

    print("\n📊 FINAL RESULTS:")
    print(f"  Feeds processed: {total_fetched}/{len(feeds)}")
    print(f"  Feeds with sufficient data (≥15,500): {sufficient_feeds}/{len(feeds)}")
    print(f"  Total data points: {total_samples:,}")

    if sufficient_feeds == len(feeds):
        print("🎉 SUCCESS: All feeds ready for training!")
        print("\n✅ You can now run training without 'Too little data' errors.")
        print("💡 Run: pdr predictoor my_ppss.yaml sapphire-mainnet")
    else:
        insufficient = len(feeds) - sufficient_feeds
        print(f"⚠️  WARNING: {insufficient} feeds still need more data")
        print("💡 Consider running the script again or checking network connectivity.")

if __name__ == "__main__":
    main()
