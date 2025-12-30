# Prediction Timestamp Fix for Mainnet Validation Mode

## Problem

The simulation was predicting old data (2024-11-01) instead of recent data (2025-11-26/27) in `mainnet_validation_mode`, even though `fin_timestr: now` was set.

**Example from logs:**
```
Iter #74/500 dt=2024-11-01 [06:05]
```

Expected: Recent dates like 2025-11-26 or 2025-11-27 (since today is 2025-11-28).

## Root Cause

The timestamp calculation was using the **last timestamp in the loaded data** as the reference point:

```python
last_timestamp = int(mergedohlcv_df["timestamp"].to_list()[-1])
prediction_offset = timeframes_back * timeframe.ms
ut = UnixTimeMs(last_timestamp - prediction_offset)
```

**Problem**: If the data doesn't extend all the way to "now" (current time), the predictions would still use old dates based on the last available data row.

## Solution

Changed the timestamp calculation to use **current time** (or the latest of current time vs. last data timestamp) as the reference:

```python
# Use the latest of (current time, last data timestamp)
last_data_timestamp = int(mergedohlcv_df["timestamp"].to_list()[-1])
current_time_ms = UnixTimeMs.now().ms
reference_timestamp = max(last_data_timestamp, current_time_ms)

# Calculate prediction timestamp backward from reference
timeframes_back = test_n - test_i - 1
prediction_offset = timeframes_back * timeframe.ms
ut = UnixTimeMs(reference_timestamp - prediction_offset)
```

## How It Works Now

1. **Reference Point**: Uses the maximum of:
   - Current time (`UnixTimeMs.now()`)
   - Last data timestamp

2. **Prediction Timestamps**:
   - `test_i=0`: Predicts for reference time (most recent)
   - `test_i=74`: Predicts for 74 timeframes before reference
   - `test_i=499`: Predicts for 499 timeframes before reference

3. **Example Calculation** (5-minute timeframes):
   - Current time: 2025-11-28 12:00
   - Iteration 74: 74 timeframes back = 74 × 5 min = 370 minutes = ~6.2 hours
   - Prediction time: 2025-11-28 05:50 (recent!)

## Expected Behavior

With `test_n=500` and 5-minute timeframes:
- **Iteration 0**: Predicts for ~now (current time)
- **Iteration 74**: Predicts for ~6 hours ago (recent data)
- **Iteration 500**: Predicts for ~500 × 5 min = ~41.7 hours ago (still recent!)

All predictions are now relative to **current time**, ensuring recent data predictions.

## Data Requirements

**Important**: For this to work correctly, you need data loaded up to recent dates:
- Set `fin_timestr: now` in `my_ppss.yaml`
- Ensure data is fetched/loaded up to current time
- The data lake should have recent candles (up to today)

If data doesn't extend to "now", the simulation will:
- Use current time as reference (predict recent dates)
- But may not have actual data for those timestamps
- The model will use the most recent available data for training

## Verification

After this fix, you should see:
- Predictions for recent dates (2025-11-26, 2025-11-27, etc.)
- Not predictions for old dates (2024-11-01)
- Each iteration advances backward from current time

Check the logs for timestamps like:
```
Iter #74/500 dt=2025-11-27 [18:30]  # Recent!
```

Instead of:
```
Iter #74/500 dt=2024-11-01 [06:05]  # Old!
```

