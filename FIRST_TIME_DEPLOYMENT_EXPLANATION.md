# First-Time Deployment Behavior

## Question
**When deploying the bot on mainnet for the first time, there are no old models. How does the bot work?**

## Answer

### Scenario 1: Bot Starts OUTSIDE Prediction Window (Most Common)
1. **Bot starts**: No models exist (`len(self.models) == 0`)
2. **Check**: Not in prediction window → Training is needed
3. **Action**: Bot trains ALL 20 feeds (~16 minutes)
4. **After training**: Bot waits for prediction window to open
5. **When window opens**: Bot makes predictions using newly trained models
6. **Result**: ✅ Predictions start normally after initial training

### Scenario 2: Bot Starts INSIDE Prediction Window (Less Common)
1. **Bot starts**: No models exist, but we're in prediction window
2. **Check**: In prediction window but no models → Must train first
3. **Action**: Bot trains ALL 20 feeds (~16 minutes)
4. **After training**: 
   - Bot refreshes timestamp
   - Checks if still in prediction window
   - **If still in window**: Predicts immediately using new models
   - **If window closed**: Waits for next prediction window
5. **Result**: ✅ Bot predicts as soon as possible after training

## Key Points

### 1. **No Old Models = Must Train First**
- On first deployment, there are **no old models** to use
- Bot **cannot make predictions** without models
- Bot **must train first** before any predictions can be made
- This is expected behavior - you can't predict without models!

### 2. **Training Takes ~16 Minutes**
- Training all 20 feeds takes approximately **16 minutes** (parallel training with 3 workers)
- During this time, **no predictions can be made** (no models exist yet)
- This is a **one-time cost** on first deployment

### 3. **After Training**
- Models are now available
- Bot will predict in the **next available prediction window**
- If training completed while still in prediction window, bot predicts immediately

### 4. **Subsequent Training Cycles**
- After first training, bot has models
- When training happens again (every 10 predictions), bot uses **old models** during training
- This allows predictions to continue during training (non-blocking)

## Timeline Example

### First Deployment (No Models)
```
00:00 - Bot starts, no models exist
00:00 - Check: Not in prediction window → Start training
00:00-16:00 - Training all 20 feeds (16 minutes)
16:00 - Training complete, models ready
16:00 - Wait for next prediction window
16:05 - Prediction window opens → Make first predictions ✅
```

### First Deployment (Starts in Window)
```
00:00 - Bot starts, no models exist, IN prediction window
00:00 - Check: In window but no models → Must train first
00:00-16:00 - Training all 20 feeds (16 minutes)
16:00 - Training complete, refresh timestamp
16:00 - Check: Still in prediction window? 
        - If YES: Predict immediately ✅
        - If NO: Wait for next window
```

### Normal Operation (After First Training)
```
00:00 - Bot has models from previous training
00:00-05:00 - Making predictions every 5 minutes
05:00 - Training iteration (iter=11) → Start training
05:00-21:00 - Training in background (16 minutes)
        - Predictions continue using OLD models ✅
21:00 - Training complete, new models ready
21:00+ - Predictions use NEW models
```

## Summary

**First-time deployment:**
- ✅ Bot **must train first** (no models exist)
- ✅ Training takes ~16 minutes (one-time cost)
- ✅ Bot will predict in **next available window** after training
- ✅ If training completes while in window, bot predicts **immediately**

**After first training:**
- ✅ Bot has models available
- ✅ Training happens in background (non-blocking)
- ✅ Predictions continue using old models during training
- ✅ No gaps in predictions

## Recommendation

**Best practice for first deployment:**
1. Deploy bot when **NOT in prediction window** (e.g., at minute 1-2 of epoch)
2. Bot will train during the wait period
3. Bot will be ready to predict when next window opens
4. This minimizes the "waiting" time

**Alternative:**
- Deploy anytime - bot will train first, then predict when ready
- May miss 1-2 prediction windows during initial training (expected)

