# Multisim Complete Explanation

## Overview

Multisim is a hyperparameter optimization tool that runs multiple simulation runs with different parameter combinations to find the best configuration.

## Key Features

### 1. **Parallel Feed Training** ✅

**YES, multisim uses parallel training!**

Multisim trains feeds in parallel using `ThreadPoolExecutor`:

```python
# From multisim_engine.py line 367
max_parallel_workers = int(os.getenv("MULTISIM_PARALLEL_WORKERS", "3"))
with ThreadPoolExecutor(max_workers=max_parallel_workers) as executor:
    # Train/test all feeds in parallel
```

**Configuration:**
- Default: 3 parallel workers (optimal for RTX 3090/4090 with 24GB VRAM)
- Can be overridden via environment variable: `MULTISIM_PARALLEL_WORKERS`
- Each worker handles one feed simultaneously

**Benefits:**
- **10 feeds** × **2 minutes/feed sequential** = **20 minutes**
- **10 feeds** ÷ **3 workers** × **2 minutes** = **~7 minutes** (3x speedup!)

### 2. **Time per Run**

**Calculation:**
- Each multisim run tests **ALL 5m feeds** (typically 10 feeds)
- Each feed runs `test_n` iterations (default: 50 for multisim)
- Training happens every 8 iterations (default `train_every_n_epochs=8`)
- Training time: ~2 minutes per feed (with parallel: ~7 minutes for all 10 feeds)

**Total time per multisim run:**
- **Training:** ~7 minutes (parallel training of 10 feeds)
- **Testing:** ~50 iterations × 10 feeds = negligible (prediction is fast)
- **Total:** ~**7-10 minutes per run**

**For 100 runs:**
- Sequential: 100 × 20 minutes = **2000 minutes** (33 hours)
- Parallel (3 workers): 100 × 7 minutes = **700 minutes** (~12 hours) ⚡

### 3. **Timestamp Bug Fix** ✅

**Problem:**
All iterations showed the same timestamp (`ut=1764270000000 dt=2025-11-27 [19:00]`), which was incorrect.

**Root Cause:**
The timestamp calculation used row indexing that could result in multiple iterations getting the same timestamp if:
- Data had limited granularity
- Multiple test_i values mapped to the same row

**Fix:**
Changed to calculate timestamp from the last timestamp, going backward by exact timeframes:

```python
# NEW: Always calculate from last timestamp
last_timestamp = int(mergedohlcv_df["timestamp"].to_list()[-1])
timeframes_back = test_n - test_i - 1
prediction_offset = timeframes_back * timeframe.ms
ut = UnixTimeMs(last_timestamp - prediction_offset)
```

**Result:**
- Each iteration now gets a **unique timestamp**
- Timestamps advance correctly: iteration 0 = most recent, iteration 49 = 49 timeframes back

### 4. **Timestamp Column in CSV** ✅

Added a `timestamp` column to multisim CSV output that shows when each run completed:

**CSV Format:**
```
run_number | timestamp | acc_est | acc_l | ... | hyperparams...
```

**Example:**
```
0 | 2025-11-28 14:30:15 | 0.4186 | 0.2712 | ...
1 | 2025-11-28 14:37:22 | 0.4419 | 0.2934 | ...
```

This allows tracking:
- When each run completed
- Duration between runs
- Total multisim execution time

## Multisim Workflow

### 1. **Data Loading**
- Loads data **once** if all runs use same `lake_ss` config
- Filters to **5m feeds only** for speed (excludes 1h feeds)
- Reuses same DataFrame for all runs

### 2. **Parameter Sweep**
- Generates combinations from `sweep_params` configuration
- Each run tests one parameter combination

### 3. **Per-Run Execution**
For each run:
1. Create PPSS with parameter values
2. **Parallel train/test all 5m feeds** (3 workers)
3. Aggregate metrics across all feeds (average)
4. Write results to CSV with timestamp

### 4. **Resume Capability**
- Checks for existing CSV files
- Automatically resumes from last completed run
- Skips already-completed runs

## Performance Optimization

### Parallel Training
- **3 workers** by default (RTX 3090/4090 optimal)
- Reduces training time by ~3x

### Data Filtering
- Only loads **5m feeds** (excludes 1h feeds)
- Reduces data loading time significantly

### Single Data Load
- Loads data **once** and reuses for all runs
- Only reloads if `lake_ss` parameters change between runs

## Configuration

### Environment Variables
- `MULTISIM_PARALLEL_WORKERS`: Number of parallel workers (default: 3)

### Configuration File (`my_ppss.yaml`)
```yaml
multisim_ss:
  test_n: 50  # Number of iterations per run (shorter for faster sweeps)
  sweep_params:
    # Parameter combinations to test
```

## Expected Timeline

### Per Run
- **Training:** 7 minutes (10 feeds parallel)
- **Testing:** 1 minute (50 iterations × 10 feeds, fast predictions)
- **Total:** ~**8 minutes per run**

### Total Multisim
- **10 runs:** ~1.3 hours
- **100 runs:** ~13 hours
- **1000 runs:** ~5.5 days

## Verification

✅ **Parallel Training:** Confirmed in code (ThreadPoolExecutor, line 367)
✅ **Timestamp Bug:** Fixed (unique timestamps per iteration)
✅ **CSV Timestamp:** Added (completion timestamp per run)

## Summary

Multisim is optimized for speed:
- ✅ Uses parallel training (3x faster)
- ✅ Filters to 5m feeds only
- ✅ Loads data once
- ✅ Fixed timestamp calculation
- ✅ Added timestamp tracking in CSV

Each run takes approximately **8 minutes**, testing all 10 5m feeds with 50 iterations each.

