"""Independent, deterministic Supply/Demand pattern backtest engine.

This module does not import or modify the production pattern_engine.py.
All signals use completed candles only; zone retests occur strictly after
the zone-formation candle to avoid look-ahead bias.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable
import math
import numpy as np
import pandas as pd

PATTERNS = ("RBR", "DBR", "RBD", "DBD")
DEMAND_PATTERNS = {"RBR", "DBR"}
SUPPLY_PATTERNS = {"RBD", "DBD"}


@dataclass
class DetectionConfig:
    max_base_candles: int = 6
    min_leg_in_atr: float = 0.8
    min_leg_out_atr: float = 0.8
    max_base_range_atr: float = 2.5
    max_base_body_fraction: float = 0.60
    atr_period: int = 14


def _normalise_ohlc(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    df = frame.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(c[0]).lower() for c in df.columns]
    else:
        df.columns = [str(c).lower().replace(" ", "_") for c in df.columns]
    aliases = {"adj close": "adj_close"}
    df = df.rename(columns=aliases)
    required = ["open", "high", "low", "close"]
    if not all(c in df.columns for c in required):
        return pd.DataFrame()
    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if "volume" not in df:
        df["volume"] = 0.0
    df = df.dropna(subset=required).sort_index()
    return df[~df.index.duplicated(keep="last")]


def _atr(df: pd.DataFrame, period: int) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period, min_periods=max(3, period // 2)).mean()


def detect_zones(frame: pd.DataFrame, config: DetectionConfig | None = None) -> pd.DataFrame:
    """Detect four base formations with explicit, configurable rules.

    Leg-in direction is measured over the three candles immediately before
    the base. The first candle after the base must confirm displacement.
    The zone uses the base candle bodies for proximal and full wicks for distal.
    """
    cfg = config or DetectionConfig()
    df = _normalise_ohlc(frame)
    if len(df) < cfg.atr_period + cfg.max_base_candles + 5:
        return pd.DataFrame()
    df["atr"] = _atr(df, cfg.atr_period)
    rows = []
    n = len(df)
    i = max(cfg.atr_period + 3, 4)
    while i < n - 1:
        atr = df["atr"].iloc[i]
        if not np.isfinite(atr) or atr <= 0:
            i += 1
            continue
        # Leg-in: net move across the three completed candles before base.
        prior_close = float(df["close"].iloc[i - 1])
        anchor_close = float(df["close"].iloc[i - 4])
        leg_in_delta = prior_close - anchor_close
        if abs(leg_in_delta) < cfg.min_leg_in_atr * atr:
            i += 1
            continue
        leg_in = "Rally" if leg_in_delta > 0 else "Drop"

        chosen = None
        for base_n in range(1, cfg.max_base_candles + 1):
            end = i + base_n
            if end >= n:
                break
            base = df.iloc[i:end]
            base_range = float(base["high"].max() - base["low"].min())
            if base_range > cfg.max_base_range_atr * atr:
                continue
            ranges = (base["high"] - base["low"]).replace(0, np.nan)
            body_fraction = ((base["close"] - base["open"]).abs() / ranges).fillna(1)
            if (body_fraction > cfg.max_base_body_fraction).any():
                continue
            out = df.iloc[end]
            out_body = float(out["close"] - out["open"])
            if abs(out_body) < cfg.min_leg_out_atr * atr:
                continue
            # Require the leg-out close to leave the base in its direction.
            base_high = float(base["high"].max())
            base_low = float(base["low"].min())
            if out_body > 0 and float(out["close"]) <= base_high:
                continue
            if out_body < 0 and float(out["close"]) >= base_low:
                continue
            leg_out = "Rally" if out_body > 0 else "Drop"
            pattern = {
                ("Rally", "Rally"): "RBR",
                ("Drop", "Rally"): "DBR",
                ("Rally", "Drop"): "RBD",
                ("Drop", "Drop"): "DBD",
            }[(leg_in, leg_out)]
            chosen = (base_n, end, base, out, pattern, atr)
            break

        if chosen is None:
            i += 1
            continue

        base_n, end, base, out, pattern, atr = chosen
        body_high = float(pd.concat([base["open"], base["close"]]).max())
        body_low = float(pd.concat([base["open"], base["close"]]).min())
        if pattern in DEMAND_PATTERNS:
            proximal, distal = body_high, float(base["low"].min())
        else:
            proximal, distal = body_low, float(base["high"].max())
        if not (np.isfinite(proximal) and np.isfinite(distal) and abs(proximal - distal) > 0):
            i += base_n + 1
            continue
        rows.append({
            "pattern": pattern,
            "side": "LONG" if pattern in DEMAND_PATTERNS else "SHORT",
            "formation_time": df.index[end],
            "base_start": df.index[i],
            "base_end": df.index[end - 1],
            "base_candles": base_n,
            "proximal": proximal,
            "distal": distal,
            "zone_width": abs(proximal - distal),
            "atr_at_formation": float(atr),
            "leg_in_atr": abs(leg_in_delta) / float(atr),
            "leg_out_atr": abs(float(out["close"] - out["open"])) / float(atr),
        })
        # Move past the formation candle; do not detect overlapping bases.
        i = end + 1

    return pd.DataFrame(rows)


def simulate_zone(frame: pd.DataFrame, zone: dict, rr: float,
                  max_holding_bars: int = 500) -> dict:
    """Simulate first retest, then fixed-R target. Conservative SL-first tie."""
    df = _normalise_ohlc(frame)
    if df.empty:
        return {"outcome": "NO_DATA", "r_multiple": np.nan}
    formation_time = zone["formation_time"]
    try:
        start = int(df.index.searchsorted(formation_time, side="right"))
    except Exception:
        return {"outcome": "NO_DATA", "r_multiple": np.nan}
    proximal, distal = float(zone["proximal"]), float(zone["distal"])
    side = zone["side"]
    risk = abs(proximal - distal)
    if risk <= 0 or start >= len(df):
        return {"outcome": "NO_FUTURE_DATA", "r_multiple": np.nan}

    entry_i = None
    for j in range(start, len(df)):
        bar = df.iloc[j]
        if side == "LONG":
            # Zone invalidated before first entry.
            if float(bar["low"]) <= distal:
                return {"outcome": "INVALID_BEFORE_ENTRY", "r_multiple": 0.0,
                        "entry_time": pd.NaT, "exit_time": df.index[j]}
            if float(bar["low"]) <= proximal and float(bar["high"]) >= proximal:
                entry_i = j
                break
        else:
            if float(bar["high"]) >= distal:
                return {"outcome": "INVALID_BEFORE_ENTRY", "r_multiple": 0.0,
                        "entry_time": pd.NaT, "exit_time": df.index[j]}
            if float(bar["high"]) >= proximal and float(bar["low"]) <= proximal:
                entry_i = j
                break
    if entry_i is None:
        return {"outcome": "NO_RETEST", "r_multiple": np.nan,
                "entry_time": pd.NaT, "exit_time": pd.NaT}

    entry = proximal
    stop = distal
    target = entry + rr * risk if side == "LONG" else entry - rr * risk
    last_i = min(len(df), entry_i + max_holding_bars)
    for j in range(entry_i, last_i):
        bar = df.iloc[j]
        if side == "LONG":
            hit_sl = float(bar["low"]) <= stop
            hit_tp = float(bar["high"]) >= target
        else:
            hit_sl = float(bar["high"]) >= stop
            hit_tp = float(bar["low"]) <= target
        if hit_sl:  # Conservative when both levels are touched in one candle.
            return {"outcome": "SL", "r_multiple": -1.0,
                    "entry_time": df.index[entry_i], "exit_time": df.index[j],
                    "entry": entry, "stop": stop, "target": target}
        if hit_tp:
            return {"outcome": "TP", "r_multiple": float(rr),
                    "entry_time": df.index[entry_i], "exit_time": df.index[j],
                    "entry": entry, "stop": stop, "target": target}
    return {"outcome": "OPEN" if last_i == len(df) else "TIME_EXIT",
            "r_multiple": 0.0 if last_i < len(df) else np.nan,
            "entry_time": df.index[entry_i], "exit_time": df.index[last_i - 1],
            "entry": entry, "stop": stop, "target": target}


def _max_drawdown(r_values: Iterable[float]) -> float:
    vals = pd.Series(list(r_values), dtype=float).fillna(0.0)
    if vals.empty:
        return 0.0
    equity = vals.cumsum()
    peak = equity.cummax()
    return float((equity - peak).min())


def summarize_trades(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {"trades": 0, "wins": 0, "losses": 0, "timeouts": 0, "win_rate_pct": np.nan,
                "net_r": 0.0, "profit_factor": np.nan, "expectancy_r": np.nan,
                "max_drawdown_r": 0.0}
    closed = trades[trades["outcome"].isin(["TP", "SL", "TIME_EXIT"])].copy()
    if "entry_time" in closed.columns:
        closed = closed.sort_values("entry_time")
    if closed.empty:
        return {"trades": 0, "wins": 0, "losses": 0, "timeouts": 0, "win_rate_pct": np.nan,
                "net_r": 0.0, "profit_factor": np.nan, "expectancy_r": np.nan,
                "max_drawdown_r": 0.0}
    r = pd.to_numeric(closed["r_multiple"], errors="coerce").fillna(0.0)
    wins = int((closed["outcome"] == "TP").sum())
    losses = int((closed["outcome"] == "SL").sum())
    timeouts = int((closed["outcome"] == "TIME_EXIT").sum())
    gross_profit = float(r[r > 0].sum())
    gross_loss = abs(float(r[r < 0].sum()))
    pf = gross_profit / gross_loss if gross_loss > 0 else (math.inf if gross_profit > 0 else np.nan)
    return {"trades": int(len(closed)), "wins": wins, "losses": losses, "timeouts": timeouts,
            "win_rate_pct": wins / len(closed) * 100,
            "net_r": float(r.sum()), "profit_factor": pf,
            "expectancy_r": float(r.mean()), "max_drawdown_r": _max_drawdown(r)}


def run_backtest(frame: pd.DataFrame, symbol: str, market: str, timeframe: str,
                 rr_values=(1.0, 2.0, 3.0), config: DetectionConfig | None = None,
                 max_holding_bars: int = 500):
    zones = detect_zones(frame, config)
    if zones.empty:
        return zones, pd.DataFrame(), pd.DataFrame()
    trade_rows = []
    for zone in zones.to_dict("records"):
        for rr in rr_values:
            result = simulate_zone(frame, zone, float(rr), max_holding_bars=max_holding_bars)
            trade_rows.append({
                "market": market, "symbol": symbol, "timeframe": timeframe,
                **zone, "rr_target": float(rr), **result,
            })
    trades = pd.DataFrame(trade_rows)
    summaries = []
    for (pattern, rr), group in trades.groupby(["pattern", "rr_target"], dropna=False):
        metrics = summarize_trades(group)
        summaries.append({"market": market, "symbol": symbol, "timeframe": timeframe,
                          "pattern": pattern, "rr_target": rr,
                          "zones_found": int((zones["pattern"] == pattern).sum()),
                          **metrics})
    return zones, trades, pd.DataFrame(summaries)
