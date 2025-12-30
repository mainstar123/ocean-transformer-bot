# Prediction Window Timing - Why `s_until_epoch_end = 300` is NOT Better

## Understanding the Prediction Window

### What the Bot Predicts For

The bot predicts for **epoch N+2** (2 epochs ahead), not the next epoch.

**Example for a 5-minute (300s) epoch:**
```
Epoch N:     [0s] ────────────────────────────── [300s]
Epoch N+1:   [300s] ────────────────────────────── [600s]
Epoch N+2:   [600s] ────────────────────────────── [900s]  ← Bot predicts for THIS
```

### How `s_until_epoch_end` Works

**Entry Check (line 275):**
```python
in_prediction_window = self.min_epoch_s_left <= self.epoch_s_thr
```

Where:
- `min_epoch_s_left` = seconds left in **CURRENT epoch** (epoch N)
- `epoch_s_thr` = `s_until_epoch_end` value

**What This Means:**

| `s_until_epoch_end` | When Window Opens | Time Left in Epoch N |
|---------------------|-------------------|----------------------|
| **60** (current) | When ≤ 60s left | 60s → 0s |
| **300** (your idea) | When ≤ 300s left | **300s → 0s (immediately!)** |

## Why `s_until_epoch_end = 300` is Problematic

### Problem 1: Too Early for Contract

If you set `s_until_epoch_end = 300`:
- ✅ Bot enters prediction window **immediately** at epoch start (300s left)
- ❌ Bot tries to predict for epoch N+2 when we're at the **start** of epoch N
- ❌ Contract might **reject** predictions submitted too early (600s before target epoch)
- ❌ Predictions might be invalidated or ignored by the contract

**Contract Constraint:**
- Predictions must be submitted within a reasonable time window before the target epoch
- Submitting 600 seconds (10 minutes) early is likely too early and will be rejected

### Problem 2: Validation Logic Mismatch

The validation check (line 204) uses:
```python
cur_epoch_s_left_at_start = next_slot - prediction_start_timestamp
```

Where `next_slot = (current_epoch + 1) * seconds_per_epoch` (start of epoch N+1).

**If `s_until_epoch_end = 300`:**
- At epoch N start: `cur_epoch_s_left_at_start = 300` (time until epoch N+1 starts)
- Validation passes: `300 <= 300 + 60` ✅
- But we're predicting for epoch N+2, which starts 600s later!
- The contract might reject because it's too early

### Problem 3: No Benefit

Setting it to 300 doesn't give you "300 seconds for prediction" because:
- The bot predicts for epoch N+2, not epoch N+1
- You still need to submit **before epoch N+2 starts**
- Starting earlier doesn't help - you're just submitting too early

## What Happens with Current Setting (`s_until_epoch_end = 60`)

### Timeline Example:

```
Epoch N Timeline (300 seconds):
├─ 300-60s:  Waiting (bot monitors, does nothing)
├─ 60s:      ✅ PREDICTION WINDOW OPENS
│            ├─ Load OHLCV data (~1 minute)
│            ├─ Calculate stakes for 10 feeds (~3 minutes)
│            └─ Submit transaction (~10 seconds)
└─ 0s:       Epoch N ends, Epoch N+1 starts
```

**Problem:** Calculation takes ~4 minutes, but we only have 60 seconds left!
- Solution: The validation logic accounts for this by checking the **start time**, not current time

## Recommended Values

### Option 1: Keep `s_until_epoch_end = 60` (Current - Recommended)
- ✅ Predictions submitted close to when needed
- ✅ Less likely to be rejected by contract
- ✅ Validation logic handles calculation time
- ⚠️ Need to ensure validation uses start time (already fixed)

### Option 2: Increase to `s_until_epoch_end = 180-240`
- ✅ Gives more buffer for calculation time
- ✅ Still not too early for contract
- ⚠️ Might submit predictions earlier than necessary

### Option 3: `s_until_epoch_end = 300` (NOT Recommended)
- ❌ Too early - contract will likely reject
- ❌ No benefit - doesn't give you more time
- ❌ Predictions might be invalidated

## Summary

**Your Question:** "If `s_until_epoch_end = 300`, predictions happen when 0-300s, so the window is 5m. Is that better?"

**Answer:** ❌ **NO, it's NOT better!**

**Why:**
1. The bot predicts for **epoch N+2** (2 epochs ahead), not epoch N+1
2. Setting it to 300 means predictions start **immediately** at epoch start
3. This is **too early** - the contract will likely **reject** predictions submitted 600 seconds before the target epoch
4. You don't get "300 seconds for prediction" - you just submit too early

**Best Practice:**
- Keep `s_until_epoch_end = 60` (current setting)
- The validation logic already handles calculation time by checking the **start time**
- This ensures predictions are submitted at the right time, not too early or too late

## Contract Rejection Risk

**If you set `s_until_epoch_end = 300`:**
- High risk of contract rejection
- Predictions submitted 600 seconds before target epoch
- Contract might ignore or invalidate early submissions
- You'll see "transaction failed" or "prediction rejected" errors

**If you keep `s_until_epoch_end = 60`:**
- Low risk of contract rejection
- Predictions submitted close to when needed
- Contract accepts submissions within valid window
- Validation logic ensures submissions are valid even if calculation takes time

