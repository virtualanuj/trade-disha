"""The chart's line series."""

from tradedisha.core.indicators.series import vwap_series
from tradedisha.core.market.candles import MINUTE_MS, Candle


def test_vwap_series_is_running_close_times_volume() -> None:
    cs = [
        Candle("k", 0, 1, 1, 1, 100.0, volume=0),
        Candle("k", MINUTE_MS, 1, 1, 1, 100.0, volume=10),
        Candle("k", 2 * MINUTE_MS, 1, 1, 1, 130.0, volume=20),
    ]
    assert vwap_series(cs) == [None, 100.0, 120.0]
