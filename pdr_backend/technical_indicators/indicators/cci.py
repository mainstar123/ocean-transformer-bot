import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class CCI(TechnicalIndicator):
    """
    Commodity Channel Index (CCI) technical indicator.
    Returns the CCI value normalized using sigmoid function.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the Commodity Channel Index value.

        @param:
            window - The window size for the calculation (default=20).
        """
        window = kwargs.get("window", 20)

        cci = ta.trend.CCIIndicator(
            high=self._high(),
            low=self._low(),
            close=self._close(),
            window=window
        )

        # Get CCI value
        cci_value = cci.cci()

        # Normalize using sigmoid function to bound between 0 and 1
        # CCI typically ranges from -200 to +200, sigmoid helps bound it
        import numpy as np
        normalized = 1 / (1 + np.exp(-cci_value / 100.0))

        return normalized
