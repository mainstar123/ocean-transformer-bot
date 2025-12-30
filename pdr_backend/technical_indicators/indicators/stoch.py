import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class STOCH(TechnicalIndicator):
    """
    Stochastic Oscillator technical indicator.
    Returns the %K line normalized between 0 and 1.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the Stochastic Oscillator %K value.

        @param:
            window - The window size for the %K calculation (default=14).
            smooth_window - The smoothing window for %K (default=3).
        """
        window = kwargs.get("window", 14)
        smooth_window = kwargs.get("smooth_window", 3)

        stoch = ta.momentum.StochasticOscillator(
            high=self._high(),
            low=self._low(),
            close=self._close(),
            window=window,
            smooth_window=smooth_window
        )

        # Return %K line normalized between 0 and 1
        stoch_k = stoch.stoch()
        return stoch_k / 100.0  # Normalize to 0-1 range
