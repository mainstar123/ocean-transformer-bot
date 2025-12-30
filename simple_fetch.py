#!/usr/bin/env python3
"""Simple script to fetch data for one feed and verify it works"""

import ccxt
import pandas as pd
import polars as pl
from datetime import datetime, timedelta
import time

def main():
    # Initialize exchange
    exchange = ccxt.binance({
        'enableRateLimit': True,
        'options': {'adjustForTimeDifference': True}
    })

    symbol = 'BTC/USDT'
    timeframe = '5m'

    print(f"Fetching {symbol} {timeframe} data...")

    # Fetch enough data for training (15,500+ samples)
    if timeframe == '5m':
        days_back = 60  # 5m data: ~60 days for 15,000+ samples
    else:  # 1h
        days_back = 700  # 1h data: ~700 days (2 years) for 15,000+ samples
    start_time = datetime.now() - timedelta(days=days_back)
    since = int(start_time.timestamp() * 1000)

    print(f"Fetching from {start_time.date()} to now...")

    all_data = []
    current_since = since
    max_requests = 100  # Should get ~30,000 data points

    for i in range(max_requests):
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=current_since, limit=1000)

            if not ohlcv or len(ohlcv) == 0:
                print(f"Request {i+1}: No more data")
                break

            all_data.extend(ohlcv)
            print(f"Request {i+1}: Got {len(ohlcv)} candles, total: {len(all_data)}")

            # Move to next batch
            last_timestamp = ohlcv[-1][0]
            current_since = last_timestamp + 1

            # Stop if we have enough
            if len(all_data) >= 20000:
                print("Reached target of 20,000 data points")
                break

            time.sleep(0.1)  # Rate limiting

        except Exception as e:
            print(f"Error on request {i+1}: {e}")
            break

    # Save data
    if all_data:
        print(f"Saving {len(all_data)} data points...")

        # Convert to DataFrame
        df = pd.DataFrame(all_data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df['datetime'] = df['timestamp'].dt.strftime('%Y-%m-%d_%H:%M:%S.%f')

        # Convert to polars and save
        pl_df = pl.from_pandas(df)
        filename = f'lake_data/binance_{symbol.replace("/", "-")}_{timeframe}.parquet'
        pl_df.write_parquet(filename)

        print(f"✅ Saved to {filename}")
        print(f"   Data range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        print(f"   Total rows: {len(df)}")

        # Check if sufficient for training
        if len(df) >= 15500:
            print("✅ SUFFICIENT for training (≥15,500 samples)")
        else:
            print(f"⚠️  INSUFFICIENT for training (need ≥15,500, have {len(df)})")

    else:
        print("❌ No data fetched")

if __name__ == "__main__":
    main()
