# Training Time Difference Fix - Mainnet vs Simulation

## Problem Analysis

### Current Situation:
- **Mainnet**: 13 minutes per training (20 feeds)
- **Simulation**: 23 minutes per training (20 feeds)
- **Difference**: ~77% slower in simulation

### Root Cause:
1. **Mainnet** (`predictoor_agent.py`): Uses **parallel training** with 3 workers
   - Trains 3 feeds simultaneously
   - Time: ~13 minutes for 20 feeds

2. **Simulation** (`cli_module.py`): Uses **sequential training** (one at a time)
   - Trains feeds one by one in a loop
   - Time: ~23 minutes for 20 feeds

### Code Evidence:

**Mainnet (Parallel):**
```python
# predictoor_agent.py lines 447-452
with ThreadPoolExecutor(max_workers=3) as executor:
    future_to_feed = {
        executor.submit(train_feed_wrapper, feed_data): feed_data 
        for feed_data in feed_data_list
    }
```

**Simulation (Sequential):**
```python
# cli_module.py lines 517-521
for feed_idx, engine in enumerate(sim_engines, 1):
    try:
        engine._train_one_iter(test_i, mergedohlcv_df)
    except Exception as e:
        logger.error(...)
```

## Solution: Add Parallel Training to Simulation

The simulation should match mainnet behavior:
1. Train ALL 20 feeds in parallel (3 workers)
2. Predict only active feeds (10 feeds normally, 20 at top of hour)

## Expected Results After Fix:

- **Simulation**: ~13 minutes per training (matching mainnet)
- **Speedup**: ~43% faster (23 min → 13 min)
- **Behavior**: Matches mainnet exactly

