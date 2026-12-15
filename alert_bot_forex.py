"""
alert_bot_forex.py - 💱 Forex + Commodity + Crypto + Indices 24x7 Alert Bot
REAL DATA - Supported yfinance timeframes
"""

import os
import sys
import json
import datetime as dt
import logging
import time

import pandas as pd
import yfinance as yf

from pattern_engine import run_full_pipeline
from telegram_utils import send_telegram_message, send_telegram_photo
from alert_common import alert_key, build_alert_text, render_zone_chart, ALERT_ICONS
from daily_reporting import ReportLedger
from forex_data import FOREX_TICKERS, fetch_forex_data

# ==========================================================================
# ⚙️ CONFIG - SUPPORTED TIMEFRAMES (REAL DATA)
# ==========================================================================

INTERVALS = [
    "15m", "30m", "60m", "90m",
    "1d", "1wk", "1mo", "3mo"
]

COMMODITY_TICKERS = ["GC=F", "SI=F"]
CRYPTO_TICKERS = ["BTC-USD"]
INDICES_TICKERS = ["^GSPC", "^DJI", "^IXIC", "^RUT", "^GDAXI", "^N225"]

TICKERS = FOREX_TICKERS + COMMODITY_TICKERS + CRYPTO_TICKERS + INDICES_TICKERS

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
BASE_COUNT_FILTER = "All"
MAX_BASE_COUNT = 3
PROXIMAL_METHOD = "Wick to Wick"
ONLY_LATEST_BAR = True
DEBOUNCE_SECONDS = 3600
BATCH_SIZE = 5

# ==========================================================================
# 🔥 STATE FILE - FIXED
# ==========================================================================

STATE_FILE = "alert_state_forex.json"
MAX_STATE_KEYS = 5000

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("alert_bot_forex.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID_FOREX", "")

PERIOD_LADDER = ["1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"]

# ==========================================================================
# 🔥 RUN CACHE - Prevent duplicates within same run
# ==========================================================================

RUN_CACHE = set()

def is_duplicate_in_run(tkr: str, itv: str, event: dict) -> bool:
    # Keep full Forex price precision; integer rounding merges distinct FX zones.
    z = event["zone"]
    key = f"{tkr}|{itv}|{event['type']}|{float(z.proximal):.8f}"
    if key in RUN_CACHE:
        return True
    RUN_CACHE.add(key)
    return False


def get_yf_interval(itv: str) -> str:
    return YF_INTERVAL_MAP.get(itv, itv)


def fetch_smart(tkr: str, itv: str, requested_period: str) -> pd.DataFrame:
    if tkr in FOREX_TICKERS:
        return fetch_forex_data(tkr, itv, requested_period)

    yf_interval = get_yf_interval(itv)
    idx = PERIOD_LADDER.index(requested_period) if requested_period in PERIOD_LADDER else 0
    for cand in [PERIOD_LADDER[i] for i in range(idx, -1, -1)]:
        try:
            df = yf.download(tkr, interval=yf_interval, period=cand, progress=False,
                              auto_adjust=False, threads=False)
        except Exception as exc:
            logger.warning("Yahoo fetch failed %s %s: %s", tkr, itv, exc)
            continue
        if df.empty:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[["Open", "High", "Low", "Close"]].dropna()
        if not df.empty:
            return df
    logger.error("DATA MISSING: %s %s", tkr, itv)
    return pd.DataFrame()


# ==========================================================================
# 🔥 STATE FILE FUNCTIONS - FIXED WITH FORCE SAVE
# ==========================================================================

def load_state() -> set:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                data = json.load(f)
                if isinstance(data, list):
                    logger.info(f"📂 Loaded {len(data)} keys from {STATE_FILE}")
                    return set(data)
                return set()
        except Exception as e:
            logger.warning(f"⚠️ Error loading state: {e}")
            return set()
    logger.info(f"📂 No state file found: {STATE_FILE}")
    return set()


def save_state(keys: set) -> None:
    keys_list = list(keys)[-MAX_STATE_KEYS:]
    try:
        # 🔥 Force save with absolute path
        with open(STATE_FILE, "w") as f:
            json.dump(keys_list, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        
        # 🔥 Verify file was written
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r") as f:
                data = json.load(f)
                logger.info(f"✅ State saved: {len(data)} keys to {STATE_FILE}")
                # 🔥 Print first 3 keys for debug
                for i, key in enumerate(data[:3]):
                    logger.info(f"  📝 {i+1}. {key}")
        else:
            logger.error(f"❌ State file not found after save!")
            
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
    logger.info("💱 FOREX + COMMODITY + CRYPTO + INDICES SCANNER STARTED (REAL DATA)")
    logger.info(f"📊 Total Symbols: {len(TICKERS)}")
    logger.info(f"📊 Total Timeframes: {len(INTERVALS)}")
    logger.info(f"📌 Timeframes: {INTERVALS}")
    logger.info("=" * 60)
    
    if not BOT_TOKEN or not CHAT_ID:
        logger.error("❌ TELEGRAM credentials missing.")
        sys.exit(1)

    sent_keys = load_state()
    logger.info(f"📂 Loaded {len(sent_keys)} previously alerted keys")
    
    last_alert_time = {}
    new_count = 0
    total_events = 0
    total_zones = 0
    pending_alerts = []
    report_ledger = ReportLedger('forex')

    for tkr in TICKERS:
        for itv in INTERVALS:
            df = fetch_smart(tkr, itv, PERIOD)
            if df.empty:
                continue
            
            try:
                # Yahoo Finance may return the currently-forming candle as the last row.
                # Exclude it: a zone/alert is valid only after that candle has closed.
                if len(df) > 1:
                    df = df.iloc[:-1].copy()

                result = run_full_pipeline(df, atr_length=ATR_LENGTH, atr_multiplier=ATR_MULTIPLIER,
                                           rr_target=RR_TARGET, pre_entry_mult=PRE_ENTRY_MULT,
                                           base_count_filter=BASE_COUNT_FILTER,
                                           max_base_count=MAX_BASE_COUNT,
                                           proximal_method=PROXIMAL_METHOD,
                                           base_range_max_legin=True,
                                           legin_to_base_range_ratio=1.0,
                                           legout_to_legin_range_ratio=1.0,
                                           legin_body_min=65.0,
                                           base_body_max=55.0,
                                           legout_body_min=65.0,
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
            
            for e in events:
                if is_duplicate_in_run(tkr, itv, e):
                    logger.info(f"  ⏭️ Skipping duplicate in run: {tkr} {itv} {e['type']}")
                    continue
                
                # Preserve Forex quote precision so separate zones/pairs don't collide.
                key = f"{tkr}|{itv}|{e['type']}|{float(e['zone'].proximal):.8f}"
                
                # Exact high-precision keys are checked by should_send_alert().
                # Do not apply the old integer-price tolerance check to Forex:
                # e.g. EURUSD 1.08 and 1.09 both became integer 1 and collided.
                
                if not should_send_alert(key, sent_keys, last_alert_time):
                    continue
                    
                txt = build_alert_text(tkr, itv, e, df, RR_TARGET)
                chart_bytes = render_zone_chart(df, e, tkr, itv)
                pending_alerts.append({
                    "ticker": tkr, "interval": itv, "type": e["type"],
                    "text": txt, "chart_bytes": chart_bytes, "key": key, "event": e, "df": df
                })

    for i in range(0, len(pending_alerts), BATCH_SIZE):
        batch = pending_alerts[i:i + BATCH_SIZE]
        for alert in batch:
            if alert["chart_bytes"]:
                ok, msg = send_telegram_photo(BOT_TOKEN, CHAT_ID, alert["chart_bytes"], caption=alert["text"])
            else:
                ok, msg = send_telegram_message(BOT_TOKEN, CHAT_ID, alert["text"])
            if ok:
                sent_keys.add(alert["key"])
                last_alert_time[alert["key"]] = time.time()
                new_count += 1
                report_ledger.record_alert_sent(alert['ticker'], alert['interval'], alert['event'], alert['df'])
            else:
                logger.error("Telegram send failed for %s %s: %s",
                             alert["ticker"], alert["interval"], msg)
        if i + BATCH_SIZE < len(pending_alerts):
            time.sleep(3)

    # 🔥 Force save state
    save_state(sent_keys)
    report_ledger.save()
    
    logger.info("📊 FOREX + COMMODITY + CRYPTO + INDICES SCAN COMPLETE (REAL DATA)")
    logger.info(f"  • Symbols: {len(TICKERS)}")
    logger.info(f"  • Timeframes: {len(INTERVALS)}")
    logger.info(f"  • New alerts: {new_count}")


if __name__ == "__main__":
    main()
