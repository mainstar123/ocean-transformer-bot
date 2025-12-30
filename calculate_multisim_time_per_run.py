#!/usr/bin/env python3
"""
Calculate time per multisim run (per CSV row) based on current settings.
"""

def calculate_time_per_run():
    # Current multisim settings
    test_n = 50  # Number of iterations per run (from my_ppss.yaml)
    train_every_n_epochs = 8  # Training frequency (default, check actual config)
    
    # Number of feeds being tested
    # Multisim filters to 5m feeds only (from multisim_engine.py line 276)
    num_feeds_5m = 10  # 10 5m feeds: BTC, ETH, BNB, XRP, ADA, DOGE, SOL, LTC, TRX, DOT
    
    # Parallel training configuration
    max_parallel_workers = 3  # Default (from multisim_engine.py line 293)
    
    # Training time estimates (based on typical CNN-LSTM training)
    # These are estimates - actual times may vary based on:
    # - GPU/CPU performance
    # - max_n_train value (more data = longer training)
    # - autoregressive_n value (longer sequences = longer training)
    # - Number of epochs
    training_time_per_feed_minutes = 2.0  # Average time to train one feed (~2 minutes)
    
    # Calculate number of training cycles
    # Training happens at iterations: 1, 9, 17, 25, 33, 41, 49 (when iter % train_every == 1)
    # Or: iterations where (iter_number - 1) % train_every_n_epochs == 0
    num_training_cycles = (test_n - 1) // train_every_n_epochs + 1  # +1 for initial training
    print(f"Training cycles per run: {num_training_cycles}")
    print(f"  - Initial training at iteration 1")
    print(f"  - Retraining every {train_every_n_epochs} iterations")
    print(f"  - Total: {num_training_cycles} training cycles\n")
    
    # Calculate training time
    # Sequential training time (without parallel)
    total_training_time_sequential = num_training_cycles * num_feeds_5m * training_time_per_feed_minutes
    
    # Parallel training time (with 3 workers)
    # Time per training cycle = (num_feeds / workers) * time_per_feed
    time_per_training_cycle_parallel = (num_feeds_5m / max_parallel_workers) * training_time_per_feed_minutes
    total_training_time_parallel = num_training_cycles * time_per_training_cycle_parallel
    
    # Prediction time (negligible - predictions are very fast, < 1 second per iteration)
    # 50 iterations × 10 feeds = 500 predictions, but predictions are instant
    prediction_time_minutes = 0.5  # ~0.5 minutes total for all predictions
    
    # CSV writing time (negligible)
    csv_time_seconds = 1
    
    # Total time per run
    total_time_per_run = total_training_time_parallel + prediction_time_minutes
    
    print("=" * 70)
    print("MULTISIM TIME CALCULATION PER RUN (PER CSV ROW)")
    print("=" * 70)
    print(f"\nConfiguration:")
    print(f"  - Iterations per run (test_n): {test_n}")
    print(f"  - Training frequency: Every {train_every_n_epochs} iterations")
    print(f"  - Number of 5m feeds tested: {num_feeds_5m}")
    print(f"  - Parallel workers: {max_parallel_workers}")
    print(f"  - Training time per feed: ~{training_time_per_feed_minutes} minutes")
    
    print(f"\nTraining Time Breakdown:")
    print(f"  - Training cycles per run: {num_training_cycles}")
    print(f"  - Sequential training time: {total_training_time_sequential:.1f} minutes")
    print(f"  - Parallel training time (3 workers): {total_training_time_parallel:.1f} minutes")
    print(f"    - Per cycle: {time_per_training_cycle_parallel:.1f} minutes")
    
    print(f"\nOther Operations:")
    print(f"  - Prediction time: ~{prediction_time_minutes} minutes")
    print(f"  - CSV writing: < {csv_time_seconds} second")
    
    print(f"\n{'=' * 70}")
    print(f"TOTAL TIME PER RUN (PER CSV ROW): ~{total_time_per_run:.1f} minutes")
    print(f"                                    ~{total_time_per_run / 60:.2f} hours")
    print(f"{'=' * 70}\n")
    
    # Calculate for multiple runs
    print("Time Estimates for Multiple Runs:")
    for num_runs in [10, 50, 100, 500, 1000]:
        total_time = num_runs * total_time_per_run
        print(f"  - {num_runs} runs: ~{total_time:.1f} minutes (~{total_time / 60:.1f} hours, ~{total_time / 60 / 24:.1f} days)")
    
    print(f"\n{'=' * 70}")
    print("NOTE: Actual times may vary based on:")
    print("  - Hardware performance (GPU vs CPU)")
    print("  - max_n_train value (more data = longer training)")
    print("  - autoregressive_n value (longer sequences = longer training)")
    print("  - Number of epochs per training")
    print("  - System load and other processes")
    print(f"{'=' * 70}\n")

if __name__ == "__main__":
    calculate_time_per_run()

