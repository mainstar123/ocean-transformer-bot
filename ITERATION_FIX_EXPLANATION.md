# Iteration Number Fix - Explanation

## Problem Identified

After training completes, the bot should make **10 predictions** (one per epoch) before training again. However, the bot was only making **1 prediction** before starting training again.

### Root Cause

**`iter_number` was incrementing on EVERY `take_step()` call**, not just when predictions were submitted.

- `take_step()` is called multiple times per epoch (block checks, payouts, waiting, etc.)
- Each call incremented `iter_number`
- This caused `iter_number` to increment too fast
- Example: If `take_step()` is called 5 times per epoch, `iter_number` would increment by 5 per epoch
- After 1 prediction, `iter_number` might already be 5, 6, 7... and quickly reach 11, triggering training again

### Example Timeline (Before Fix)

```
Training completes at iter=41
take_step() called → iter=42 (just waiting)
take_step() called → iter=43 (checking payout)
take_step() called → iter=44 (waiting)
take_step() called → iter=45 (prediction window opens)
  → Predict once → iter=45 (already incremented)
take_step() called → iter=46 (waiting)
take_step() called → iter=47 (checking payout)
...
take_step() called → iter=51 (training iteration detected!)
  → Start training again (only 1 prediction made!)
```

## Solution

**`iter_number` now increments ONLY when a prediction is submitted**, not on every `take_step()` call.

### Changes Made

1. **Removed increment at start of `take_step()`**
   - Before: `self.iter_number += 1` at line 272
   - After: Removed - only increments when entering prediction window

2. **Added increment when entering prediction window**
   - Before: No increment when predicting
   - After: `self.iter_number += 1` when we're about to submit a prediction (line 523)

3. **Fixed "next training" calculation**
   - Before: `((self.iter_number // train_every) * train_every) + 1` (incorrect)
   - After: `((self.iter_number - 1) // train_every + 1) * train_every + 1` (correct)
   - Example: iter=5, train_every=10 → next training = 11 ✅
   - Example: iter=11, train_every=10 → next training = 21 ✅

### Example Timeline (After Fix)

```
Training completes (iter=0, no predictions yet)
take_step() called → iter=0 (waiting, no increment)
take_step() called → iter=0 (checking payout, no increment)
take_step() called → iter=0 (waiting, no increment)
take_step() called → iter=0 (prediction window opens)
  → iter=1 → Predict once ✅
take_step() called → iter=1 (waiting, no increment)
take_step() called → iter=1 (checking payout, no increment)
take_step() called → iter=1 (prediction window opens)
  → iter=2 → Predict once ✅
...
take_step() called → iter=10 (prediction window opens)
  → iter=10 → Predict once ✅
take_step() called → iter=10 (waiting, no increment)
take_step() called → iter=10 (prediction window opens)
  → iter=11 → Predict once ✅
  → Training iteration detected: (11-1) % 10 == 0 → Train ✅
```

## Expected Behavior After Fix

1. **Training completes** (iter=0 initially, or iter=N after previous predictions)
2. **Bot waits for prediction window** (iter_number doesn't increment)
3. **Prediction window opens** → `iter_number` increments to N+1
4. **Bot predicts once** → `iter_number` = N+1
5. **Bot waits for next epoch** (iter_number doesn't increment)
6. **Prediction window opens again** → `iter_number` increments to N+2
7. **Bot predicts once** → `iter_number` = N+2
8. **Repeat steps 5-7 for 10 epochs** (iter_number = N+1, N+2, ..., N+10)
9. **After 10 predictions** → `iter_number` = N+11
10. **Training iteration detected** → `(N+11 - 1) % 10 == 0` → Train ✅

## Configuration Recommendations

### Current Settings (Optimal)

```yaml
predictoor_ss:
  bot_only:
    s_until_epoch_end: 60  # ✅ Good - gives enough time for calculation
    train_every_n_epochs: 10  # ✅ Good - train every 10 predictions
```

### Why `s_until_epoch_end = 60` is Correct

- **Calculation takes ~4 minutes** (1 min data loading + 3 min stake calculation)
- **Window opens at 60s left** → Calculation finishes ~3 minutes later
- **Validation logic accounts for this** by checking start time, not current time
- **Predictions are submitted successfully** even if calculation takes longer than 60s

### Why NOT `s_until_epoch_end = 300`

- Would open window immediately at epoch start
- Bot would try to predict too early (600s before target epoch)
- Contract would likely reject predictions submitted too early

## Summary

✅ **Fixed**: `iter_number` now increments only when predictions are submitted
✅ **Fixed**: "Next training" calculation is now correct
✅ **Result**: Bot will make 10 predictions after training before training again

The bot should now correctly:
1. Train at iterations 1, 11, 21, 31, etc.
2. Predict 10 times between each training cycle
3. Not skip predictions due to iteration number incrementing too fast

