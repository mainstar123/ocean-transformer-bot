import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class MFI(TechnicalIndicator):
    """
    Money Flow Index (MFI) technical indicator.
    Returns the MFI value normalized between 0 and 1.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the Money Flow Index value.

        @param:
            window - The window size for the calculation (default=14).
        """
        window = kwargs.get("window", 14)

        mfi = ta.volume.MFIIndicator(
            high=self._high(),
            low=self._low(),
            close=self._close(),
            volume=self._volume(),
            window=window
        )

        # MFI ranges from 0 to 100, normalize to 0-1
        mfi_value = mfi.money_flow_index()
        return mfi_value / 100.0
