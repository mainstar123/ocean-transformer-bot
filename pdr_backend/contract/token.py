from enforce_typing import enforce_types
from web3.types import TxParams, Wei as Web3Wei

from pdr_backend.contract.base_contract import BaseContract
from pdr_backend.util.currency_types import Wei


@enforce_types
class Token(BaseContract):
    def __init__(self, web3_pp, address: str):
        super().__init__(web3_pp, address, "ERC20Template3")

    def allowance(self, account, spender) -> Wei:
        return Wei(self.contract_instance.functions.allowance(account, spender).call())

    def balanceOf(self, account) -> Wei:
        return Wei(self.contract_instance.functions.balanceOf(account).call())

    def transfer(self, to: str, amount: Wei, sender, wait_for_receipt=True):
        gas_price = self.web3_pp.tx_gas_price()
        call_params = {"from": sender, "gasPrice": gas_price}
        tx = self.contract_instance.functions.transfer(
            to, int(amount.amt_wei)
        ).transact(call_params)
        if not wait_for_receipt:
            return tx
        return self.config.w3.eth.wait_for_transaction_receipt(tx)

    def approve(self, spender, amount: Wei, wait_for_receipt=True, timeout=300):
        """
        @arguments
          wait_for_receipt: If True, wait for transaction receipt. If False, return tx hash immediately.
          timeout: Timeout in seconds for waiting for receipt (default: 300 = 5 minutes)
        """
        call_params = self.web3_pp.tx_call_params()
        w3 = self.config.w3
        private_key = self.web3_pp.private_key
        if private_key is None:
            from os import getenv

            env_pk = getenv("PRIVATE_KEY")
            if env_pk:
                private_key = env_pk
                # recreate web3_config with pk so future calls have middleware
                refreshed_config = self.web3_pp.web3_config.copy_with_pk(env_pk)
                self.web3_pp.set_web3_config(refreshed_config)
                w3 = refreshed_config.w3
                call_params = self.web3_pp.tx_call_params()
        # If we have a private key, build & sign manually to work with RPCs
        if private_key:
            from_addr = w3.to_checksum_address(call_params["from"])
            nonce = w3.eth.get_transaction_count(from_addr)
            try:
                gas_limit = self.contract_instance.functions.approve(
                    spender, amount.amt_wei
                ).estimate_gas({"from": from_addr})
            except Exception:
                gas_limit = 200000
            tx_dict = (
                self.contract_instance.functions.approve(spender, amount.amt_wei)
                .build_transaction(
                    {
                        "from": from_addr,
                        "nonce": nonce,
                        "gas": gas_limit,
                        "gasPrice": call_params["gasPrice"],
                        "chainId": w3.eth.chain_id,
                    }
                )
            )
            signed_tx = w3.eth.account.sign_transaction(tx_dict, private_key)
            tx_hash = w3.eth.send_raw_transaction(signed_tx.rawTransaction)
            if not wait_for_receipt:
                return tx_hash
            return w3.eth.wait_for_transaction_receipt(tx_hash, timeout=timeout)

        # Fallback for environments that still support eth_sendTransaction
        tx = self.contract_instance.functions.approve(spender, amount.amt_wei).transact(
            call_params
        )
        if not wait_for_receipt:
            return tx
        return w3.eth.wait_for_transaction_receipt(tx, timeout=timeout)


class NativeToken:
    @enforce_types
    def __init__(self, web3_pp):
        self.web3_pp = web3_pp

    @property
    def w3(self):
        return self.web3_pp.web3_config.w3

    @property
    def name(self):
        return "ROSE"

    @enforce_types
    def balanceOf(self, account) -> Wei:
        return Wei(self.w3.eth.get_balance(account))

    @enforce_types
    def transfer(self, to: str, amount: Wei, sender, wait_for_receipt=True):
        gas_price = self.web3_pp.tx_gas_price()
        call_params: TxParams = {
            "from": sender,
            "gas": 25000,
            "value": Web3Wei(int(amount.amt_wei)),
            "gasPrice": gas_price,
            "to": to,
        }
        tx = self.w3.eth.send_transaction(transaction=call_params)

        if not wait_for_receipt:
            return tx
        return self.w3.eth.wait_for_transaction_receipt(tx)
