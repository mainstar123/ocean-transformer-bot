import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class WILLR(TechnicalIndicator):
    """
    Williams %R technical indicator.
    Returns the Williams %R value normalized between 0 and 1.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the Williams %R value.

        @param:
            window - The window size for the calculation (default=14).
        """
        window = kwargs.get("window", 14)

        willr = ta.momentum.WilliamsRIndicator(
            high=self._high(),
            low=self._low(),
            close=self._close(),
            lbp=window
        )

        # Williams %R is typically between -100 and 0
        # Normalize to 0-1 range: (-willr - 0) / (100 - 0)
        williams_r = willr.williams_r()
        normalized = (-williams_r) / 100.0

        return normalized
