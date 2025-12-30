# Best st_timestr Option - Detailed Explanation

## ❌ Why "2025-11-26" Won't Work

Your observation was **correct about the pattern**, but **missing a critical requirement**:

### Your Analysis (Partially Correct):
- ✅ test_n = 500 iterations
- ✅ 5m feeds: 288 candles/day
- ✅ 500 iterations ÷ 288 ≈ 1.74 days ≈ 2 days
- ✅ Suggested: "2025-11-26" (2 days ago)

### The Missing Piece:
You calculated data needed for **TESTING** (500 iterations), but forgot:

1. **Training data**: `max_n_train = 4,000` candles
2. **Lookback window**: `autoregressive_n = 220` candles
3. **Total needed**: 4,720 candles (not just 500!)

### What Happens with "2025-11-26":

```
Available data: 2 days × 288 candles/day = 576 candles
Required data:  4,720 candles
Missing:        4,144 candles (88% missing!)

Result: ❌ SIMULATION CRASHES
Error: "Too little data. To fix: broaden time..."
```

---

## ✅ Best Options (Ranked)

### Option 1: Full Support (Recommended) ⭐

**st_timestr: "2025-05-15"**

**Why:**
- ✅ Supports ALL 20 feeds (10 5m + 10 1h)
- ✅ Works for both 5m and 1h predictions
- ✅ Has enough data for training (4,000 candles)
- ✅ Recent enough (6.6 months) for current market conditions

**Duration:** 196.7 days (4,720 candles × 1 hour = 6.6 months)

**Use when:**
- You want to use 1h feeds at top of hours
- You want full functionality
- You have historical data going back ~7 months

---

### Option 2: 5m Feeds Only (Most Recent) ⚡

**st_timestr: "2025-11-11"**

**Why:**
- ✅ Only needs 16.4 days of data
- ✅ Very recent (only 17 days ago)
- ✅ Tests on most recent market conditions
- ✅ Faster to set up

**Duration:** 16.4 days (4,720 candles × 5 minutes)

**Trade-offs:**
- ❌ Cannot train or use 1h feeds
- ❌ Misses 1h predictions at top of hours
- ⚠️ Need to disable 1h feeds in config

**Config changes needed:**
```yaml
predictoor_ss:
  predict_train_feedsets:
    # Remove all 1h feeds, keep only 5m feeds
    - predict: binance BTC/USDT c 5m
      # ... (keep only 5m feeds)
    
  bot_only:
    base_feeds_only: True  # Already true
    # Remove 1h feeds from lake_ss.feeds
```

---

### Option 3: Hybrid Approach (Advanced)

**Reduce `max_n_train` to fit shorter window**

If you want recent data but can't reduce data requirements, you can:

```yaml
predictoor_ss:
  aimodel_data_ss:
    max_n_train: 2000  # Reduced from 4000
    
sim_ss:
  test_n: 500

# Then calculate:
# Total = 2000 + 220 + 500 = 2,720 candles
# For 5m: 2,720 / 12 = 227 hours = 9.5 days
# st_timestr: ~"2025-11-19"
```

**Trade-offs:**
- ⚠️ Less training data = potentially lower accuracy
- ✅ More recent data = tests current market conditions

---

## 📊 Comparison Table

| Option | st_timestr | Duration | Supports 1h? | Best For |
|--------|------------|----------|--------------|----------|
| **Option 1** | 2025-05-15 | 196.7 days | ✅ Yes | Full functionality |
| **Option 2** | 2025-11-11 | 16.4 days | ❌ No | Recent 5m only |
| **Option 3** | ~2025-11-19 | 9.5 days | ❌ No* | Reduced training data |
| **Your suggestion** | 2025-11-26 | 1.7 days | ❌ No | ❌ Will crash |

*Option 3 can support 1h if you calculate based on 1h timeframe

---

## 🎯 My Recommendation

### For Most Users: **Option 1**

```yaml
lake_ss:
  st_timestr: "2025-05-15"  # 6.6 months ago
```

**Reasons:**
1. ✅ Full functionality (all 20 feeds)
2. ✅ Recent enough (last 6 months is very relevant)
3. ✅ No config changes needed
4. ✅ Most reliable

### For Quick Recent Testing: **Option 2**

```yaml
lake_ss:
  st_timestr: "2025-11-11"  # 17 days ago
  
predictoor_ss:
  predict_train_feedsets:
    # Remove all 1h feeds (keep only 5m)
```

**Reasons:**
1. ✅ Very recent (last 2 weeks)
2. ✅ Tests current market conditions
3. ⚠️ Need to modify config to remove 1h feeds

---

## 🔍 Why You Observed This Pattern

You correctly noticed:
- **Most iterations**: 10 feeds (5m only) - at 5:05, 5:10, 5:15, etc.
- **Some iterations**: 20 feeds (5m + 1h) - at 5:00, 6:00, 7:00, etc.

**Pattern:**
- At **top of hour** (minute = 0): Uses ALL 20 feeds
- At **other times**: Uses only 10 feeds (5m)

**Why this matters:**
Even though **predictions** mostly use 5m feeds, **training** still needs to train ALL 20 feeds (including 1h). So you still need data for 1h feeds!

---

## 📝 Key Insight

### The Formula:

```
Total candles needed = max_n_train + autoregressive_n + test_n
                     = 4,000 + 220 + 500
                     = 4,720 candles
```

### The Limiting Factor:

**1-hour feeds need the MOST time:**
- 4,720 candles × 1 hour = **196.7 days**

**5-minute feeds need less time:**
- 4,720 candles × 5 minutes = **16.4 days**

**But** since training needs to train 1h feeds (even if predictions mostly use 5m), you need data for the **longest timeframe**.

---

## ✅ Final Answer

### Best Option: **"2025-05-15"**

```yaml
lake_ss:
  st_timestr: "2025-05-15"  # 6.6 months ago - supports ALL feeds
```

**Why not "2025-11-26":**
- ❌ Only provides 576 candles
- ❌ Need 4,720 candles
- ❌ Missing 88% of required data
- ❌ Simulation will crash

**Why "2025-05-15":**
- ✅ Provides 4,720 candles of 1h data
- ✅ Supports ALL 20 feeds
- ✅ Recent enough (last 6 months)
- ✅ No config changes needed

---

## 🚀 Quick Start

Update your `my_ppss.yaml`:

```yaml
lake_ss:
  st_timestr: "2025-05-15"  # Changed from "2024-11-01"
```

This is the **most recent** date that still provides enough data for `test_n=500` with ALL feeds!

