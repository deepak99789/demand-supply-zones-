"""
alert_bot_us.py - 🇺🇸 NASDAQ 100 Stocks 24x7 Alert Bot
REAL DATA - Supported yfinance timeframes
"""

import os
import sys
import json
import datetime as dt
import logging
import time

from scanner_fetch import iter_symbol_frames

import pandas as pd
import yfinance as yf

from pattern_engine import run_full_pipeline, detect_live_touch_events
from telegram_utils import send_telegram_message, send_telegram_photo
from alert_common import alert_key, build_alert_text, render_zone_chart, ALERT_ICONS
from daily_reporting import ReportLedger

# ==========================================================================
# ⚙️ CONFIG - SUPPORTED TIMEFRAMES (REAL DATA)
# ==========================================================================

from alert_timeframes import US_INTERVALS, CUSTOM_INTERVAL_MINUTES, resample_custom_timeframe

INTERVALS = US_INTERVALS

TICKERS = [
    "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "NVDA", "META",
    "TSLA", "NFLX", "ADBE", "CRM", "ORCL", "CSCO", "INTC",
    "AMD", "QCOM", "TXN", "AVGO", "MU", "PLTR", "SNOW",
    "CRWD", "PANW", "FTNT", "DDOG", "MDB", "TEAM", "NET",
    "NOW", "ADSK", "CDNS", "SNPS", "NXPI", "MCHP", "ADI",
    "MRVL", "ANET", "SMCI", "ON", "LRCX", "KLAC", "AMAT",
    "DELL", "HPQ", "HPE", "NTAP", "STX", "WDC", "TER", "ENTG",
    "V", "MA", "PYPL", "COIN", "BLK", "AXP", "SCHW", "SPGI",
    "JNJ", "PFE", "MRK", "UNH", "ABBV", "LLY", "GILD", "AMGN",
    "VRTX", "REGN", "MRNA", "ISRG", "DHR", "TMO", "ABT", "MDT",
    "SYK", "BSX", "PG", "KO", "PEP", "WMT", "COST", "HD",
    "MCD", "SBUX", "NKE", "DIS", "TGT", "LOW", "XOM", "CVX",
    "COP", "EOG", "OXY", "PSX", "GE", "CAT", "BA", "RTX",
    "LMT", "HON"
]

YF_INTERVAL_MAP = {
    "5m": "5m", "15m": "15m", "30m": "30m",
    "60m": "60m", "90m": "90m",
    "1d": "1d", "5d": "5d", "1wk": "1wk", "1mo": "1mo", "3mo": "3mo"
}

PERIOD = "1mo"
ATR_LENGTH = 14
ATR_MULTIPLIER = 0.35
RR_TARGET = 3.0
PRE_ENTRY_MULT = 1.5
BASE_COUNT_FILTER = "1"
MAX_BASE_COUNT = 1
PROXIMAL_METHOD = "Wick to Wick"
ONLY_LATEST_BAR = True
DEBOUNCE_SECONDS = 3600
BATCH_SIZE = 5

STATE_FILE = "alert_state_us.json"
MAX_STATE_KEYS = 5000

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("alert_bot_us.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID_US", "")

PERIOD_LADDER = ["1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"]

RUN_CACHE = set()

def is_duplicate_in_run(tkr: str, itv: str, event: dict) -> bool:
    z = event["zone"]
    key = f"{tkr}|{itv}|{int(z.proximal)}"
    if key in RUN_CACHE:
        return True
    RUN_CACHE.add(key)
    return False


def get_yf_interval(itv: str) -> str:
    return YF_INTERVAL_MAP.get(itv, itv)


def fetch_smart(tkr: str, itv: str, requested_period: str, custom_source_cache=None) -> pd.DataFrame:
    if itv in CUSTOM_INTERVAL_MINUTES:
        # Custom Telegram timeframes use the same real 5-minute OHLC source
        # and exchange-session alignment as the Streamlit dashboard.
        # Reuse one 5-minute source download for every custom timeframe
        # of this ticker during the current scan run.
        cache = custom_source_cache if custom_source_cache is not None else {}
        cache_key = (tkr, requested_period)
        if cache_key not in cache:
            try:
                base_df = yf.download(
                    tkr, interval="5m", period=requested_period,
                    progress=False, auto_adjust=False, threads=False,
                )
            except Exception as exc:
                logger.warning("5m source failed for %s: %s", tkr, exc)
                base_df = pd.DataFrame()
            if not base_df.empty and isinstance(base_df.columns, pd.MultiIndex):
                base_df.columns = base_df.columns.get_level_values(0)
            if not base_df.empty:
                base_df = base_df[["Open", "High", "Low", "Close"]].dropna()
            cache[cache_key] = base_df.copy()
        base_df = cache[cache_key]
        return resample_custom_timeframe(base_df.copy(), tkr, itv)

    yf_interval = get_yf_interval(itv)
    idx = PERIOD_LADDER.index(requested_period) if requested_period in PERIOD_LADDER else 0
    for cand in [PERIOD_LADDER[i] for i in range(idx, -1, -1)]:
        try:
            df = yf.download(tkr, interval=yf_interval, period=cand, progress=False, auto_adjust=False, threads=False)
        except Exception:
            continue
        if df.empty:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[["Open", "High", "Low", "Close"]].dropna()
        if not df.empty:
            return df
    return pd.DataFrame()


def load_state() -> set:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                data = json.load(f)
                if isinstance(data, list):
                    return set(data)
                return set()
        except Exception:
            return set()
    return set()


def save_state(keys: set) -> None:
    keys_list = list(keys)[-MAX_STATE_KEYS:]
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(keys_list, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        logger.info(f"✅ State saved: {len(keys_list)} keys")
    except Exception as e:
        logger.error(f"❌ Error saving state: {e}")


def should_send_alert(key: str, sent_keys: set, last_alert_time: dict) -> bool:
    if key in sent_keys:
        return False
    if key in last_alert_time:
        if time.time() - last_alert_time[key] < DEBOUNCE_SECONDS:
            return False
    return True


def is_duplicate_with_tolerance(tkr: str, itv: str, event: dict, sent_keys: set) -> bool:
    z = event["zone"]
    for key in sent_keys:
        parts = key.split("|")
        if len(parts) >= 3:
            saved_tkr = parts[0]
            saved_itv = parts[1]
            try:
                saved_prox = int(float(parts[2]))
            except (ValueError, IndexError):
                continue
            if saved_tkr == tkr and saved_itv == itv and abs(saved_prox - int(z.proximal)) < 2:
                return True
    return False


def main():
    global RUN_CACHE
    RUN_CACHE = set()
    
    logger.info("=" * 60)
    logger.info("🇺🇸 NASDAQ 100 SCANNER STARTED (REAL DATA)")
    logger.info(f"📊 Total Symbols: {len(TICKERS)}")
    logger.info(f"📊 Total Timeframes: {len(INTERVALS)}")
    logger.info(f"📌 Timeframes: {INTERVALS}")
    logger.info("=" * 60)
    
    if not BOT_TOKEN or not CHAT_ID:
        logger.error("❌ TELEGRAM credentials missing.")
        sys.exit(1)

    sent_keys = load_state()
    last_alert_time = {}
    new_count = 0
    total_events = 0
    total_zones = 0
    pending_alerts = []
    report_ledger = ReportLedger('us')

    custom_source_cache = {}

    for tkr, ticker_frames in iter_symbol_frames(
        TICKERS, INTERVALS, fetch_smart, PERIOD, custom_source_cache,
        max_workers=4,
    ):
        for itv in INTERVALS:
            df = ticker_frames[itv]
            if df.empty:
                continue
            
            try:
                # Keep the live candle separate: closed candles may create zones,
                # while a live candle can trigger an immediate zone-touch alert.
                if len(df) < 2:
                    continue
                live_candle = df.iloc[-1].copy()
                df = df.iloc[:-1].copy()

                result = run_full_pipeline(df, atr_length=ATR_LENGTH, atr_multiplier=ATR_MULTIPLIER,
                                           rr_target=RR_TARGET, pre_entry_mult=PRE_ENTRY_MULT,
                                           base_count_filter=BASE_COUNT_FILTER,
                                           max_base_count=MAX_BASE_COUNT,
                                           proximal_method=PROXIMAL_METHOD,
                                           base_range_max_legin=True,
                                           legout_must_respect_base_distal=True,
                                           legin_must_strictly_exceed_base=True,
                                           legout_open_within_legin_range=True,
                                           telegram_first_legout_only_rules=True,
                                           candle_behind_legin=True)
            except Exception as e:
                logger.error(f"❌ Error: {e}")
                continue

            report_ledger.record_scan(tkr, itv, df, result)
            events = result.events
            total_events += len(events)
            total_zones += len(result.all_zones)
            
            if ONLY_LATEST_BAR:
                last_bar = len(df) - 1
                events = [e for e in events if e["bar"] == last_bar]

            # Zone formation stays close-confirmed; touch alerts use the live candle.
            # Closed-bar entry events remain as a fallback if a scan missed the live touch.
            live_events = detect_live_touch_events(result, live_candle, len(df))
            events.extend(live_events)
            alert_df = pd.concat([df, live_candle.to_frame().T])
            
            for e in events:
                if is_duplicate_in_run(tkr, itv, e):
                    logger.info(f"  ⏭️ Skipping duplicate in run: {tkr} {itv} {e['type']}")
                    continue
                
                key = alert_key(tkr, itv, e)
                
                if is_duplicate_with_tolerance(tkr, itv, e, sent_keys):
                    logger.info(f"  ⏭️ Skipping duplicate (state): {key}")
                    continue
                
                if not should_send_alert(key, sent_keys, last_alert_time):
                    continue
                    
                sent_keys.add(key)
                last_alert_time[key] = time.time()
                txt = build_alert_text(tkr, itv, e, alert_df, RR_TARGET)
                chart_bytes = render_zone_chart(alert_df, e, tkr, itv)
                pending_alerts.append({
                    "ticker": tkr, "interval": itv, "type": e["type"],
                    "text": txt, "chart_bytes": chart_bytes, "key": key, "event": e, "df": alert_df
                })

    for i in range(0, len(pending_alerts), BATCH_SIZE):
        batch = pending_alerts[i:i + BATCH_SIZE]
        for alert in batch:
            if alert["chart_bytes"]:
                ok, msg = send_telegram_photo(BOT_TOKEN, CHAT_ID, alert["chart_bytes"], caption=alert["text"])
            else:
                ok, msg = send_telegram_message(BOT_TOKEN, CHAT_ID, alert["text"])
            if ok:
                new_count += 1
                report_ledger.record_alert_sent(alert['ticker'], alert['interval'], alert['event'], alert['df'])
        if i + BATCH_SIZE < len(pending_alerts):
            time.sleep(3)

    save_state(sent_keys)
    report_ledger.save()
    
    logger.info("📊 NASDAQ 100 SCAN COMPLETE (REAL DATA)")
    logger.info(f"  • Symbols: {len(TICKERS)}")
    logger.info(f"  • Timeframes: {len(INTERVALS)}")
    logger.info(f"  • New alerts: {new_count}")


if __name__ == "__main__":
    main()
