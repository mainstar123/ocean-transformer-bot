import pandas as pd
import ta
from pdr_backend.technical_indicators.technical_indicator import TechnicalIndicator


class OBV(TechnicalIndicator):
    """
    On Balance Volume (OBV) technical indicator.
    Returns the OBV value normalized by cumulative volume.
    """

    def calculate(self, *args, **kwargs) -> pd.Series:
        """
        Calculates the On Balance Volume value.

        @param:
            None - OBV doesn't use a window parameter.
        """
        obv = ta.volume.OnBalanceVolumeIndicator(
            close=self._close(),
            volume=self._volume()
        )

        # Get OBV value
        obv_value = obv.on_balance_volume()

        # Normalize by dividing by cumulative volume to get relative measure
        cumulative_volume = self._volume().cumsum()

        # Avoid division by zero
        normalized = obv_value / cumulative_volume.replace(0, 1)

        return normalized
