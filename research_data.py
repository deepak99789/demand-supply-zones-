"""Yahoo Finance data adapter for the separate research dashboard.

Yahoo's intraday history/interval coverage is provider-limited. Intraday
aggregations are built from 5-minute source candles (maximum available
history varies); daily, weekly and monthly data use daily source candles.
"""
from __future__ import annotations

from functools import lru_cache
import pandas as pd
import yfinance as yf

INTRADAY_TIMEFRAMES = [
    "5m", "10m", "15m", "30m", "45m", "60m", "75m", "90m",
    "120m", "125m", "180m", "240m", "360m", "480m", "600m",
    "720m", "960m",
]
TIMEFRAME_OPTIONS = INTRADAY_TIMEFRAMES + ["1d", "1wk", "1mo"]

INTRADAY_PERIODS = ["5d", "1mo", "3mo", "6mo"]
DAILY_PERIODS = ["1y", "2y", "5y", "10y", "max"]


def _clean_download(data: pd.DataFrame) -> pd.DataFrame:
    if data is None or data.empty:
        return pd.DataFrame()
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    data.columns = [str(c).lower().replace(" ", "_") for c in data.columns]
    needed = ["open", "high", "low", "close"]
    if not all(c in data.columns for c in needed):
        return pd.DataFrame()
    if "volume" not in data:
        data["volume"] = 0
    return data[needed + ["volume"]].dropna(subset=needed).sort_index()


@lru_cache(maxsize=96)
def _download_cached(symbol: str, interval: str, period: str) -> pd.DataFrame:
    try:
        raw = yf.download(
            symbol, period=period, interval=interval,
            auto_adjust=False, progress=False, threads=False,
            group_by="column", prepost=False,
        )
        return _clean_download(raw)
    except Exception:
        return pd.DataFrame()


def clear_data_cache():
    _download_cached.cache_clear()


def _resample_ohlcv(df: pd.DataFrame, rule: str, offset: str | None = None) -> pd.DataFrame:
    if df.empty:
        return df
    kwargs = {"label": "left", "closed": "left"}
    if offset:
        kwargs["offset"] = pd.Timedelta(offset)
    out = df.resample(rule, **kwargs).agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    })
    return out.dropna(subset=["open", "high", "low", "close"])


def fetch_timeframe(symbol: str, timeframe: str, market: str,
                    intraday_period: str = "3mo",
                    daily_period: str = "5y") -> tuple[pd.DataFrame, str]:
    """Return OHLCV and a provider/data-coverage note."""
    if timeframe not in TIMEFRAME_OPTIONS:
        return pd.DataFrame(), "Unsupported timeframe"
    if timeframe in INTRADAY_TIMEFRAMES:
        source = _download_cached(symbol, "5m", intraday_period)
        used_period = intraday_period
        if source.empty and intraday_period in {"3mo", "6mo"}:
            # Yahoo limits 5-minute history; retry a provider-safe shorter window.
            source = _download_cached(symbol, "5m", "1mo")
            used_period = "1mo fallback (Yahoo intraday history limit)"
        if source.empty:
            return source, "Yahoo Finance returned no 5-minute history"
        minutes = int(timeframe[:-1])
        offset = {"India": "9h15min", "USA": "9h30min"}.get(market)
        result = _resample_ohlcv(source, f"{minutes}min", offset)
        return result, f"Aggregated from 5-minute data; source history: {used_period}"
    daily = _download_cached(symbol, "1d", daily_period)
    if daily.empty:
        return daily, "Yahoo Finance returned no daily history"
    if timeframe == "1d":
        return daily, f"Yahoo Finance daily data; requested history: {daily_period}"
    rule = "W-FRI" if timeframe == "1wk" else "MS"
    result = _resample_ohlcv(daily, rule)
    return result, f"Aggregated from daily data; requested history: {daily_period}"


def provider_limits() -> str:
    return (
        "Data provider: Yahoo Finance via yfinance. Intraday history is limited "
        "by Yahoo and is not equally available for every symbol. Intraday "
        "timeframes are aggregated from 5-minute candles; 1m/2m are excluded "
        "because 5-minute data cannot reconstruct them. Daily/weekly/monthly "
        "timeframes use daily source candles. Provider outages, missing symbols, "
        "timezone/session alignment and corporate-action adjustments can affect results."
    )
