import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class BBANDS(TechnicalIndicator):
    """
    Bollinger Bands technical indicator.
    Returns the percentage distance from the middle band (basis) as the signal.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the Bollinger Bands percentage distance from basis.

        @param:
            window - The window size for the moving average (default=20).
            window_dev - The standard deviation multiplier (default=2).
        """
        window = kwargs.get("window", 20)
        window_dev = kwargs.get("window_dev", 2)

        bbands = ta.volatility.BollingerBands(
            close=self._close(), window=window, window_dev=window_dev
        )

        # Return percentage distance from middle band (basis)
        # This gives a normalized signal between -1 and 1
        basis = bbands.bollinger_mavg()
        close = self._close()

        # Calculate percentage distance from basis
        pct_distance = (close - basis) / basis

        return pct_distance
