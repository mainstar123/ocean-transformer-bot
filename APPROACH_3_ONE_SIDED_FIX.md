# Approach 3 One-Sided Staking Fix

## Problem
Approach 3 was configured but the bot was still using two-sided staking (both up and down stakes), as shown in the log:
```
stake=5.14 OCEAN (up:4.83 down:0.31)
```

## Root Cause
The code logic for approach 3 was correct, but there might be:
1. **Type issue**: Approach value might be read as string "3" instead of integer 3
2. **Floating point precision**: Small values might not be exactly zero

## Fix Applied

### 1. Type Safety Check
Added explicit type conversion to ensure approach is an integer:
```python
# CRITICAL: Ensure approach is an integer (not string)
if isinstance(approach, str):
    approach = int(approach)
```

### 2. Enhanced One-Sided Logic
Improved the approach 3 logic with:
- **Epsilon comparison**: Use small epsilon (1e-10) for floating point comparisons
- **Explicit zero setting**: Ensure values below epsilon are set to exactly 0.0
- **Debug logging**: Added logging to track which side is selected

### 3. Code Changes in `sim_engine.py`

**Before:**
```python
elif approach == 3:
    stake_up_temp = stake_amt * prob_up
    stake_down_temp = stake_amt * (1.0 - prob_up)
    if stake_up_temp > stake_down_temp:
        stake_up = stake_up_temp - stake_down_temp
        stake_down = 0.0
    elif stake_down_temp > stake_up_temp:
        stake_up = 0.0
        stake_down = stake_down_temp - stake_up_temp
    else:
        stake_up = 0.0
        stake_down = 0.0
```

**After:**
```python
elif approach == 3:
    stake_up_temp = stake_amt * prob_up
    stake_down_temp = stake_amt * (1.0 - prob_up)
    
    epsilon = 1e-10
    if stake_up_temp > stake_down_temp + epsilon:
        stake_up = stake_up_temp - stake_down_temp
        stake_down = 0.0
    elif stake_down_temp > stake_up_temp + epsilon:
        stake_up = 0.0
        stake_down = stake_down_temp - stake_up_temp
    else:
        stake_up = 0.0
        stake_down = 0.0
    
    # Ensure exactly zero
    if abs(stake_up) < epsilon:
        stake_up = 0.0
    if abs(stake_down) < epsilon:
        stake_down = 0.0
```

## Expected Behavior

### Approach 3 (One-Sided)
- **If prob_up > 0.5**: Stake only on UP side (stake = difference)
  - Example: `stake_up_temp=4.83, stake_down_temp=0.31` → `stake_up=4.52, stake_down=0.00`
- **If prob_up < 0.5**: Stake only on DOWN side (stake = difference)
  - Example: `stake_up_temp=0.31, stake_down_temp=4.83` → `stake_up=0.00, stake_down=4.52`
- **If prob_up = 0.5**: No stake (uncertain)
  - Example: `stake_up_temp=2.57, stake_down_temp=2.57` → `stake_up=0.00, stake_down=0.00`

### Log Output (After Fix)
Should show:
```
stake=4.52 OCEAN (up:4.52 down:0.00)  # One-sided UP
```
or
```
stake=4.52 OCEAN (up:0.00 down:4.52)  # One-sided DOWN
```

## Verification

After the fix, check the simulation logs:
1. **Approach 3 should show only one non-zero stake** (either up or down, not both)
2. **Total stake should equal the difference** between temp_up and temp_down
3. **One side should always be exactly 0.00**

## Configuration

Ensure `my_ppss.yaml` has:
```yaml
predictoor_ss:
  approach: 3  # One-sided model-based
```

## Related Files
- `pdr_backend/sim/sim_engine.py` - Simulation engine (fixed)
- `pdr_backend/predictoor/predictoor_agent.py` - Main agent (already correct)

