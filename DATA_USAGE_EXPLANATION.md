# Data Usage Explanation - Multisim

## ✅ GOOD NEWS: It's Working Correctly!

### **Each Iteration Uses DIFFERENT Data (Growing Window)**

Looking at the code in `sim_engine.py` line 205-207:

```python
rows_to_exclude = test_n - test_i
if rows_to_exclude > 0 and rows_to_exclude < len(mergedohlcv_df):
    historical_df = mergedohlcv_df[:-rows_to_exclude]
```

**Example with test_n=50:**

| Iteration | rows_to_exclude | Data Used | Explanation |
|-----------|----------------|-----------|-------------|
| Iter #0 | 50 | `mergedohlcv_df[:-50]` | All data EXCEPT last 50 rows |
| Iter #1 | 49 | `mergedohlcv_df[:-49]` | All data EXCEPT last 49 rows |
| Iter #2 | 48 | `mergedohlcv_df[:-48]` | All data EXCEPT last 48 rows |
| ... | ... | ... | ... |
| Iter #49 | 1 | `mergedohlcv_df[:-1]` | All data EXCEPT last 1 row |

**This is a GROWING WINDOW** - each iteration uses MORE historical data than the previous one. ✅

---

## 📊 How Data is Loaded

### **1. Data Loading (One-time at Start)**
- **When**: Once at the beginning of multisim
- **What**: Loads historical data from parquet files
- **Time**: 54 seconds
- **Reused**: For all 51,840 runs

### **2. Data Slicing (Per Iteration)**
- **When**: Before each prediction iteration
- **What**: Slices the loaded data differently for each iteration
- **Method**: Growing window (more data as iterations progress)
- **Time**: Instant (just array slicing)

---

## 🤔 Your Concerns - Addressed

### **Concern 1: "Same data for all 50 iterations"**
❌ **NOT TRUE** - Each iteration uses different data:
- Iter #0: Uses data up to row N-50
- Iter #1: Uses data up to row N-49 (1 more row than Iter #0)
- Iter #49: Uses data up to row N-1 (49 more rows than Iter #0)

**This is CORRECT behavior** - simulates real-world where you have more historical data as time progresses.

### **Concern 2: "Old data after 280 days"**
✅ **This is EXPECTED and CORRECT** for backtesting:

**Why it's correct:**
- All hyperparameter combinations are tested on the **SAME historical dataset**
- This ensures **fair comparison** between different hyperparameters
- If we reloaded data mid-experiment, we'd be comparing apples to oranges

**Example:**
```
Run 1 (Day 1): Tests hyperparams A, B, C on data from Nov 1 - Nov 27
Run 1000 (Day 10): Tests hyperparams X, Y, Z on data from Nov 1 - Nov 27
Run 51840 (Day 280): Tests hyperparams P, Q, R on data from Nov 1 - Nov 27
```

All runs use the same historical period, so results are comparable! ✅

---

## 🔍 Verification

Let me show you the exact code that proves each iteration uses different data:

**File**: `pdr_backend/sim/sim_engine.py`
**Lines**: 202-211

```python
if ppss.sim_ss.mainnet_validation_mode:
    test_n = ppss.sim_ss.test_n  # e.g., 50
    rows_to_exclude = test_n - test_i  # Changes per iteration!
    if rows_to_exclude > 0 and rows_to_exclude < len(mergedohlcv_df):
        historical_df = mergedohlcv_df[:-rows_to_exclude]  # Different slice!
    else:
        historical_df = mergedohlcv_df
    testshift = 0
    working_df = historical_df  # This is what's used for training/prediction
```

**Key Point**: `rows_to_exclude` changes with `test_i`, so `historical_df` is different for each iteration!

---

## 📈 What This Means

### **For One Run (50 iterations):**
1. Data loaded once at start
2. Iteration 0: Trains on data[:-50], predicts for row N-50
3. Iteration 1: Trains on data[:-49], predicts for row N-49
4. Iteration 2: Trains on data[:-48], predicts for row N-48
5. ... and so on

**Each iteration:**
- ✅ Uses MORE historical data (growing window)
- ✅ Predicts for a DIFFERENT time point
- ✅ Simulates real-world scenario where you accumulate more data over time

### **For All 51,840 Runs:**
- ✅ All runs use the SAME historical dataset (Nov 1 - Nov 27)
- ✅ This ensures fair comparison between hyperparameters
- ✅ Results are comparable across all runs

---

## ✅ Conclusion

**The system is working CORRECTLY:**

1. ✅ Each iteration uses **different data** (growing window)
2. ✅ All runs use **same historical dataset** (fair comparison)
3. ✅ Data being "old" after 280 days is **expected** for backtesting

**No fix needed!** The implementation is correct. 🎉

---

## 💡 If You Want Fresh Data During Multisim

If you really want to reload data periodically (NOT recommended for fair comparison), we could add:

```python
# Reload data every N runs
if run_i % 1000 == 0:
    mergedohlcv_df = OhlcvDataFactory(lake_ss).get_mergedohlcv_df()
```

**But this would:**
- ❌ Break fair comparison between runs
- ❌ Make results incomparable
- ❌ Defeat the purpose of hyperparameter optimization

**Recommendation**: Keep current implementation - it's correct! ✅

