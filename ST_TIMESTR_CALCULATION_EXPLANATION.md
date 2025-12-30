# st_timestr Calculation Explanation

## ✅ Calculated Result

**Given:**
- Current date: **2025-11-28**
- `test_n = 500` iterations
- `max_n_train = 4000`
- `autoregressive_n = 220`

**Most Recent `st_timestr`:**
```
st_timestr: "2025-05-15"
```

**With Safety Buffer (recommended):**
```
st_timestr: "2025-05-08"  (7 days earlier for safety margin)
```

---

## 📐 How It's Calculated

### Formula

The simulation needs enough historical data points for:

1. **Training data:** `max_n_train` = 4,000 candles
2. **Lookback window:** `autoregressive_n` = 220 candles  
3. **Backtesting iterations:** `test_n` = 500 candles

**Total candles needed:**
```
total_candles = max_n_train + autoregressive_n + test_n
              = 4000 + 220 + 500
              = 4,720 candles
```

### By Timeframe

#### 5-Minute Feeds:
- **Duration:** 4,720 candles × 5 minutes = 393.3 hours = **16.4 days**
- **Start date:** 2025-11-11 (only 17 days ago!)

#### 1-Hour Feeds (MOST RESTRICTIVE):
- **Duration:** 4,720 candles × 1 hour = 4,720 hours = **196.7 days** = **6.6 months**
- **Start date:** **2025-05-15** ← This is the limiting factor!

### Why Use 1h Calculation?

The **1-hour timeframe determines the minimum `st_timestr`** because:

1. ✅ Both timeframes need the **same number of candles** (4,720)
2. ✅ But 1h candles take **12x longer** (1 hour vs 5 minutes)
3. ✅ Therefore 1h needs **12x more time** (196 days vs 16 days)
4. ✅ If you have enough data for 1h feeds, you **definitely** have enough for 5m feeds

**Rule:** Always use the calculation for the **longest timeframe** in your config!

---

## 🔍 Why This Calculation Matters

### Code Reference

From `pdr_backend/aimodel/aimodel_data_factory.py` lines 161-167:

```python
maxshift = testshift + autoregressive_n
if (maxshift + N_train) > len(z):
    # ERROR: Too little data!
    # Required: maxshift + max_n_train
```

In `mainnet_validation_mode` (your config):
- `testshift = 0` (no shift for validation)
- `maxshift = 0 + autoregressive_n = 220`
- **Required data points = maxshift + max_n_train = 220 + 4000 = 4,220**

Plus `test_n = 500` iterations for backtesting:
- **Total = 4,220 + 500 = 4,720 candles**

### What Happens If You Don't Have Enough Data?

If `st_timestr` is too recent (doesn't provide enough data), you'll get:

```
ERROR: Too little data. To fix:
  broaden time, or shrink testshift, max_diff, or autoregr_n
  Details: len(z)=2000, maxshift=220, N_train=4000, required=4220
```

The simulation will **crash** before it starts!

---

## 📊 Real-World Example

### Current Config Problem:

Your current config has:
```yaml
lake_ss:
  st_timestr: "2024-11-01"  # ← 1 YEAR AGO (too old!)
  
sim_ss:
  test_n: 500
```

**Problem:** This is way older than needed! You're backtesting data from almost a year ago.

### Recommended Config:

```yaml
lake_ss:
  st_timestr: "2025-05-15"  # ← 6.6 months ago (perfect!)
  
sim_ss:
  test_n: 500
```

**Benefits:**
- ✅ Tests on **recent market conditions** (last 6 months)
- ✅ Still has enough data for all requirements
- ✅ More relevant for current trading environment

---

## 🎯 Calculation Logic Flow

```
┌─────────────────────────────────────────────────────────┐
│ Step 1: Determine Data Requirements                     │
│   • max_n_train = 4000 (training samples)               │
│   • autoregressive_n = 220 (lookback window)            │
│   • test_n = 500 (backtest iterations)                  │
│   → Total: 4,720 candles needed                         │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 2: Calculate Duration by Timeframe                 │
│   • 5m feeds: 4,720 × 5 min = 393 hours = 16.4 days    │
│   • 1h feeds: 4,720 × 60 min = 4,720 hours = 196.7 days│
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 3: Use Most Restrictive Timeframe                  │
│   • 1h feeds need 196.7 days (MOST time)                │
│   • Use this to determine minimum st_timestr            │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 4: Calculate Start Date                            │
│   Current: 2025-11-28                                   │
│   Subtract: 196.7 days                                  │
│   Result: 2025-05-15                                    │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 5: Add Safety Buffer                               │
│   Result: 2025-05-15                                    │
│   Buffer: -7 days                                       │
│   Safe: 2025-05-08                                      │
└─────────────────────────────────────────────────────────┘
```

---

## ✅ Final Recommendation

Update your `my_ppss.yaml`:

```yaml
lake_ss:
  st_timestr: "2025-05-15"  # 6.6 months ago - enough data for test_n=500
  # OR with buffer:
  # st_timestr: "2025-05-08"  # 7 days earlier for safety margin

sim_ss:
  test_n: 500  # Keep as is
```

**Why "2025-05-15"?**
- ✅ Provides exactly 4,720 candles of 1h data
- ✅ Enough for training (4,000) + lookback (220) + testing (500)
- ✅ Tests on recent market conditions (last 6 months)
- ✅ Much more relevant than data from 1 year ago

---

## 📝 Summary

**The calculation ensures:**
1. ✅ You have enough historical data for training
2. ✅ You have enough data for the autoregressive lookback window
3. ✅ You can complete all backtest iterations
4. ✅ The simulation won't crash with "too little data" error

**The formula:**
```
st_timestr = current_date - (max_n_train + autoregressive_n + test_n) × longest_timeframe
```

**For your config:**
- Current: 2025-11-28
- Required: 4,720 × 1 hour = 196.7 days
- Result: **2025-05-15**

This is the **most recent** date that still provides enough data for `test_n=500`!

