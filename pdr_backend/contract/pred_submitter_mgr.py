import logging
import time
from typing import List

from enforce_typing import enforce_types
from requests.exceptions import HTTPError

from pdr_backend.contract.base_contract import BaseContract
from pdr_backend.ppss.web3_pp import Web3PP
from pdr_backend.util.currency_types import Wei
from pdr_backend.util.time_types import UnixTimeS

logger = logging.getLogger("pred_submitter_mgr")


@enforce_types
def _wait_for_tx_receipt_with_retry(w3, tx_hash, max_retries: int = 5, timeout: int = 300):
    """
    Wait for transaction receipt with retry logic for rate limiting (429 errors).
    
    @arguments
      w3 -- Web3 instance
      tx_hash -- Transaction hash
      max_retries -- Maximum number of retry attempts
      timeout -- Timeout in seconds for each wait attempt (default: 300 = 5 minutes)
    
    @return
      receipt -- Transaction receipt
    """
    for attempt in range(max_retries):
        try:
            return w3.eth.wait_for_transaction_receipt(tx_hash, timeout=timeout)
        except HTTPError as e:
            # Check if it's a 429 error
            is_429 = False
            if hasattr(e, 'response') and e.response is not None:
                is_429 = e.response.status_code == 429
            else:
                # Check error message as fallback
                error_str = str(e)
                is_429 = "429" in error_str or "Too Many Requests" in error_str
            
            if is_429:
                if attempt < max_retries - 1:
                    # Exponential backoff: 2^attempt seconds, max 60 seconds
                    wait_time = min(2 ** attempt, 60)
                    logger.warning(
                        "Rate limited (429) on transaction receipt wait. "
                        "Retrying in %d seconds (attempt %d/%d)...",
                        wait_time, attempt + 1, max_retries
                    )
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(
                        "Rate limited (429) after %d attempts. Giving up.",
                        max_retries
                    )
                    raise
            else:
                # Not a 429 error, re-raise immediately
                raise
        except Exception as e:
            # Check if it's a wrapped HTTPError with 429
            error_str = str(e)
            if "429" in error_str or "Too Many Requests" in error_str:
                if attempt < max_retries - 1:
                    wait_time = min(2 ** attempt, 60)
                    logger.warning(
                        "Rate limited (429) on transaction receipt wait. "
                        "Retrying in %d seconds (attempt %d/%d)...",
                        wait_time, attempt + 1, max_retries
                    )
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(
                        "Rate limited (429) after %d attempts. Giving up.",
                        max_retries
                    )
                    raise
            else:
                # Different error, re-raise immediately
                raise
    
    # Should never reach here, but just in case
    return w3.eth.wait_for_transaction_receipt(tx_hash)


@enforce_types
class PredSubmitterMgr(BaseContract):
    def __init__(self, web3_pp: Web3PP, address: str):
        """
        @arguments
          web3_pp -- Web3 provider for interacting with the blockchain
          address -- address of PredSubmitterMgr contract
        """
        super().__init__(web3_pp, address, "PredSubmitterMgr")

    def pred_submitter_up_address(self) -> str:
        """
        @return
          address -- str, address of upward pred submitter contract
        """
        try:
            return self.contract_instance.functions.instanceUp().call()
        except Exception as e:
            # Check if contract has code
            code = self.config.w3.eth.get_code(self.contract_address)
            if not code or code == b'':
                raise ValueError(
                    f"Contract at {self.contract_address} has no code. "
                    f"Contract may not be deployed or address is incorrect."
                ) from e
            raise ValueError(
                f"Failed to call instanceUp() on contract {self.contract_address}. "
                f"Contract may not have this function or RPC connection issue. "
                f"Original error: {str(e)}"
            ) from e

    def pred_submitter_down_address(self) -> str:
        """
        @return
         address -- address of downward pred submitter contract
        """
        return self.contract_instance.functions.instanceDown().call()

    def claim_dfrewards(
        self, token_addr: str, dfrewards_addr: str, wait_for_receipt: bool = True
    ):
        """
        @description
          Claims DF rewards for the given token from the DFRewards contract

        @arguments
          token_addr -- address of token contract
          dfrewards_addr -- address of DFRewards contract
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt
        """
        call_params = self.web3_pp.tx_call_params()
        tx = self.contract_instance.functions.claimDFRewards(
            token_addr, dfrewards_addr
        ).transact(call_params)

        if not wait_for_receipt:
            return tx

        return _wait_for_tx_receipt_with_retry(self.config.w3, tx)

    def submit_prediction(
        self,
        stakes_up: List[Wei],
        stakes_down: List[Wei],
        feed_addrs: List[str],
        epoch: UnixTimeS,
        wait_for_receipt: bool = True,
    ):
        """
        @description
          Submits predictions for both upward and downward instances.

        @arguments
          stakes_up -- stakes for upward predictions
          stakes_down -- stakes for downward predictions
          feed_addrs -- addresses of tje feeds for predictions
          epoch -- epoch start time for the predictions
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt
        """
        stakes_up_wei = [s.amt_wei for s in stakes_up]
        stakes_down_wei = [s.amt_wei for s in stakes_down]
        if self.config.is_sapphire:
            _, tx = self.send_encrypted_tx(
                "submit", [stakes_up_wei, stakes_down_wei, feed_addrs, epoch]
            )
        else:
            call_params = self.web3_pp.tx_call_params()
            tx = self.contract_instance.functions.submit(
                stakes_up_wei, stakes_down_wei, feed_addrs, epoch
            ).transact(call_params)
        if not wait_for_receipt:
            return tx

        return _wait_for_tx_receipt_with_retry(self.config.w3, tx)

    def get_payout(
        self,
        epochs: List[UnixTimeS],
        feed_addrs: List[str],
        wait_for_receipt: bool = True,
    ):
        """
        @description
          Claims payouts for given list of epochs,
          for both upward and downward predictions.

        @arguments
          epochs -- epoch timestamps for the predictions to claim payouts for
          feed_addrs -- addresses of the feeds for which to claim payouts
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt.
        """
        call_params = self.web3_pp.tx_call_params()
        tx = self.contract_instance.functions.getPayout(epochs, feed_addrs).transact(
            call_params
        )

        if not wait_for_receipt:
            return tx

        return _wait_for_tx_receipt_with_retry(self.config.w3, tx)

    def transfer_erc20(
        self,
        token_addr: str,
        to_addr: str,
        amount: Wei,
        wait_for_receipt: bool = True,
    ):
        """
        @description
          Transfers any ERC20 token from this contract to another address

        @arguments
          token_addr -- address of the ERC20 token contract
          to_addr -- address of the recipient
          amount -- # tokens to transfer
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt
        """
        call_params = self.web3_pp.tx_call_params()
        tx = self.contract_instance.functions.transferERC20(
            token_addr, to_addr, amount.amt_wei
        ).transact(call_params)

        if not wait_for_receipt:
            return tx

        return self.config.w3.eth.wait_for_transaction_receipt(tx)

    def version(self) -> str:
        """
        @return
          version -- version of the PredSubmitterMgr contract
        """
        return self.contract_instance.functions.version().call()

    def approve_ocean(
        self,
        feed_addrs: List[str],
        wait_for_receipt: bool = True,
    ):
        """
        @description
          Approves infinite OCEAN tokens from the instances to the feeds

        @arguments
          feed_addrs -- addresses of the feeds to approve tokens for
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt
        """
        call_params = self.web3_pp.tx_call_params()
        tx = self.contract_instance.functions.approveOcean(feed_addrs).transact(
            call_params
        )

        if not wait_for_receipt:
            return tx

        # Use retry logic for rate limiting (429 errors)
        return _wait_for_tx_receipt_with_retry(self.config.w3, tx)

    def transfer(self, wait_for_receipt: bool = True):
        """
        @description
          Transfers native tokens from this contract to the owner

        @arguments
          wait_for_receipt -- if True, waits for the tx receipt

        @return
          tx -- tx hash if wait_for_receipt is False, else the tx receipt
        """
        call_params = self.web3_pp.tx_call_params()
        tx = self.contract_instance.functions.transfer().transact(call_params)

        if not wait_for_receipt:
            return tx

        return _wait_for_tx_receipt_with_retry(self.config.w3, tx)
