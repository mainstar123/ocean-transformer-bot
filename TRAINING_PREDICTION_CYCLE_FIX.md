# Training-Prediction Cycle Fix - Complete Solution

## Problem Identified

After training completes, the bot should make **10 predictions** (one per epoch) before training again. However, the bot was only making **1-2 predictions** before starting training again.

### Root Cause

**`_training_just_completed` flag was being cleared too early** - after just one prediction instead of after 10 predictions.

**Timeline of the Bug:**
1. Training completes → `_training_just_completed = True` ✅
2. Bot waits for prediction window
3. Prediction window opens → `iter_number` increments to 1 → Predict ✅
4. After prediction → `_training_just_completed = False` ❌ (TOO EARLY!)
5. Bot returns from `take_step()`
6. Next `take_step()` is called
7. Bot checks: is iter=1 a training iteration? (1-1) % 10 == 0 → YES
8. Bot checks: `_training_just_completed`? NO (it was cleared)
9. Bot checks: `last_predicted_epoch` is set? YES
10. Bot starts training again ❌ (Only 1 prediction made!)

## Solution Implemented

### 1. Track Training Completion Iteration

Added `_last_training_iter` to track when training was completed:
```python
self._last_training_iter: Optional[int] = None  # Track iteration when training was last completed
```

### 2. Only Clear Flag After Enough Predictions

Changed the logic to only clear `_training_just_completed` after making `train_every` predictions:

```python
if self._training_just_completed:
    # Store the iteration when training was completed (1, 11, 21, etc.)
    if self._last_training_iter is None or self.iter_number <= self._last_training_iter:
        self._last_training_iter = self.iter_number
    
    # Only clear flag after making train_every predictions
    # Example: training at iter=1, clear after iter=10 (10 predictions made)
    if self._last_training_iter is not None and self.iter_number >= (self._last_training_iter + train_every - 1):
        self._training_just_completed = False
```

### 3. Enhanced Training Check

Added check to ensure we've made enough predictions before allowing training:

```python
made_enough_predictions = (self._last_training_iter is None or 
                         self.iter_number >= (self._last_training_iter + train_every))
if is_training_iteration and ... and made_enough_predictions:
    # Allow training
```

## Expected Behavior After Fix

### Timeline Example (train_every=10):

```
Training completes (iter=0)
├─ _training_just_completed = True
├─ _last_training_iter = None
└─ Bot waits for prediction window

Prediction window opens → iter_number = 1
├─ Predict once ✅
├─ _last_training_iter = 1 (first prediction after training)
├─ _training_just_completed = True (still set)
└─ Bot returns

Next epoch → iter_number = 2
├─ Predict once ✅
├─ _training_just_completed = True (still set)
└─ Bot returns

... (iterations 3-9) ...

Next epoch → iter_number = 10
├─ Predict once ✅
├─ Check: iter_number (10) >= (_last_training_iter (1) + train_every (10) - 1) = 10 >= 10 → YES
├─ _training_just_completed = False ✅ (cleared after 10 predictions)
└─ Bot returns

Next epoch → iter_number = 11
├─ Check: is_training_iteration? (11-1) % 10 == 0 → YES
├─ Check: made_enough_predictions? iter_number (11) >= (_last_training_iter (1) + train_every (10)) = 11 >= 11 → YES
├─ Training starts ✅
└─ Cycle repeats
```

## Configuration Recommendations

### Current Settings (Optimal)

```yaml
predictoor_ss:
  bot_only:
    s_until_epoch_end: 60  # ✅ KEEP THIS - Optimal value
    train_every_n_epochs: 10  # ✅ KEEP THIS - Train every 10 predictions
```

### Why `s_until_epoch_end = 60` is Correct (NOT 30)

**Current Setting (60 seconds):**
- ✅ Window opens at 60s left in epoch
- ✅ Calculation takes ~4 minutes (1 min data + 3 min stake calculation)
- ✅ Validation logic uses start time, not current time
- ✅ Predictions are submitted successfully even if calculation finishes after epoch ends
- ✅ Provides reasonable buffer for network delays

**If Changed to 30 seconds:**
- ❌ Window opens at 30s left (tighter window)
- ❌ Calculation still takes ~4 minutes
- ⚠️ Higher risk of missing the window if there are delays
- ❌ Less buffer for network latency
- ❌ No benefit - doesn't give more time for calculation

**Recommendation:** **KEEP `s_until_epoch_end = 60`**

### Why NOT `s_until_epoch_end = 300`

As explained in `PREDICTION_WINDOW_EXPLANATION.md`:
- ❌ Would open window immediately at epoch start
- ❌ Bot would try to predict too early (600s before target epoch)
- ❌ Contract would likely reject predictions submitted too early

## Summary of Changes

1. ✅ **Added `_last_training_iter`** to track when training was completed
2. ✅ **Fixed flag clearing logic** - only clears after `train_every` predictions
3. ✅ **Enhanced training check** - verifies enough predictions were made
4. ✅ **Removed premature flag clearing** - flag stays set until enough predictions

## Expected Results

After this fix:
- ✅ Bot will make **10 predictions** after each training cycle
- ✅ Training will only happen at iterations 1, 11, 21, 31, etc.
- ✅ No premature training after just 1-2 predictions
- ✅ Proper cycle: Train → Predict 10 times → Train → Predict 10 times → ...

## Testing

Monitor the logs to verify:
1. Training completes
2. Bot makes predictions at iter=1, 2, 3...10
3. Training starts again at iter=11
4. Cycle repeats correctly

Look for these log messages:
- "Training completed at iter=X, will make 10 predictions before next training"
- "Cleared _training_just_completed flag: made 10 predictions since training at iter=X"
- "Training iteration (iter=11) - Training models BEFORE next prediction cycle"

