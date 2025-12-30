#!/usr/bin/env python3
"""
Data Fetching Service for Ocean Predictoor Bot Training

This script continuously starts the bot briefly to fetch data, then stops it,
accumulating data until sufficient training data is available.
"""

import time
import logging
import signal
import sys
import subprocess
import os
from pathlib import Path
import polars as pl

# Configuration
REQUIRED_POINTS_PER_FEED = 15500  # 15000 training + 500 autoregressive + buffer
MIN_POINTS_PER_FEED = 12500  # Minimum to attempt training
CHECK_INTERVAL = 30  # Check every 30 seconds
BOT_RUNTIME = 25  # Run bot for 25 seconds each cycle

# Feeds to check
FEEDS = [
    "binance BTC/USDT 5m", "binance ETH/USDT 5m", "binance BNB/USDT 5m",
    "binance XRP/USDT 5m", "binance ADA/USDT 5m", "binance DOGE/USDT 5m",
    "binance SOL/USDT 5m", "binance LTC/USDT 5m", "binance TRX/USDT 5m",
    "binance DOT/USDT 5m", "binance BTC/USDT 1h", "binance ETH/USDT 1h",
    "binance BNB/USDT 1h", "binance XRP/USDT 1h", "binance ADA/USDT 1h",
    "binance DOGE/USDT 1h", "binance SOL/USDT 1h", "binance LTC/USDT 1h",
    "binance TRX/USDT 1h", "binance DOT/USDT 1h"
]

class DataFetcherService:
    def __init__(self):
        self.running = True

        # Setup logging
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('logs/data_fetching_service.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)

        # Setup signal handlers
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

    def signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.running = False

    def check_data_sufficiency(self):
        """Check how much data we have for each feed"""
        data_status = {}

        for feed_str in FEEDS:
            try:
                exchange, pair, timeframe = feed_str.split()
                parquet_file = Path(f"lake_data/binance_{pair.replace('/', '-')}_{timeframe}.parquet")

                if parquet_file.exists():
                    df = pl.read_parquet(str(parquet_file))
                    point_count = len(df)
                    data_status[feed_str] = point_count
                else:
                    data_status[feed_str] = 0

            except Exception as e:
                self.logger.error(f"Error checking data for {feed_str}: {e}")
                data_status[feed_str] = 0

        return data_status

    def is_data_sufficient(self, data_status):
        """Check if we have enough data"""
        sufficient_feeds = sum(1 for points in data_status.values() if points >= MIN_POINTS_PER_FEED)
        total_feeds = len(FEEDS)
        sufficiency_ratio = sufficient_feeds / total_feeds

        self.logger.info(f"Data sufficiency: {sufficient_feeds}/{total_feeds} feeds ready ({sufficiency_ratio:.1%})")
        return sufficient_feeds >= 15  # At least 15 out of 20 feeds ready

    def run_data_fetching_cycle(self):
        """Run one data fetching cycle"""
        self.logger.info("Starting data fetching cycle...")

        data_status = self.check_data_sufficiency()
        total_points = sum(data_status.values())
        avg_points = total_points / len(data_status) if data_status else 0

        self.logger.info(f"Current data: {total_points} total points, {avg_points:.0f} avg per feed")

        # Check if we have enough data
        if self.is_data_sufficient(data_status):
            self.logger.info("✅ SUFFICIENT DATA ACCUMULATED! Ready for training.")
            self.running = False
            return

        # Start bot for BOT_RUNTIME seconds to fetch data
        self.logger.info(f"Starting bot for {BOT_RUNTIME} seconds to fetch data...")

        try:
            # Start bot
            env = os.environ.copy()
            process = subprocess.Popen(
                ["./pdr", "predictoor", "my_ppss.yaml", "sapphire-mainnet"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=os.getcwd()
            )

            # Let it run
            time.sleep(BOT_RUNTIME)

            # Stop bot
            process.terminate()
            try:
                process.wait(timeout=5)
                self.logger.info("Bot stopped successfully")
            except subprocess.TimeoutExpired:
                process.kill()
                self.logger.warning("Bot had to be force-killed")

        except Exception as e:
            self.logger.error(f"Error running bot: {e}")

    def run(self):
        """Main service loop"""
        self.logger.info("🚀 Starting Data Fetching Service")
        self.logger.info(f"Target: {REQUIRED_POINTS_PER_FEED} points per feed")
        self.logger.info(f"Minimum: {MIN_POINTS_PER_FEED} points per feed")
        self.logger.info(f"Feeds to monitor: {len(FEEDS)}")
        self.logger.info("Method: Start bot → fetch data → stop bot → check → repeat")

        try:
            while self.running:
                self.run_data_fetching_cycle()

                if self.running:
                    self.logger.info(f"Sleeping {CHECK_INTERVAL}s before next cycle...")
                    time.sleep(CHECK_INTERVAL)

        except Exception as e:
            self.logger.error(f"Unexpected error: {e}")
            self.running = False

        self.logger.info("🛑 Data Fetching Service stopped")

def main():
    service = DataFetcherService()
    service.run()

if __name__ == "__main__":
    main()