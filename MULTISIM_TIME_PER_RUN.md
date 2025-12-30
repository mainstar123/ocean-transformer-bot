# Multisim Time Per Run (Per CSV Row)

## Current Settings Analysis

Based on your `my_ppss.yaml` configuration:

### Configuration:
- **test_n**: 50 iterations per run
- **Training frequency**: Every 8 iterations (`train_every_n_epochs=8`)
- **Number of 5m feeds tested**: 10 feeds (BTC, ETH, BNB, XRP, ADA, DOGE, SOL, LTC, TRX, DOT)
- **Parallel workers**: 3 (default, configurable via `MULTISIM_PARALLEL_WORKERS` env var)
- **Multisim filters**: Only 5m feeds (excludes 1h feeds for speed)

## Time Breakdown Per Run

### Training Time:
- **Training cycles**: 7 cycles per run
  - Initial training at iteration 1
  - Retraining at iterations: 9, 17, 25, 33, 41, 49
  - Formula: `(test_n - 1) // train_every_n_epochs + 1 = 7 cycles`

- **Time per training cycle** (parallel, 3 workers):
  - 10 feeds ÷ 3 workers = ~3.33 batches
  - ~2 minutes per feed × 3.33 batches = **~6.7 minutes per cycle**

- **Total training time**:
  - 7 cycles × 6.7 minutes = **~47 minutes**

### Prediction Time:
- 50 iterations × 10 feeds = 500 predictions
- Predictions are very fast (< 0.1 seconds each)
- **Total: ~0.5 minutes**

### CSV Writing:
- < 1 second (negligible)

## **TOTAL TIME PER RUN (PER CSV ROW): ~47-50 minutes**

**Approximately 0.8 hours per run**

## Estimated Times for Your CSV

Looking at `multisim_metrics_1764268299381.csv`:
- **10 runs completed** (runs 0-9)
- **Estimated time**: 10 × 47 minutes = **~7.8 hours** (assuming continuous execution)

## Time Estimates for Future Runs

| Runs | Time | 
|------|------|
| 10 runs | ~7.9 hours (~0.3 days) |
| 50 runs | ~39.3 hours (~1.6 days) |
| 100 runs | ~78.6 hours (~3.3 days) |
| 500 runs | ~393 hours (~16.4 days) |
| 1000 runs | ~786 hours (~32.8 days) |

## Factors Affecting Actual Time

**Variables that impact training time:**
1. **max_n_train**: More training data = longer training
   - Current sweep: 4000, 5000, 6000, 7000
   - Higher values add ~10-20% more time per cycle

2. **autoregressive_n**: Longer sequences = longer training
   - Current sweep: 200, 220, 240, 250
   - Higher values add ~5-10% more time per cycle

3. **Number of epochs**: More epochs = longer training
   - Current: 50 epochs per training
   - Fixed in current sweep

4. **Hardware**:
   - **GPU (RTX 3090/4090)**: ~2 minutes per feed (current estimate)
   - **CPU**: Could be 3-5x slower

5. **System load**: Other processes can slow down training

## Optimization Tips

1. **Increase parallel workers** (if you have more GPU memory):
   ```bash
   export MULTISIM_PARALLEL_WORKERS=4  # If you have enough VRAM
   ```
   - 4 workers: ~6.0 minutes per cycle → **~42 minutes per run**

2. **Reduce test_n** (for faster sweeps):
   - Current: 50 iterations
   - Faster option: 30 iterations → ~28 minutes per run
   - Trade-off: Less statistical confidence in results

3. **Filter hyperparameters** (reduce sweep space):
   - Current sweep has many combinations
   - Focus on most important parameters first

## Actual Timing with Timestamp Column

Now that we've added the **timestamp column** to the CSV, you can:
1. Calculate actual time between runs by comparing timestamps
2. Track performance improvements over time
3. Identify if certain hyperparameters cause slower/faster runs

**To check actual time from your CSV:**
- Run 0 timestamp vs Run 1 timestamp = actual time for Run 0
- Average time across all runs = more accurate estimate

## Summary

**Current estimate: ~47-50 minutes per CSV row**

This is based on:
- ✅ Parallel training (3 workers)
- ✅ 10 5m feeds tested
- ✅ 7 training cycles per run
- ✅ 50 iterations per run

The actual time may vary ±20% based on hardware, hyperparameters, and system load.

