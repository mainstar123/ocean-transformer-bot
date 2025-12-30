# 5-Minute Epoch Timing Breakdown - Easy Explanation

## What is a 5-Minute Epoch?

An epoch is a 5-minute time window (300 seconds). The bot needs to:
1. **Predict** what will happen in the NEXT epoch (epoch N+1)
2. **Submit** the prediction BEFORE the current epoch (epoch N) ends
3. **Wait** for the next epoch to start and see if the prediction was correct

## Timeline Breakdown (What Bot Does Each 5 Minutes)

### **Epoch Structure:**
```
Epoch N:  [0s] ────────────────────────────── [300s] ──> Epoch N+1 starts
          │                                    │
          Start                              End
```

### **What Bot Does During Each Epoch:**

#### **Minutes 0-2: Waiting Period** (0-120 seconds left)
- Bot is **waiting** for the prediction window to open
- Checks every block (~2 seconds) if it's time to predict
- Does **nothing** except monitoring

#### **Minutes 2-3: Prediction Window Opens** (120-60 seconds left)
- When **≤ 60 seconds left** (`s_until_epoch_end: 60`), bot starts predicting
- This gives enough time to:
  - Load data (~1 minute)
  - Calculate stakes (~2-3 minutes)
  - Submit transaction (~10 seconds)

#### **Minutes 3-5: Data Loading & Calculation** (60-0 seconds left)
- **Step 1: Load OHLCV Data** (~1 minute)
  - Updates parquet files (fetches latest prices)
  - Loads all feeds into memory
  - Merges into single dataframe
  - **Time: ~1 minute**

- **Step 2: Calculate Stakes for Each Feed** (~2-3 minutes)
  - For each of 10 feeds:
    - Prepare data (X, y)
    - Run model prediction (get prob_up, prob_down)
    - Calculate stake amounts (dynamic staking)
  - **Time: ~17-20 seconds per feed × 10 feeds = ~3 minutes**

- **Step 3: Validate & Submit** (~10 seconds)
  - Check if still in valid time window
  - Submit transaction to blockchain
  - **Time: ~10 seconds**

## The Problem You're Seeing

### **First Prediction (iter=1) - ✅ SUCCESS:**
```
19:14:19 - Training completed, 53s left → Enter prediction window
19:14:19 - Start: "Time to predict! 47s left"
19:14:19 - Load OHLCV data (~1 min)
19:15:12 - Data loaded
19:15:12 - Calculate stakes for 10 feeds (~3 min)
19:18:18 - Stakes calculated
19:18:19 - Submit transaction
19:18:29 - ✅ Transaction submitted successfully
```

**Result:** ✅ Success! Prediction submitted before epoch ended.

### **Second Prediction (iter=8) - ❌ FAILED:**
```
19:19:13 - Start: "Time to predict! 56s left" (epoch N)
19:19:13 - Load OHLCV data (~1 min)
19:20:01 - Data loaded
19:20:01 - Calculate stakes for 10 feeds (~3 min)
19:22:12 - Stakes calculated
19:22:12 - Check time: "180s left" (now in epoch N+1!)
19:22:12 - ❌ SKIP: "too early (180s left, threshold: 60s)"
```

**Problem:** 
- Started calculating when **56s left** in epoch N
- Finished calculating **3 minutes later**
- Now it's **180s left** in epoch N+1 (next epoch)
- Bot thinks it's "too early" and skips submission

## Why This Happens

The bot checks the time **TWICE**:
1. **First check** (line 492): "Time to predict! 56s left" → ✅ Start calculating
2. **Second check** (line 202): After calculation → ❌ "180s left, too early"

The second check uses the **current time** (after calculation), not the time when calculation **started**.

## What `s_until_epoch_end: 60` Means

**`s_until_epoch_end: 60`** means:
- **"Start predicting when ≤ 60 seconds left in the current epoch"**
- This is the **threshold** for entering the prediction window
- Bot checks: `if seconds_left <= 60: start predicting`

**But the problem:**
- Calculation takes **3-4 minutes**
- So by the time calculation finishes, we're in the **next epoch**
- The validation check uses **current time**, not **start time**

## Solution Needed

The bot should:
1. **Start calculating earlier** (when 180-240s left, not 60s)
2. **OR** use the **start time** for validation, not current time
3. **OR** account for calculation time in the threshold

## Current Flow Summary

| Time Left | What Bot Does | Duration |
|-----------|---------------|----------|
| 300-120s | Waiting | ~3 min |
| 120-60s | Waiting (approaching threshold) | ~1 min |
| ≤ 60s | **Start prediction** | - |
| 60-0s | Load data + Calculate stakes | ~3-4 min |
| 0s | Epoch ends, next epoch starts | - |

## After Training (train_every_n_epochs = 10)

**Training happens at iterations: 1, 11, 21, 31...**

**After training:**
- ✅ First prediction works (submitted successfully)
- ✅ Predictions continue every epoch (iter=2, 3, 4...10)
- ✅ Next training at iter=11
- ✅ Cycle repeats

**The issue:** Some predictions are being skipped because calculation takes too long and validation uses wrong timestamp.

