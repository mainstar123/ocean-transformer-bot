# Final Simulation Fixes - Matching Mainnet Behavior

## Issues Fixed

### 1. ✅ False 100% Accuracy for First Predictions
**Problem:** Constant prices (`cur_close == next_close`) caused:
- `true_up = False` (next_close > cur_close = False)
- Model predicts `prob_up = 0.5` (random)
- `pred_up = False` (prob_up > 0.5 = False)
- **100% accuracy by chance!**

**Fix:** Skip entire iteration when constant prices detected (before accuracy calculation).

### 2. ✅ Training Accuracy Stuck at ~50%
**Problem:** Training on data with no variation (constant prices):
- `ytran_train_std = 0.0` (no variation)
- Code adds noise, but model learns random patterns
- Result: ~50% accuracy (random guessing)

**Fix:** Check `ytran_train_std` BEFORE training - skip entire iteration if below threshold.

### 3. ✅ Mainnet vs Simulation Mismatch
**Problem:** Simulation training on bad data while mainnet skips it naturally.

**Fix:** Both now skip iterations with bad data, ensuring consistent behavior.

## Changes Made

### 1. Early Data Quality Check (Before Training/Prediction)

**Location:** `pdr_backend/sim/sim_engine.py` (after line 207)

```python
# Check for "no variation" in TRAINING data BEFORE training/prediction
ytran_train_std = float(np.std(ytran_train)) if len(ytran_train) > 0 else 0.0
min_volatility_threshold = ppss.sim_ss.min_volatility_threshold

if ytran_train_std < min_volatility_threshold:
    logger.warning(f"Skipping Iter #{self.st.iter_number}...")
    return  # Skip entire iteration
```

**Effect:** Prevents training on bad data AND prevents predictions on bad data.

### 2. Constant Price Check (Before Accuracy Calculation)

**Location:** `pdr_backend/sim/sim_engine.py` (after prediction, before accuracy)

```python
price_diff = abs(next_close - cur_close)
if price_diff < 1e-10:
    logger.warning(f"Skipping Iter #{self.st.iter_number}...")
    return  # Skip entire iteration - don't calculate accuracy
```

**Effect:** Prevents false 100% accuracy from constant prices.

### 3. Removed Duplicate Check

**Location:** Removed duplicate check inside training block (line 315-324)

**Effect:** Cleaner code, single point of validation.

## Expected Results

### Before Fixes:
- ❌ 100% accuracy for first 10 iterations (false)
- ❌ Training accuracy ~50% (random)
- ❌ Many "no variation" warnings but still training/predicting
- ❌ Doesn't match mainnet

### After Fixes:
- ✅ Realistic accuracy (40-60% early, improving over time)
- ✅ Training accuracy 60-85% (on good data only)
- ✅ Bad iterations skipped entirely (no false accuracy)
- ✅ Matches mainnet behavior (only good data used)

## How It Works Now

### Flow for Each Iteration:

1. **Load Data** → Create X, ytran, yraw from OHLCV
2. **Split Data** → X_train, X_test, ytran_train
3. **Check Training Data Quality** → `ytran_train_std >= threshold?`
   - ❌ **NO** → Skip iteration (return early)
   - ✅ **YES** → Continue
4. **Train Model** (if needed) → Only on good data
5. **Make Prediction** → Using trained model
6. **Check Price Change** → `abs(next_close - cur_close) >= 1e-10?`
   - ❌ **NO** → Skip iteration (return early, no accuracy calculation)
   - ✅ **YES** → Continue
7. **Calculate Accuracy** → Only on valid predictions

### Key Difference from Before:

**Before:**
- Checked data quality AFTER training/prediction
- Still calculated accuracy on constant prices
- Used model prediction as "ground truth" → false 100%

**After:**
- Checks data quality BEFORE training/prediction
- Skips entire iteration if data is bad
- No accuracy calculation on constant prices
- Only trains/predicts on good data

## Configuration

Ensure `my_ppss.yaml` has:

```yaml
sim_ss:
  mainnet_validation_mode: True  # Match mainnet behavior
  min_volatility_threshold: 0.0001  # Filter bad windows (0.01%)
```

## Verification

After running simulation, check logs for:

1. **Mode confirmation:**
   ```
   SIMULATION MODE: MAINNET VALIDATION
   ```

2. **Skipped iterations:**
   ```
   Skipping Iter #X: Training data has no variation...
   Skipping Iter #X: Constant prices detected...
   ```

3. **Training accuracy:**
   - Should be 60-85% (not ~50%)
   - Should improve over epochs (like mainnet)

4. **Prediction accuracy:**
   - Should be realistic (40-60% early, improving)
   - Should NOT be 100% for first iterations

## Summary

The simulation now:
- ✅ Skips bad data iterations entirely
- ✅ Only trains on data with variation
- ✅ Only calculates accuracy on valid predictions
- ✅ Matches mainnet behavior and results

This ensures simulation results are predictive of mainnet performance.

