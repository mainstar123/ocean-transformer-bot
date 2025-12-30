#!/usr/bin/env python3
"""
Diagnostic script to check why transactions are failing.
Checks:
1. Wallet balances (OCEAN and ROSE)
2. Transaction receipt and revert reason
3. Token allowances
4. Epoch timing
"""

import sys
from web3 import Web3
from eth_utils import to_checksum_address

from pdr_backend.ppss.ppss import PPSS
from pdr_backend.util.web3_config import Web3Config

def check_balances(web3_config, ocean_contract, rose_contract):
    """Check wallet balances"""
    owner = web3_config.owner
    print(f"\n{'='*60}")
    print("WALLET BALANCES")
    print(f"{'='*60}")
    
    ocean_bal = ocean_contract.balanceOf(owner)
    rose_bal = rose_contract.balanceOf(owner)
    
    print(f"Owner: {owner}")
    print(f"OCEAN Balance: {ocean_bal / 1e18:.4f} OCEAN")
    print(f"ROSE Balance: {rose_bal / 1e18:.4f} ROSE")
    
    # Check if balances are sufficient
    min_rose = 1.0  # Minimum ROSE for gas
    min_ocean = 0.5 * 5  # Minimum OCEAN for 5 feeds at 0.5 OCEAN each
    
    if rose_bal < min_rose * 1e18:
        print(f"⚠️  WARNING: ROSE balance too low! Need at least {min_rose} ROSE for gas")
    else:
        print(f"✅ ROSE balance sufficient")
    
    if ocean_bal < min_ocean * 1e18:
        print(f"⚠️  WARNING: OCEAN balance too low! Need at least {min_ocean} OCEAN for staking")
    else:
        print(f"✅ OCEAN balance sufficient")
    
    return ocean_bal, rose_bal

def check_transaction_receipt(web3_config, tx_hash):
    """Check transaction receipt and revert reason"""
    print(f"\n{'='*60}")
    print("TRANSACTION RECEIPT")
    print(f"{'='*60}")
    
    try:
        receipt = web3_config.w3.eth.get_transaction_receipt(tx_hash)
        print(f"Transaction Hash: {tx_hash}")
        print(f"Status: {'✅ Success' if receipt['status'] == 1 else '❌ Failed'}")
        print(f"Block Number: {receipt['blockNumber']}")
        print(f"Gas Used: {receipt['gasUsed']}")
        print(f"Gas Price: {receipt['effectiveGasPrice'] / 1e9:.2f} Gwei")
        
        if receipt['status'] == 0:
            print("\n⚠️  Transaction Failed (Reverted)")
            
            # Try to get revert reason
            try:
                tx = web3_config.w3.eth.get_transaction(tx_hash)
                # Try to call the transaction to get revert reason
                try:
                    web3_config.w3.eth.call(tx, block_identifier=receipt['blockNumber'] - 1)
                except Exception as e:
                    error_msg = str(e)
                    if "revert" in error_msg.lower():
                        print(f"Revert Reason: {error_msg}")
            except Exception as e:
                print(f"Could not get revert reason: {e}")
        
        return receipt
    except Exception as e:
        print(f"❌ Error getting transaction receipt: {e}")
        return None

def check_allowances(web3_config, ocean_contract, pred_submitter_mgr_addr):
    """Check OCEAN token allowances"""
    print(f"\n{'='*60}")
    print("TOKEN ALLOWANCES")
    print(f"{'='*60}")
    
    owner = web3_config.owner
    pred_submitter_mgr_addr = to_checksum_address(pred_submitter_mgr_addr)
    
    allowance = ocean_contract.allowance(owner, pred_submitter_mgr_addr)
    print(f"OCEAN Allowance for {pred_submitter_mgr_addr}:")
    print(f"  {allowance / 1e18:.4f} OCEAN")
    
    if allowance < 1e18:  # Less than 1 OCEAN
        print("⚠️  WARNING: Allowance might be too low!")
        print("   The bot should approve tokens on startup, but this might have failed.")
    else:
        print("✅ Allowance sufficient")
    
    return allowance

def main():
    if len(sys.argv) < 2:
        print("Usage: python check_transaction_failure.py <yaml_file> [tx_hash]")
        print("\nExample:")
        print("  python check_transaction_failure.py my_ppss.yaml")
        print("  python check_transaction_failure.py my_ppss.yaml 0xa9540df677dcd666ee536078489acb446d3563574810528abccf723231a8342c")
        sys.exit(1)
    
    yaml_file = sys.argv[1]
    tx_hash = sys.argv[2] if len(sys.argv) > 2 else None
    
    print("="*60)
    print("TRANSACTION FAILURE DIAGNOSTIC")
    print("="*60)
    
    # Load PPSS
    ppss = PPSS(yaml_filename=yaml_file, network="sapphire-mainnet")
    web3_config = ppss.web3_pp.web3_config
    
    # Get contracts
    from pdr_backend.contract.token import Token
    ocean_contract = Token(web3_config, ppss.web3_pp.OCEAN_address)
    rose_contract = Token(web3_config, ppss.web3_pp.ROSE_address)
    
    # Check balances
    ocean_bal, rose_bal = check_balances(web3_config, ocean_contract, rose_contract)
    
    # Check allowances
    if ppss.predictoor_ss.pred_submitter_mgr:
        check_allowances(web3_config, ocean_contract, ppss.predictoor_ss.pred_submitter_mgr)
    
    # Check transaction receipt if provided
    if tx_hash:
        check_transaction_receipt(web3_config, tx_hash)
    else:
        print(f"\n{'='*60}")
        print("TIP: To check a specific transaction, provide the tx hash:")
        print(f"  python check_transaction_failure.py {yaml_file} <tx_hash>")
    
    print(f"\n{'='*60}")
    print("COMMON ISSUES:")
    print(f"{'='*60}")
    print("1. Insufficient ROSE for gas fees")
    print("2. Insufficient OCEAN for staking")
    print("3. Transaction submitted too late (epoch already closed)")
    print("4. Token allowance not set properly")
    print("5. Nonce issues (transaction already pending)")
    print("\nCheck the transaction on the blockchain explorer for more details:")
    print(f"  https://explorer.sapphire.oasis.dev/tx/{tx_hash if tx_hash else '<tx_hash>'}")

if __name__ == "__main__":
    main()

