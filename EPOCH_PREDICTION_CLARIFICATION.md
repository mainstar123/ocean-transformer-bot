# Epoch Prediction Clarification

## Question 1: Why N+2? Should it be N+1?

### Current Code Behavior

Looking at the code (line 169):
```python
target_slot = UnixTimeS((current_epoch + 2) * seconds_per_epoch)
```

And the validation (lines 198-199):
```python
next_slot = (current_epoch + 1) * seconds_per_epoch
expected_target_slot = next_slot + seconds_per_epoch  # = (current_epoch + 2) * seconds_per_epoch
```

**The bot is currently predicting for epoch N+2 (2 epochs ahead).**

### Why N+2?

The reason is likely:
1. **Contract Requirement**: The contract may require predictions to be submitted 1 epoch in advance
2. **Timing Safety**: By predicting for N+2, the bot ensures predictions are submitted well before the target epoch
3. **Calculation Time**: Since calculation takes 3-4 minutes, predicting for N+2 gives more buffer

**However, you're right to question this!** If the contract accepts predictions for the next epoch (N+1), then predicting for N+2 might be unnecessary.

### What Should It Be?

**If the contract accepts predictions for epoch N+1:**
- The bot should predict for `current_epoch + 1` (not +2)
- This would be more efficient and align with the contract's expectations

**To verify:**
- Check the contract documentation or code
- Check if predictions submitted for N+1 are accepted
- If yes, the code should be changed to `current_epoch + 1`

## Question 2: What Does `s_until_epoch_end = 60` Mean?

### Your Understanding (Incorrect)

You said: "0 → 240s is to prepare submit. and the submit will be finished in 60s?"

**This is backwards!** Here's the correct timeline:

### Correct Timeline for 5-Minute (300s) Epoch

```
Epoch N Timeline (300 seconds total):
├─ 300-60s (240 seconds): ⏳ WAITING
│   └─ Bot monitors, does nothing
│
├─ 60s: ✅ PREDICTION WINDOW OPENS
│   └─ Bot starts preparing and submitting
│
├─ 60-0s (60 seconds): 🚀 PREPARATION + SUBMISSION
│   ├─ Load OHLCV data (~1 minute)
│   ├─ Calculate stakes for 10 feeds (~3 minutes)
│   └─ Submit transaction (~10 seconds)
│
└─ 0s: Epoch N ends, Epoch N+1 starts
```

### What `s_until_epoch_end = 60` Actually Means

**`s_until_epoch_end = 60`** means:
- **"Start predicting when ≤ 60 seconds left in the current epoch"**
- The window opens at **60 seconds remaining**
- All preparation and submission happens in the **last 60 seconds** (or slightly after if calculation takes longer)

### The Problem

**Calculation takes ~4 minutes, but we only have 60 seconds!**

This is why the validation logic checks the **start time** (when we entered the window), not the current time. This allows submissions even if we finish after the epoch ends, as long as we started within the window.

### Timeline Breakdown

| Time Left | What Happens | Duration |
|-----------|--------------|----------|
| **300-60s** | ⏳ Waiting | 240 seconds (4 minutes) |
| **60s** | ✅ Window opens | - |
| **60-0s** | 🚀 Preparation + Submission | 60 seconds (but calculation takes ~4 min) |
| **0s** | Epoch ends | - |

### Why Not Start Earlier?

If we set `s_until_epoch_end = 300`:
- Window opens immediately at epoch start
- Bot tries to submit predictions too early
- Contract might reject predictions submitted 600 seconds before target epoch

### Summary

**Your Question:** "0 → 240s is to prepare submit. and the submit will be finished in 60s?"

**Answer:** ❌ **NO, it's the opposite!**

- **240-60s (first 240 seconds)**: ⏳ **WAITING** - Bot does nothing
- **60-0s (last 60 seconds)**: 🚀 **PREPARATION + SUBMISSION** - Bot loads data, calculates, and submits
- **Problem**: Calculation takes ~4 minutes, but we only have 60 seconds, so the validation logic accounts for this by checking the start time

## Recommendation

1. **Verify if predictions should be for N+1 or N+2** by checking the contract
2. **Keep `s_until_epoch_end = 60`** (current setting is correct)
3. **The validation logic already handles calculation time** by checking when we started, not when we finished

