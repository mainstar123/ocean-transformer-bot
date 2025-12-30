# Multisim Timestamp Bug Analysis

## Problem Identified

All iterations in multisim show the **same timestamp**:
```
Iter #2/50:  ut=1764270000000 dt=2025-11-27 [19:00]
Iter #3/50:  ut=1764270000000 dt=2025-11-27 [19:00]
Iter #12/50: ut=1764270000000 dt=2025-11-27 [19:00]
Iter #13/50: ut=1764270000000 dt=2025-11-27 [19:00]
```

**This is a BUG!** Each iteration should predict for different timestamps.

## Root Cause

In `sim_engine.py`, the timestamp calculation in `mainnet_validation_mode`:

```python
rows_to_exclude = test_n - test_i
prediction_row_idx = len(mergedohlcv_df) - rows_to_exclude
ut = UnixTimeMs(int(mergedohlcv_df["timestamp"][prediction_row_idx]))
```

**The problem:**
1. For small `test_n` (50 in multisim), row indices cluster near the end of data
2. Multiple test_i values may map to the same row (or rows with same timestamp)
3. Data might not have enough granularity for all 50 iterations

## Why This Happens in Multisim

Multisim uses:
- `test_n_override: 50` (small number of iterations)
- Same dataset for all runs
- Each SimEngine runs independently through all iterations

The timestamp calculation assumes enough data rows, but with limited data, multiple iterations hit the same timestamp.

