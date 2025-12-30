# Prediction Date Explanation - How mainnet_validation_mode Works

## 🎯 Key Question

**If I set `st_timestr: "2025-05-15"`, where does the simulation START predicting?**

## ✅ Answer: It Predicts the MOST RECENT Data!

### How It Works:

1. **Data Loading:**
   - Loads data from `st_timestr: "2025-05-15"` to `fin_timestr: "now"` (2025-11-28)
   - Creates `mergedohlcv_df` with ALL data in this range

2. **Prediction Order (mainnet_validation_mode):**
   - Predicts from **MOST RECENT** data backwards
   - Iteration 0: Predicts for the **500th row from the end** (older)
   - Iteration 499: Predicts for the **last row** (most recent)

3. **The Logic:**
   ```python
   rows_to_exclude = test_n - test_i
   # Iteration 0: exclude last 500 rows → predict for row at index (total - 500)
   # Iteration 499: exclude last 1 row → predict for row at index (total - 1) = LAST ROW
   ```

### Example Timeline:

```
Data loaded: 2025-05-15 → 2025-11-28 (6.6 months of data)

Prediction order (backwards from most recent):
Iter #500 → Predicts for: 2025-11-28 (MOST RECENT) ✅
Iter #499 → Predicts for: 2025-11-28 - 5min
Iter #498 → Predicts for: 2025-11-28 - 10min
...
Iter #2   → Predicts for: 2025-11-28 - (498 × 5min)
Iter #1   → Predicts for: 2025-11-28 - (499 × 5min) (OLDEST prediction)
```

## 📊 Visual Explanation

### Data Timeline:

```
st_timestr: 2025-05-15                           fin_timestr: 2025-11-28
     |                                                            |
     |<────────────────── Loaded Data ──────────────────────────>|
     |                                                            |
     |  [Training Data] [Lookback] [Predictions Backwards]      |
     |            |          |              |<─── test_n ───>|   |
     |            |          |              |                |   |
     |        4,000       220           500 iterations        |   |
     |      candles    candles    (most recent first)         |   |
     |                                                            |
```

### Prediction Order (mainnet_validation_mode):

```
Iteration    | Predicts For        | Uses Data Up To
-------------|---------------------|------------------
Iter #1      | 2025-11-28 - 2.1d   | All data before prediction
Iter #250    | 2025-11-28 - 1.05d  | All data before prediction
Iter #500    | 2025-11-28 (NOW) ✅ | All data before prediction
```

**The simulation predicts from MOST RECENT backwards!**

## 🔍 Code Reference

From `sim_engine.py` lines 414-432:

```python
if ppss.sim_ss.mainnet_validation_mode:
    test_n = ppss.sim_ss.test_n
    rows_to_exclude = test_n - test_i
    
    # Get the timestamp from the row we're predicting for
    prediction_row_idx = len(mergedohlcv_df) - rows_to_exclude
    
    # Iteration 0: prediction_row_idx = total - 500 (older)
    # Iteration 499: prediction_row_idx = total - 1 (most recent)
    
    ut = UnixTimeMs(int(mergedohlcv_df["timestamp"][prediction_row_idx]))
```

**Key insight:** `rows_to_exclude` DECREASES as `test_i` INCREASES, so predictions move from older to newer!

## ✅ What This Means For You

### With `st_timestr: "2025-05-15"`:

**Data Range:**
- Start: 2025-05-15 (loaded for training data)
- End: 2025-11-28 (current time - most recent)

**Predictions:**
- ✅ Iter #1: Predicts for ~2025-11-26 (2 days ago)
- ✅ Iter #500: Predicts for 2025-11-28 (TODAY - most recent!)

**Training:**
- Uses data from 2025-05-15 up to each prediction point
- Always trains on historical data BEFORE the prediction

## 🎯 To Answer Your Question:

> "Does it predict from 2025-05-15 or from 500 candles ago (2 days ago: 11.26)?"

**Answer: It predicts the MOST RECENT data!**

- Iter #500 (last iteration): Predicts for **2025-11-28** (today)
- Iter #1 (first iteration): Predicts for **2025-11-26** (2 days ago)

The simulation starts predicting from **2 days ago** and goes forward to **today**.

## 📝 Summary

| Question | Answer |
|----------|--------|
| **Does it predict from st_timestr?** | ❌ No - it only uses st_timestr for loading data |
| **Does it predict most recent data?** | ✅ Yes - Iter #500 predicts for TODAY |
| **What date does it start predicting?** | ~2025-11-26 (500 iterations × 5min = 2.1 days ago) |
| **What date does it end predicting?** | 2025-11-28 (TODAY - most recent) |

**Bottom line:** With `st_timestr: "2025-05-15"`, you get:
- Training data from 2025-05-15 onwards
- Predictions from 2025-11-26 to 2025-11-28 (most recent data) ✅

This is EXACTLY what you want!

