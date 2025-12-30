#!/usr/bin/env python3
"""Test script to verify CCXT Binance data fetching"""

import ccxt
import time

def test_binance_fetch():
    """Test basic Binance data fetching"""
    try:
        # Initialize exchange
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'adjustForTimeDifference': True}
        })

        symbol = 'BTC/USDT'
        timeframe = '5m'

        print("Testing Binance CCXT connection...")

        # Test 1: Fetch recent data
        print("1. Fetching recent 5m BTC/USDT data...")
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=10)
        print(f"   Got {len(ohlcv)} candles")
        if ohlcv:
            print(f"   First candle: {ohlcv[0]}")
            print(f"   Last candle: {ohlcv[-1]}")

        # Test 2: Fetch historical data
        print("2. Fetching historical 5m BTC/USDT data...")
        # Go back 1 day
        since = exchange.milliseconds() - (24 * 60 * 60 * 1000)
        ohlcv_hist = exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=since, limit=100)
        print(f"   Got {len(ohlcv_hist)} historical candles")
        if ohlcv_hist:
            print(f"   Date range: {ohlcv_hist[0][0]} to {ohlcv_hist[-1][0]}")

        # Test 3: Try different timeframes
        print("3. Testing 1h timeframe...")
        ohlcv_1h = exchange.fetch_ohlcv(symbol, timeframe='1h', limit=10)
        print(f"   Got {len(ohlcv_1h)} 1h candles")

        print("✅ CCXT Binance test completed successfully!")

    except Exception as e:
        print(f"❌ CCXT test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_binance_fetch()
