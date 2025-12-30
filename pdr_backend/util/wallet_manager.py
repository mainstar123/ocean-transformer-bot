"""
Wallet Manager: Automatically transfer excess OCEAN rewards to second account
after payouts, maintaining minimum balance in first account for bot operations.
"""
import logging
import os
from typing import Optional

from enforce_typing import enforce_types
from eth_account import Account

from pdr_backend.contract.token import Token
from pdr_backend.ppss.ppss import PPSS
from pdr_backend.ppss.wallet_manager_ss import WalletManagerSS
from pdr_backend.util.constants import OCEAN_TOKEN_ADDRS
from pdr_backend.util.currency_types import Eth

logger = logging.getLogger("wallet_manager")


@enforce_types
def manage_wallet_balance(ppss: PPSS) -> Optional[str]:
    """
    Check wallet balance after payout and transfer excess to second account.
    
    @arguments
      ppss -- PPSS configuration object
    
    @return
      tx_hash -- Transaction hash if transfer occurred, None otherwise
    """
    wallet_ss: WalletManagerSS = ppss.wallet_manager_ss  # type: ignore[attr-defined]
    
    if not wallet_ss.enabled:
        return None
    
    if not wallet_ss.auto_transfer:
        logger.info("Wallet manager: auto_transfer disabled, skipping")
        return None
    
    second_account = wallet_ss.second_account
    if not second_account:
        logger.warning("Wallet manager: second_account not configured, skipping transfer")
        return None
    
    min_balance = wallet_ss.min_balance_OCEAN
    web3_pp = ppss.web3_pp
    w3 = web3_pp.web3_config.w3
    
    # Get first account - ALWAYS use account address from private key (not owner_addrs from config)
    # owner_addrs in config is for OPF deployer, not the user's wallet
    first_account = None
    
    # Method 1: Try to get account from web3_config (set when private key is provided)
    if hasattr(web3_pp.web3_config, 'account') and web3_pp.web3_config.account:
        try:
            first_account = web3_pp.web3_config.account.address
            logger.info("Wallet manager: Using account address from private key: %s", first_account)
        except (AttributeError, TypeError):
            pass
    
    # Method 2: Try to get owner from web3_config
    if not first_account and hasattr(web3_pp.web3_config, 'owner') and web3_pp.web3_config.owner:
        try:
            first_account = web3_pp.web3_config.owner
            logger.info("Wallet manager: Using owner address from web3_config: %s", first_account)
        except (AttributeError, TypeError):
            pass
    
    # Method 3: Derive address directly from PRIVATE_KEY environment variable
    if not first_account:
        private_key = os.getenv("PRIVATE_KEY")
        if private_key:
            try:
                account = Account.from_key(private_key)
                first_account = account.address
                logger.info("Wallet manager: Derived account address from PRIVATE_KEY env var: %s", first_account)
            except Exception as e:
                logger.warning("Wallet manager: Failed to derive address from PRIVATE_KEY: %s", e)
    
    # Method 4: Read PRIVATE_KEY directly from pdr_config.env file (fallback if env var not set)
    if not first_account:
        try:
            # Try to find pdr_config.env in current directory or parent directories
            import pathlib
            current_dir = pathlib.Path.cwd()
            config_file = current_dir / "pdr_config.env"
            
            if not config_file.exists():
                # Try parent directory (in case we're in a subdirectory)
                config_file = current_dir.parent / "pdr_config.env"
            
            if config_file.exists():
                with open(config_file, 'r') as f:
                    for line in f:
                        if line.startswith('PRIVATE_KEY=') and not line.strip().startswith('#'):
                            private_key = line.split('=', 1)[1].strip()
                            if private_key:
                                account = Account.from_key(private_key)
                                first_account = account.address
                                logger.info("Wallet manager: Derived account address from pdr_config.env file: %s", first_account)
                                break
        except Exception as e:
            logger.debug("Wallet manager: Failed to read PRIVATE_KEY from pdr_config.env: %s", e)
    
    # Last resort: use owner property (but this might fall back to owner_addrs - NOT what we want!)
    if not first_account:
        first_account = web3_pp.owner
        logger.warning(
            "Wallet manager: Using fallback owner address: %s (This is likely wrong - check PRIVATE_KEY is set in environment!)",
            first_account
        )
    
    if not first_account:
        logger.warning("Wallet manager: Owner address not available, skipping transfer")
        return None
    
    logger.info(
        "Wallet manager: First account address: %s",
        first_account
    )
    
    # Checksum all addresses
    first_account = w3.to_checksum_address(first_account)
    second_account = w3.to_checksum_address(second_account)
    
    # Get OCEAN token address for current network
    chain_id = web3_pp.web3_config.w3.eth.chain_id
    ocean_address = OCEAN_TOKEN_ADDRS.get(chain_id)
    if not ocean_address:
        logger.warning(
            "Wallet manager: OCEAN token address not found for chain_id %s, skipping",
            chain_id
        )
        return None
    
    # Checksum OCEAN token address
    ocean_address = w3.to_checksum_address(ocean_address)
    
    # Ensure web3_config is initialized with private key for transaction signing
    # This must be done BEFORE creating the Token instance
    needs_reinit = not hasattr(web3_pp.web3_config, 'account') or not web3_pp.web3_config.account
    if needs_reinit:
        # Re-initialize web3_config with private key if not already set
        private_key = os.getenv("PRIVATE_KEY")
        if not private_key:
            # Try reading from file
            try:
                import pathlib
                current_dir = pathlib.Path.cwd()
                config_file = current_dir / "pdr_config.env"
                if not config_file.exists():
                    config_file = current_dir.parent / "pdr_config.env"
                if config_file.exists():
                    with open(config_file, 'r') as f:
                        for line in f:
                            if line.startswith('PRIVATE_KEY=') and not line.strip().startswith('#'):
                                private_key = line.split('=', 1)[1].strip()
                                break
            except Exception:
                pass
        
        if private_key:
            # Re-initialize web3_config with private key to set up signing middleware
            from pdr_backend.util.web3_config import Web3Config
            web3_pp._web3_config = Web3Config(web3_pp.rpc_url, private_key)
            logger.info("Wallet manager: Re-initialized web3_config with private key for transaction signing")
            # Update w3 reference to use the new config
            w3 = web3_pp.web3_config.w3
    
    # Debug logging
    logger.info(
        "Wallet manager: Checking balance for first account: %s",
        first_account
    )
    logger.info(
        "Wallet manager: Using OCEAN token address: %s (chain_id: %s)",
        ocean_address,
        chain_id
    )
    
    # Get current balance (create Token AFTER ensuring web3_config is initialized)
    ocean_token = Token(web3_pp, ocean_address)
    balance_wei = ocean_token.balanceOf(first_account)
    balance_eth = balance_wei.to_eth()
    balance_OCEAN = balance_eth.amt_eth
    
    logger.info(
        "Wallet manager: First account balance: %.4f OCEAN (min: %.4f OCEAN)",
        balance_OCEAN,
        min_balance
    )
    
    # Check if excess exists
    if balance_OCEAN <= min_balance:
        logger.info(
            "Wallet manager: Balance (%.4f) <= min (%.4f), no transfer needed",
            balance_OCEAN,
            min_balance
        )
        return None
    
    # Calculate excess to transfer
    excess = balance_OCEAN - min_balance
    # Keep a small buffer for gas (0.1 OCEAN)
    gas_buffer = 0.1
    transfer_amount = excess - gas_buffer
    
    if transfer_amount <= 0:
        logger.info(
            "Wallet manager: Excess (%.4f) after gas buffer too small, skipping transfer",
            excess
        )
        return None
    
    logger.info(
        "Wallet manager: Transferring %.4f OCEAN to second account %s",
        transfer_amount,
        second_account
    )
    
    try:
        # Always recreate Token instance before transfer to ensure it uses the latest web3_config
        # This is important because web3_config might have been re-initialized with private key
        ocean_token = Token(web3_pp, ocean_address)
        if needs_reinit:
            logger.info("Wallet manager: Recreated Token instance with updated web3_config for transfer")
        
        # Verify middleware is set up
        if hasattr(ocean_token.config, 'account') and ocean_token.config.account:
            logger.info("Wallet manager: Token has account and signing middleware configured")
        else:
            logger.warning("Wallet manager: Token does not have account - transaction may fail!")
        
        # Transfer excess to second account
        transfer_amount_eth = Eth(transfer_amount)
        transfer_amount_wei = transfer_amount_eth.to_wei()
        
        # Build and sign transaction manually to ensure it works with public RPC
        # Public RPCs don't support eth_sendTransaction, so we must sign locally and use send_raw_transaction
        w3 = ocean_token.config.w3
        
        # Get account for signing - must have private key
        if not hasattr(ocean_token.config, 'account') or not ocean_token.config.account:
            # Try to get account from the re-initialized web3_config
            if hasattr(web3_pp.web3_config, 'account') and web3_pp.web3_config.account:
                account = web3_pp.web3_config.account
            else:
                raise ValueError("Account not available - cannot sign transaction. PRIVATE_KEY must be set.")
        else:
            account = ocean_token.config.account
        
        logger.info("Wallet manager: Using account %s for transaction signing", account.address)
        
        # Build the transaction
        gas_price = web3_pp.tx_gas_price()
        nonce = w3.eth.get_transaction_count(first_account)
        
        logger.info("Wallet manager: Building transaction (nonce: %s, gas_price: %s)", nonce, gas_price)
        
        # Build transaction
        transaction = ocean_token.contract_instance.functions.transfer(
            second_account, int(transfer_amount_wei.amt_wei)
        ).build_transaction({
            'from': first_account,
            'gasPrice': gas_price,
            'nonce': nonce,
        })
        
        # Sign transaction
        logger.info("Wallet manager: Signing transaction...")
        signed_txn = account.sign_transaction(transaction)
        
        # Send raw transaction
        logger.info("Wallet manager: Sending raw transaction...")
        tx_hash = w3.eth.send_raw_transaction(signed_txn.rawTransaction)
        logger.info("Wallet manager: Transaction sent. TX hash: %s", tx_hash.hex())
        
        # Wait for receipt
        logger.info("Wallet manager: Waiting for transaction receipt...")
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
        
        if receipt["status"] == 1:
            tx_hash = receipt["transactionHash"].hex()
            logger.info(
                "Wallet manager: Successfully transferred %.4f OCEAN to %s. TX: %s",
                transfer_amount,
                second_account,
                tx_hash
            )
            
            # Verify new balance
            new_balance_wei = ocean_token.balanceOf(first_account)
            new_balance_eth = new_balance_wei.to_eth()
            logger.info(
                "Wallet manager: New first account balance: %.4f OCEAN",
                new_balance_eth.amt_eth
            )
            
            return tx_hash
        else:
            logger.error(
                "Wallet manager: Transfer transaction failed. TX: %s",
                receipt["transactionHash"].hex()
            )
            return None
            
    except Exception as e:
        logger.error("Wallet manager: Error during transfer: %s", e, exc_info=True)
        return None

