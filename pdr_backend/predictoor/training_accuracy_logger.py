"""
Training Accuracy Logger for Predictoor Bot

Logs training accuracy per feed per training iteration to CSV file.
Format: Columns = feed names, Rows = training iteration number, Cells = accuracy
"""
import csv
import logging
import os
from typing import Dict, Optional
from pathlib import Path

from enforce_typing import enforce_types

logger = logging.getLogger("training_accuracy_logger")


@enforce_types
class TrainingAccuracyLogger:
    """
    Logs training accuracy per feed per training iteration to CSV.
    
    CSV Format:
    - First column: "training_iter" (training iteration number)
    - Subsequent columns: Feed names (e.g., "binance BTC/USDT c 5m")
    - Rows: Each training iteration
    - Cells: Accuracy value (0.0-1.0) for that feed at that training iteration
    """
    
    def __init__(self, log_dir: str = "logs", filename: str = "training_accuracy.csv"):
        """
        @arguments
          log_dir -- Directory to save CSV file
          filename -- Name of CSV file
        """
        self.log_dir = Path(log_dir)
        self.filename = filename
        self.csv_path = self.log_dir / filename
        
        # Track all feeds we've seen (for column ordering)
        self.all_feeds: list[str] = []
        
        # Track training iterations and accuracies: {training_iter: {feed_name: accuracy}}
        self.accuracy_data: Dict[int, Dict[str, float]] = {}
        
        # Ensure log directory exists
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Load existing CSV if it exists
        self._load_existing_csv()
        
        logger.info(f"TrainingAccuracyLogger initialized. CSV: {self.csv_path}")
    
    def _load_existing_csv(self):
        """Load existing CSV file if it exists to preserve history."""
        if not self.csv_path.exists():
            logger.info(f"CSV file does not exist yet: {self.csv_path}. Will create new one.")
            return
        
        try:
            with open(self.csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                
                if not rows:
                    logger.info("Existing CSV file is empty. Starting fresh.")
                    return
                
                # Extract feed names from header (skip "training_iter" column)
                header = reader.fieldnames
                if header and "training_iter" in header:
                    self.all_feeds = [col for col in header if col != "training_iter"]
                else:
                    logger.warning("CSV header missing 'training_iter'. Starting fresh.")
                    return
                
                # Load existing data
                for row in rows:
                    training_iter = int(row["training_iter"])
                    self.accuracy_data[training_iter] = {}
                    for feed in self.all_feeds:
                        acc_str = row.get(feed, "")
                        if acc_str and acc_str.strip():
                            try:
                                self.accuracy_data[training_iter][feed] = float(acc_str)
                            except ValueError:
                                # Skip invalid values
                                pass
                
                logger.info(
                    f"Loaded existing CSV: {len(rows)} training iterations, {len(self.all_feeds)} feeds"
                )
        except Exception as e:
            logger.warning(f"Error loading existing CSV file {self.csv_path}: {e}. Starting fresh.")
            self.all_feeds = []
            self.accuracy_data = {}
    
    def log_accuracy(self, training_iter: int, feed_name: str, accuracy: float):
        """
        Log accuracy for a feed at a specific training iteration.
        
        @arguments
          training_iter -- Training iteration number (1, 11, 21, etc.)
          feed_name -- Feed name (e.g., "binance BTC/USDT c 5m")
          accuracy -- Training accuracy (0.0-1.0)
        """
        # Add feed to list if new
        if feed_name not in self.all_feeds:
            self.all_feeds.append(feed_name)
            logger.info(f"New feed added to accuracy logger: {feed_name}")
        
        # Store accuracy
        if training_iter not in self.accuracy_data:
            self.accuracy_data[training_iter] = {}
        
        self.accuracy_data[training_iter][feed_name] = accuracy
        
        logger.debug(
            f"Logged accuracy for feed {feed_name} at training_iter {training_iter}: {accuracy:.4f}"
        )
        
        # Write to CSV immediately (append mode for efficiency)
        self._write_csv()
    
    def _write_csv(self):
        """Write all accuracy data to CSV file."""
        try:
            # Get all training iterations (sorted)
            all_training_iters = sorted(self.accuracy_data.keys())
            
            # Prepare header
            header = ["training_iter"] + self.all_feeds
            
            # Write CSV
            with open(self.csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=header)
                writer.writeheader()
                
                # Write each training iteration
                for training_iter in all_training_iters:
                    row = {"training_iter": training_iter}
                    for feed in self.all_feeds:
                        accuracy = self.accuracy_data[training_iter].get(feed, "")
                        row[feed] = f"{accuracy:.6f}" if accuracy != "" else ""
                    writer.writerow(row)
            
            logger.debug(f"Updated CSV file: {self.csv_path}")
        except Exception as e:
            logger.error(f"Error writing CSV file {self.csv_path}: {e}", exc_info=True)
    
    def get_accuracy(self, training_iter: int, feed_name: str) -> Optional[float]:
        """
        Get accuracy for a feed at a specific training iteration.
        
        @arguments
          training_iter -- Training iteration number
          feed_name -- Feed name
          
        @return
          accuracy -- Accuracy value or None if not found
        """
        if training_iter in self.accuracy_data:
            return self.accuracy_data[training_iter].get(feed_name)
        return None
    
    def get_latest_accuracy(self, feed_name: str) -> Optional[float]:
        """
        Get the most recent accuracy for a feed.
        
        @arguments
          feed_name -- Feed name
          
        @return
          accuracy -- Most recent accuracy value or None if not found
        """
        if not self.accuracy_data:
            return None
        
        # Find latest training iteration that has this feed
        for training_iter in sorted(self.accuracy_data.keys(), reverse=True):
            if feed_name in self.accuracy_data[training_iter]:
                return self.accuracy_data[training_iter][feed_name]
        
        return None

