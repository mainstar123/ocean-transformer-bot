from typing import Optional

from enforce_typing import enforce_types

from pdr_backend.util.strutil import StrMixin


@enforce_types
class WalletManagerSS(StrMixin):
    __STR_OBJDIR__ = ["d"]

    def __init__(self, d: dict):
        """d -- yaml_dict["wallet_manager_ss"]"""
        self.d = d

    @property
    def enabled(self) -> bool:
        """Whether wallet management is enabled"""
        return self.d.get("enabled", False)

    @property
    def min_balance_OCEAN(self) -> float:
        """Minimum OCEAN balance to maintain in first account"""
        return float(self.d.get("min_balance_OCEAN", 2000.0))

    @property
    def second_account(self) -> Optional[str]:
        """Address of second account to receive excess rewards"""
        return self.d.get("second_account", None)

    @property
    def auto_transfer(self) -> bool:
        """Whether to automatically transfer excess after payouts"""
        return self.d.get("auto_transfer", True)

