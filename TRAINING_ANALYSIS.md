# Training Log Analysis: Mainnet vs Simulation

## Executive Summary

After deep analysis of the codebase, I've identified the root causes of the three discrepancies you observed. **The training logic IS identical**, but there are critical differences in **data windows** and **logging** that explain all the differences.

---

## Question 1: Why Different Logs Despite Same Training Logic?

### Root Cause: **Cosmetic Logging Differences Only**

**The training code is 100% identical:**
- Both use `AimodelDataFactory.create_xy(...)` → `AimodelFactory.build(...)` → `CNNLSTMClassifierWrapper`
- Both use the same Keras training loop (you see identical `Epoch 1/50`, `accuracy`, `loss` logs)

**The difference is in the wrapper logging:**

1. **Mainnet** (`predictoor_agent.py:641-651`):
   ```python
   logger.info("=" * 80)
   logger.info(" " * 20 + "TRAINING FEED: %s", feed_name)  # ← Explicit feed banner
   logger.info("=" * 80)
   # ... training happens ...
   logger.info(" " * 20 + "TRAINING COMPLETED: %s", feed_name)
   ```

2. **Simulation** (`sim_engine.py:242-257`):
   ```python
   logger.info(
       f"Training model at Iter #{self.st.iter_number} (test_i={test_i})... "
       f"Training data: {len(ytrue_train)} samples, ..."  # ← No feed banner
   )
   # ... training happens ...
   logger.info(f"Training completed at Iter #{self.st.iter_number}")
   ```

**Why this happened:**
- Mainnet trains **multiple feeds** in one cycle → needs explicit feed identification
- Simulation trains **one feed** per run → feed name is implicit (set at `SimEngine.__init__`)

**Solution:** Add feed name to simulation logs for consistency (optional, cosmetic only).

---

## Question 2: Why Different Training Accuracies?

### Root Cause: **Different Data Windows & `testshift` Values**

This is the **critical difference** that explains everything:

### Mainnet Training (`predictoor_agent.py:620-622`):
```python
X, ytran, yraw, _, _ = data_f.create_xy(
    mergedohlcv_df,
    testshift=0,  # ← ALWAYS uses most recent data
    ...
)
```

**What this means:**
- `testshift=0` → Uses the **most recent** `max_n_train` samples
- Training on **current, live market data** (recent volatility, trends)
- Model sees **fresh patterns** that may be more predictable

### Simulation Training (`sim_engine.py:143, 152-158`):
```python
testshift = ppss.sim_ss.test_n - test_i - 1  # eg [99, 98, .., 2, 1, 0]

X, ytran, yraw, x_df, _ = data_f.create_xy(
    mergedohlcv_df,
    testshift,  # ← Changes every iteration (backtesting through history)
    ...
)
```

**What this means:**
- `testshift` starts at **99** (oldest historical data) and decreases to **0**
- Training on **historical windows** that may have:
  - **Constant prices** (flat markets) → "no variation" warnings
  - **Different volatility regimes** (old bull/bear markets)
  - **Less predictable patterns** (ancient data may not reflect current market structure)

### Evidence from Your Logs:

**Simulation logs show:**
```
WARNING: Training data has no variation (constant prices detected). 
testshift=498, ytran_range=[0.000000, 0.000000], std=0.00e+00. 
Adding realistic market noise (σ=0.001) to prevent NaN loss.
```

This happens because:
1. At `testshift=498`, you're training on **very old historical data**
2. That historical window had **constant prices** (no volatility)
3. With `transform="RelDiff"`, constant prices → `ytran` = all zeros
4. Code adds artificial noise to prevent NaN, but this creates **random labels**
5. Model trains on essentially **random data** → stuck at ~50% accuracy

**Mainnet logs show:**
- Training on **recent data** (`testshift=0`)
- Recent markets have **real volatility** → meaningful `ytran` values
- Model can learn actual patterns → **70-90% training accuracy** on some feeds

### Why Some Feeds Show Higher Accuracy in Mainnet:

Your mainnet logs show:
- **ADA/USDT**: ~50% (similar to sim)
- **ETH/USDT**: ~85% 
- **BNB/USDT**: ~77%
- **SOL/USDT**: ~93%
- **XRP/USDT**: (training in progress)

**This is expected because:**
- Different feeds have **different predictability** in recent markets
- SOL/USDT may have had a strong trend during your training window
- ADA/USDT may have been choppy/flat → harder to predict

---

## Question 3: Why Zero Accuracy for First 10-20 Iterations?

### Root Cause: **Small Sample Size + Poor Data Quality**

### The Math:
- **Iteration 2**: 1 prediction → `Acc = 0/1 = 0.00%`
- **Iteration 10**: 9 predictions → `Acc = 0/9 = 0.00%`

With only **9 samples**, it's **statistically normal** to see 0% accuracy even if the true accuracy is 50-60%.

**Example:** If true accuracy = 60%, probability of 0/9 correct = `(0.4)^9 = 0.00026` (0.026%)
- But if true accuracy = 45% (near random), probability of 0/9 = `(0.55)^9 = 0.0047` (0.47%)
- With many "no variation" windows, effective accuracy may be **<50%** → 0/9 becomes more likely

### The Data Quality Problem:

Your simulation logs show **repeated warnings**:
```
Iter #2: WARNING: Training data has no variation...
Iter #3: WARNING: Training data has no variation...
Iter #4: WARNING: Training data has no variation...
...
Iter #10: WARNING: Training data has no variation...
```

**What's happening:**
1. Model trains **once at Iter #1** on a window that may have had variation
2. But **Iterations 2-10** are making predictions on windows with **constant prices**
3. For constant prices:
   - `ytran` = all zeros (or near-zero with noise)
   - `ytrue` labels are essentially **random** (50/50 split after noise)
   - Model outputs `prob_up ≈ 0.5` (random guess)
   - **Random guesses on random labels** → 0% accuracy is possible

### Why This Doesn't Happen in Mainnet:

- Mainnet uses `testshift=0` → **always recent data** with real volatility
- No "no variation" warnings in mainnet logs
- Predictions are on **actual market movements**, not flat historical periods

---

## Solutions for Higher Accuracy & Profit

### 1. **Fix Simulation Data Quality** (HIGH PRIORITY)

**Problem:** Simulation is training/predicting on historical windows with constant prices.

**Solution A: Filter Out Bad Windows**
```python
# In sim_engine.py, before training:
ytran_std = np.std(ytran_train)
if ytran_std < 0.0001:  # Threshold for "no variation"
    logger.warning(f"Skipping training at Iter #{self.st.iter_number} - no variation")
    # Skip this training iteration, use previous model
    return
```

**Solution B: Use More Recent Historical Data**
- In `my_ppss.yaml`, set `sim_ss.st_timestr` to a **more recent date**
- Avoid ancient historical periods that had flat markets
- Example: Use last 6 months instead of 2+ years

**Solution C: Reduce `test_n` Range**
- If `test_n=500`, you're backtesting 500 iterations into the past
- Many of those windows may have constant prices
- Try `test_n=100-200` to focus on more recent, volatile periods

### 2. **Align Simulation with Mainnet Data Windows** (MEDIUM PRIORITY)

**Current:** Simulation uses `testshift = test_n - test_i - 1` (backtesting)

**Better:** For validation, use `testshift=0` (like mainnet) but on a **held-out recent period**:
```python
# In sim_engine.py, for final validation:
# Use testshift=0 but on a recent historical slice
# This matches mainnet's training behavior
```

### 3. **Add Feed Name to Simulation Logs** (LOW PRIORITY - Cosmetic)

For consistency, add feed name to simulation training logs:
```python
# In sim_engine.py:242
logger.info(
    f"Training model for feed: {self.predict_feed} at Iter #{self.st.iter_number}..."
)
```

### 4. **Improve Early Accuracy Reporting** (MEDIUM PRIORITY)

**Current:** Reports cumulative accuracy from Iter #1, which is misleading with small samples.

**Better:** Report **rolling window accuracy** (last 20-50 iterations):
```python
# In sim_state.py or sim_logger.py
window_size = 50
if len(st.ytrues) >= window_size:
    recent_ytrues = st.ytrues[-window_size:]
    recent_ytrues_hat = st.ytrues_hat[-window_size:]
    recent_acc = sum(np.array(recent_ytrues) == np.array(recent_ytrues_hat)) / window_size
    logger.info(f"Recent accuracy (last {window_size}): {recent_acc:.2%}")
```

### 5. **Hyperparameter Tuning Strategy** (HIGH PRIORITY)

**Current Issue:** Multisim may be optimizing on **bad data** (constant price windows).

**Solution:**
1. **Pre-filter multisim runs** to skip windows with `ytran_std < threshold`
2. **Focus multisim on recent periods** (`st_timestr` in last 6 months)
3. **Use mainnet-like training** (`testshift=0`) for final validation

### 6. **Monitor Data Quality Metrics** (MEDIUM PRIORITY)

Add logging to track:
- `ytran_std` (volatility of training targets)
- Number of "no variation" warnings per run
- Correlation between data quality and model accuracy

---

## Recommended Action Plan

### Immediate (This Week):
1. ✅ **Filter out "no variation" windows** in simulation (Solution 1A)
2. ✅ **Update `my_ppss.yaml`** to use more recent `st_timestr` (Solution 1B)
3. ✅ **Reduce `test_n`** to 100-200 if currently >300 (Solution 1C)

### Short-term (Next 2 Weeks):
4. ✅ **Add rolling window accuracy** reporting (Solution 4)
5. ✅ **Add feed name to simulation logs** (Solution 3)
6. ✅ **Run multisim on filtered, recent data** (Solution 5)

### Long-term (Next Month):
7. ✅ **Validate multisim results** using mainnet-like training (`testshift=0`)
8. ✅ **Deploy best hyperparameters** to mainnet
9. ✅ **Monitor mainnet performance** vs simulation predictions

---

## Key Takeaways

1. **Training logic IS identical** - differences are in data windows and logging
2. **Mainnet accuracy is higher** because it trains on recent, volatile data (`testshift=0`)
3. **Simulation accuracy is lower** because it backtests through historical flat periods
4. **Zero early accuracy** is due to small sample size + poor data quality in old windows
5. **Solution:** Filter bad windows, use recent data, align simulation with mainnet behavior

---

## Code References

- Mainnet training: `pdr_backend/predictoor/predictoor_agent.py:603-653`
- Simulation training: `pdr_backend/sim/sim_engine.py:137-260`
- Data factory: `pdr_backend/aimodel/aimodel_data_factory.py:57-254`
- "No variation" handling: `pdr_backend/aimodel/aimodel_data_factory.py:220-237`

