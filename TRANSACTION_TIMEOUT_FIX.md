# Transaction Timeout Fix

## Problem

The bot was failing to start due to a transaction timeout error:

```
web3.exceptions.TimeExhausted: Transaction HexBytes('0x...') is not in the chain after 120 seconds
```

This occurred during OCEAN token approval when initializing the PredictoorAgent, causing the bot to crash before it could start making predictions.

## Root Cause

The `wait_for_transaction_receipt()` call had a default 120-second timeout. On network congestion or RPC delays, transactions could take longer than 120 seconds to be mined, causing the timeout.

## Solution

### 1. **Check Allowance Before Approving** ✅

Added logic to check if approval is already sufficient before attempting a new approval:

```python
current_allowance = self.OCEAN.allowance(owner_addr, self.pred_submitter_mgr.contract_address)
if current_allowance < MAX_WEI:
    # Only approve if needed
```

This skips unnecessary approval transactions if the allowance is already sufficient.

### 2. **Non-Blocking Approval** ✅

Changed approval to submit transactions asynchronously without waiting for confirmation:

```python
tx_hash = self.OCEAN.approve(self.pred_submitter_mgr.contract_address, MAX_WEI, wait_for_receipt=False)
```

The bot can now continue starting even if the approval transaction is still pending.

### 3. **Improved Timeout Handling** ✅

- Added `timeout` parameter (default: 300 seconds = 5 minutes) to `approve()` method
- Updated retry logic to support longer timeouts
- Better error handling with graceful degradation

### 4. **Better Error Handling** ✅

- Wrapped approval calls in try/except blocks
- Logs warnings instead of crashing
- Bot continues even if approvals fail (they may already be sufficient)

## Changes Made

### Files Modified:

1. **`pdr_backend/predictoor/predictoor_agent.py`**:
   - Check allowance before approving
   - Submit approvals without waiting for receipts
   - Added error handling with graceful degradation

2. **`pdr_backend/contract/token.py`**:
   - Added `timeout` parameter to `approve()` method (default: 300 seconds)
   - Pass timeout to `wait_for_transaction_receipt()` calls

3. **`pdr_backend/contract/pred_submitter_mgr.py`**:
   - Added `timeout` parameter to `_wait_for_tx_receipt_with_retry()` function
   - Pass timeout to `wait_for_transaction_receipt()` calls

## Behavior After Fix

1. **On Startup**:
   - Checks current OCEAN allowance
   - Only submits approval if needed
   - Submits approvals asynchronously (non-blocking)
   - Bot starts immediately, even if transactions are pending

2. **If Approval Fails**:
   - Logs error/warning
   - Continues startup
   - Approvals may already be sufficient from previous runs

3. **If Transactions Timeout**:
   - Transaction is still submitted (receipt not confirmed)
   - Bot continues operating
   - Transaction will be processed in background
   - Next approval check may show it's already approved

## Benefits

✅ **No More Startup Crashes**: Bot starts even if approvals are pending  
✅ **Faster Startup**: No waiting for transaction confirmations  
✅ **Better Resilience**: Handles network congestion gracefully  
✅ **Smarter Approvals**: Only approves when actually needed  

## Testing

The bot should now:
1. Start successfully even during network congestion
2. Check allowances before approving (avoids unnecessary transactions)
3. Handle timeout errors gracefully
4. Continue operating even if approvals are pending

## Notes

- Approvals are still needed and will be processed in the background
- The bot checks allowances before approving, so redundant approvals are avoided
- If approval is already sufficient (from a previous run), no transaction is submitted
- All approval transactions are logged with their transaction hashes for tracking

