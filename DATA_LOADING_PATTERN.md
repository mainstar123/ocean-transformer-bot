# Data Loading and Training Pattern Analysis

## 🔍 **Question: How does data loading work in mainnet, simulation, and multisim?**

You asked whether the pattern is:
- **Pattern A**: Fetch all feed datasets → Train feed 1 → Fetch all feed datasets → Train feed 2 → ...
- **Pattern B**: Fetch all feed datasets → Train feed 1 → Train feed 2 → Train feed 3 → ...

---

## ✅ **Answer: Pattern B (with one inefficiency in mainnet)**

### **Mainnet: Pattern B (but with redundant data loading)**

**Current Implementation:**
```
Training Cycle Starts (iter 1, 11, 21, etc.)
  ↓
Get active_feeds (e.g., 10 feeds: BTC/USDT 5m, ETH/USDT 5m, ...)
  ↓
FOR EACH feed in active_feeds:
  ↓
  get_ohlcv_data(active_feeds)  ← Loads ALL active feeds data
  ↓
  create_xy(mergedohlcv_df, predict_feed=THIS_FEED)  ← Extracts only THIS feed's columns
  ↓
  Train model for THIS feed
  ↓
NEXT feed
```

**Key Points:**
1. ✅ **Data is loaded for ALL active feeds** (not just one feed)
2. ⚠️ **Data is loaded MULTIPLE times** (once per feed in the loop) - **INEFFICIENT**
3. ✅ **Each feed training extracts only its relevant columns** from the merged dataset
4. ✅ **Same merged dataset is used** (just loaded multiple times redundantly)

**Code Evidence:**
```python
# predictoor_agent.py:268-280
for feed_idx, feed in enumerate(feeds, 1):
    # ...
    self._train_model_for_feed(feedset)  # Called for each feed

# predictoor_agent.py:572
def _train_model_for_feed(self, feedset):
    active_feeds = self._get_active_feeds()  # Gets ALL active feeds
    mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds)  # Loads ALL feeds
    # ...
    X, ytran, yraw, _, _ = data_f.create_xy(
        mergedohlcv_df,
        testshift=0,
        predict_feed=feedset.predict,  # Extracts only THIS feed's data
        train_feeds=feedset.train_on,
        # ...
    )
```

**Inefficiency:**
- `get_ohlcv_data()` is called inside the loop, so it loads the same dataset multiple times
- Should be optimized to load once before the loop

---

### **Simulation: Pattern B (Optimized)**

**Implementation:**
```
Simulation Starts
  ↓
Load ALL feed datasets ONCE at start
  ↓
FOR EACH iteration (test_i = 0 to test_n):
  ↓
  create_xy(mergedohlcv_df, predict_feed=THIS_FEED)  ← Extracts only THIS feed's columns
  ↓
  Train/predict for THIS feed
  ↓
NEXT iteration
```

**Key Points:**
1. ✅ **Data is loaded ONCE** at the start of simulation
2. ✅ **Same dataset reused** for all iterations
3. ✅ **Each iteration extracts only relevant columns** for the feed being tested
4. ✅ **Efficient** - no redundant data loading

**Code Evidence:**
```python
# sim_engine.py:122-128
def run(self, mergedohlcv_df: Optional[pl.DataFrame] = None):
    if mergedohlcv_df is None:
        f = OhlcvDataFactory(self.ppss.lake_ss)
        mergedohlcv_df = f.get_mergedohlcv_df()  # Load ONCE
    
    for test_i in range(self.ppss.sim_ss.test_n):
        self.run_one_iter(test_i, mergedohlcv_df)  # Reuse same dataset

# sim_engine.py:152
X, ytran, yraw, x_df, _ = data_f.create_xy(
    mergedohlcv_df,  # Same dataset for all iterations
    testshift,
    predict_feed,  # Extracts only THIS feed's columns
    train_feeds,
    # ...
)
```

---

### **Multisim: Pattern B (Optimized)**

**Implementation:**
```
Multisim Starts
  ↓
IF all runs use same lake_ss config:
  Load ALL feed datasets ONCE for all runs
ELSE:
  Load data separately for each run
  ↓
FOR EACH run (run_i = 0 to n_runs):
  ↓
  Create SimEngine with pre-loaded dataset
  ↓
  SimEngine.run(mergedohlcv_df)  ← Uses pre-loaded dataset
  ↓
  (Same as simulation pattern)
  ↓
NEXT run
```

**Key Points:**
1. ✅ **Data is loaded ONCE per run** (or once for all runs if same config)
2. ✅ **Same dataset reused** for all iterations in that run
3. ✅ **Efficient** - optimized to avoid redundant loading
4. ✅ **Each run uses same pattern as simulation**

**Code Evidence:**
```python
# multisim_engine.py:126-134
# If all runs use same lake_ss, load once:
f = OhlcvDataFactory(base_ppss.lake_ss)
mergedohlcv_df = f.get_mergedohlcv_df()  # Load ONCE
for run_i in range(ss.n_runs):
    self.ohlcv_dfs.append(mergedohlcv_df)  # Reuse for all runs

# multisim_engine.py:221
sim_engine.run(self.ohlcv_dfs[run_i])  # Pass pre-loaded dataset
```

---

## 📊 **Summary Table**

| Environment | Data Loading Pattern | Efficiency | Notes |
|-------------|---------------------|------------|-------|
| **Mainnet** | Load ALL feeds → Train feed 1 → Load ALL feeds → Train feed 2 → ... | ⚠️ **Inefficient** | Loads same data multiple times (once per feed) |
| **Simulation** | Load ALL feeds ONCE → Train/predict all iterations | ✅ **Efficient** | Loads once, reuses for all iterations |
| **Multisim** | Load ALL feeds ONCE per run → Train/predict all iterations | ✅ **Efficient** | Loads once per run, reuses for all iterations |

---

## 🔧 **How `create_xy()` Works**

The key insight is that `AimodelDataFactory.create_xy()` extracts only the relevant columns for a specific feed from the merged dataset:

```python
# Input: mergedohlcv_df contains ALL feeds
# Columns like:
#   - "binance:BTC/USDT:close"
#   - "binance:ETH/USDT:close"
#   - "binance:BNB/USDT:close"
#   - ... (all 20 feeds)

# When training BTC/USDT feed:
X, y, ... = create_xy(
    mergedohlcv_df,  # Contains ALL feeds
    predict_feed="binance BTC/USDT c 5m",  # Extract only BTC columns
    train_feeds=["binance BTC/USDT c 5m"],  # Use only BTC data
)

# Result: X contains only BTC/USDT features (plus TA indicators)
```

**This is why:**
- ✅ Loading ALL feeds once is sufficient
- ✅ Each feed training extracts only its columns
- ✅ No need to load data separately for each feed

---

## ⚠️ **Mainnet Inefficiency (Potential Optimization)**

**Current Code:**
```python
# predictoor_agent.py:268-280
for feed_idx, feed in enumerate(feeds, 1):
    self._train_model_for_feed(feedset)  # Calls get_ohlcv_data() inside

# predictoor_agent.py:572
def _train_model_for_feed(self, feedset):
    mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds)  # Loads every time!
```

**Problem:**
- `get_ohlcv_data()` is called for each feed in the loop
- Same `active_feeds` → same data loaded multiple times
- **Inefficient** - should load once before the loop

**Optimized Version (Suggested):**
```python
# Load data ONCE before the loop
active_feeds = self._get_active_feeds()
mergedohlcv_df = self.get_ohlcv_data(active_feeds=active_feeds)

# Then train each feed using the same dataset
for feed_idx, feed in enumerate(feeds, 1):
    feedset = self.ppss.predictoor_ss.get_predict_train_feedset(...)
    if feedset is None:
        continue
    # Pass pre-loaded dataset instead of loading again
    self._train_model_for_feed(feedset, mergedohlcv_df)
```

**Impact:**
- **Current**: Loads data 10 times (once per feed) = 10x redundant work
- **Optimized**: Loads data 1 time = 10x faster training cycle

---

## ✅ **Final Answer**

**Your Question:** 
> "fetches all feed datasets -> one feed training -> fetches all feed datasets ..."
> OR
> "fetches all feed datasets -> one feed training -> one feed training ..."

**Answer:**
- **Mainnet**: Pattern B (but with inefficiency - loads multiple times)
- **Simulation**: Pattern B (optimized - loads once)
- **Multisim**: Pattern B (optimized - loads once per run)

**The correct pattern is:**
```
Fetch ALL feed datasets ONCE
  ↓
Train feed 1 (extracts only feed 1 columns from merged dataset)
  ↓
Train feed 2 (extracts only feed 2 columns from merged dataset)
  ↓
Train feed 3 (extracts only feed 3 columns from merged dataset)
  ↓
...
```

**Why this works:**
- `OhlcvDataFactory.get_mergedohlcv_df()` loads ALL feeds into one merged DataFrame
- `AimodelDataFactory.create_xy()` extracts only the columns needed for a specific feed
- Each feed training uses the same merged dataset but extracts different columns

---

## 🎯 **Key Takeaways**

1. ✅ **All environments load data for ALL feeds** (not just one feed)
2. ✅ **Each feed training extracts only its columns** from the merged dataset
3. ✅ **Simulation and Multisim are optimized** (load once, reuse)
4. ⚠️ **Mainnet has inefficiency** (loads multiple times, but could be optimized)
5. ✅ **The pattern is correct** - loading all feeds once is the right approach

**Your understanding is correct!** The pattern is "fetch all datasets once, then train each feed separately using that same dataset."

