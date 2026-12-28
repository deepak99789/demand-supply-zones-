"""
app.py - Demand & Supply Dashboard (Streamlit port)
"""

import streamlit as st
import plotly.graph_objects as go
import pandas as pd
import io
import wave
import struct
import base64
import math
import datetime as dt
import time
import gc
import requests
from alert_common import ALERT_ICONS
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    from streamlit_autorefresh import st_autorefresh
    AUTOREFRESH_AVAILABLE = True
except ImportError:
    AUTOREFRESH_AVAILABLE = False

# Keep the dashboard startup lightweight: scanner, chart and Telegram modules
# are imported only when the user actually starts a scan or opens/sends a chart.
FOREX_TICKERS = [
    "EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X", "USDCAD=X", "USDCHF=X", "NZDUSD=X",
    "EURGBP=X", "EURJPY=X", "EURCHF=X", "EURCAD=X", "EURAUD=X", "EURNZD=X",
    "GBPJPY=X", "GBPCHF=X", "GBPCAD=X", "GBPAUD=X", "GBPNZD=X",
    "AUDJPY=X", "CADJPY=X", "CHFJPY=X", "NZDJPY=X",
    "AUDCAD=X", "AUDCHF=X", "AUDNZD=X", "CADCHF=X", "NZDCAD=X", "NZDCHF=X",
]

COMMODITY_TICKERS = [
    "GC=F", "SI=F", "HG=F", "PL=F", "PA=F",
    "CL=F", "BZ=F", "NG=F", "RB=F", "HO=F",
    "ZC=F", "ZS=F", "ZW=F", "ZM=F", "ZL=F",
    "CT=F", "SB=F", "KC=F", "CC=F",
    "LE=F", "HE=F", "GF=F",
]
CRYPTO_TICKERS = ["BTC-USD"]
FOREX_MARKET_TICKERS = FOREX_TICKERS + COMMODITY_TICKERS + CRYPTO_TICKERS

st.set_page_config(page_title="Demand & Supply Dashboard", layout="wide")

# ==========================================================================
# 🔥 MARKET-SPECIFIC TIMEFRAMES
# Custom intraday intervals are built from real 5-minute OHLCV candles.
# Only the Streamlit dashboard (app.py) uses these additions.
# ==========================================================================

# Preserve all original dashboard timeframes and add the market-specific custom intervals.
LEGACY_INTERVAL_OPTIONS = ["5m", "15m", "30m", "60m", "90m", "1d", "5d", "1wk", "1mo", "3mo"]
INDIA_INTERVAL_OPTIONS = LEGACY_INTERVAL_OPTIONS + ["75m", "125m", "2h", "4h"]
US_INTERVAL_OPTIONS = LEGACY_INTERVAL_OPTIONS + ["75m", "125m", "2h", "4h"]
FOREX_INTERVAL_OPTIONS = LEGACY_INTERVAL_OPTIONS + ["10m", "75m", "125m", "2h", "4h", "6h", "8h", "10h", "12h", "16h"]

INTERVAL_OPTIONS = [
    "5m", "15m", "30m", "60m", "90m",
    "1d", "5d", "1wk", "1mo", "3mo"
]

CUSTOM_INTERVAL_MINUTES = {
    "10m": 10, "75m": 75, "125m": 125,
    "2h": 120, "4h": 240, "6h": 360, "8h": 480,
    "10h": 600, "12h": 720, "16h": 960,
}

PERIOD_OPTIONS = ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"]

YF_INTERVAL_MAP_APP = {
    "5m": "5m", "15m": "15m", "30m": "30m",
    "60m": "60m", "90m": "90m",
    "1d": "1d", "5d": "5d",
    "1wk": "1wk", "1mo": "1mo", "3mo": "3mo"
}

PERIOD_BY_INTERVAL = {
    "5m": "1mo", "15m": "1mo", "30m": "1mo",
    "60m": "1mo", "90m": "1mo",
    "1d": "1mo", "5d": "5y",
    "1wk": "10y", "1mo": "10y", "3mo": "10y",
}

STATUS_LABELS = {
    "Fresh Zone": "FRESH",
    "Active Zone": "ACTIVE",
    "SL Zone": "SL",
    "Target Zone": "TARGET",
    "Invalid Zone": "INVALID",
}

# ==========================================================================
# 🔥 NIFTY 50 STOCKS
# ==========================================================================

NIFTY_50 = [
    "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ICICIBANK.NS",
    "SBIN.NS", "ITC.NS", "LT.NS", "AXISBANK.NS", "KOTAKBANK.NS",
    "BAJFINANCE.NS", "HINDUNILVR.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "WIPRO.NS", "HCLTECH.NS", "ASIANPAINT.NS", "ULTRACEMCO.NS", "ADANIPORTS.NS",
    "NTPC.NS", "ONGC.NS", "POWERGRID.NS", "COALINDIA.NS", "BHARTIARTL.NS",
    "TATACONSUM.NS", "PIDILITIND.NS", "DIVISLAB.NS", "DRREDDY.NS", "GRASIM.NS",
    "JSWSTEEL.NS", "TECHM.NS", "TITAN.NS", "HDFCLIFE.NS", "SBILIFE.NS",
    "BRITANNIA.NS", "HINDALCO.NS", "EICHERMOT.NS", "BAJAJFINSV.NS", "ADANIGREEN.NS",
    "ADANIENT.NS", "VEDL.NS", "TATASTEEL.NS", "JINDALSTEL.NS", "M&M.NS",
    "BANKBARODA.NS", "PNB.NS", "CANBK.NS", "INDUSINDBK.NS", "YESBANK.NS",
]

# ==========================================================================
# 🔥 NIFTY 100 STOCKS (NIFTY 50 + NIFTY NEXT 50)
# ==========================================================================

NIFTY_100 = NIFTY_50 + [
    "FEDERALBNK.NS", "IDFCFIRSTB.NS", "RBLBANK.NS", "AUBANK.NS",
    "MPHASIS.NS", "COFORGE.NS", "LTTS.NS", "PERSISTENT.NS", "ZENSARTECH.NS",
    "CIPLA.NS", "GLENMARK.NS", "AUROPHARMA.NS", "LUPIN.NS", "TORNTPHARM.NS",
    "APOLLOHOSP.NS", "FORTIS.NS", "MAXHEALTH.NS", "HEROMOTOCO.NS", "BAJAJ-AUTO.NS",
    "TVSMOTOR.NS", "ASHOKLEY.NS", "ESCORTS.NS", "BOSCHLTD.NS", "MOTHERSON.NS",
    "BALKRISIND.NS", "APOLLOTYRE.NS", "MRF.NS", "NESTLEIND.NS", "DABUR.NS",
    "MARICO.NS", "GODREJCP.NS", "EMAMILTD.NS", "TATAPOWER.NS", "ADANIPOWER.NS",
    "GAIL.NS", "PETRONET.NS", "IOC.NS", "BPCL.NS", "HINDZINC.NS", "NMDC.NS",
    "SAIL.NS", "DLF.NS", "GODREJPROP.NS", "OBEROIRLTY.NS", "PRESTIGE.NS",
    "SOBHA.NS", "LTFH.NS", "RECLTD.NS", "PFC.NS", "NHPC.NS", "IRCTC.NS",
    "SUNTV.NS", "PVRINOX.NS", "ZEEL.NS", "NETWORK18.NS", "HAL.NS", "BEL.NS",
    "BHEL.NS", "SIEMENS.NS", "ABB.NS", "SUZLON.NS", "TATACHEM.NS", "UPL.NS",
    "PIIND.NS", "SRTRANSFIN", "TRENT.NS", "UBL.NS", "VOLTAS.NS", "ZYDUSLIFE.NS",
]

# ==========================================================================
# 🔥 NIFTY 500 STOCKS (COMPLETE LIST)
# ==========================================================================

NIFTY_500 = [
    "360ONE.NS", "3MINDIA.NS", "ABB.NS", "ACC.NS", "ACMESOLAR.NS",
    "AIAENG.NS", "APLAPOLLO.NS", "AUBANK.NS", "AWL.NS", "AADHARHFC.NS",
    "AARTIIND.NS", "AAVAS.NS", "ABBOTINDIA.NS", "ACE.NS", "ACUTAAS.NS",
    "ADANIENSOL.NS", "ADANIENT.NS", "ADANIGREEN.NS", "ADANIPORTS.NS", "ADANIPOWER.NS",
    "ATGL.NS", "ABCAPITAL.NS", "ABFRL.NS", "ABLBL.NS", "ABREL.NS",
    "ABSLAMC.NS", "CPPLUS.NS", "AEGISLOG.NS", "AEGISVOPAK.NS", "AFCONS.NS",
    "AFFLE.NS", "AJANTPHARM.NS", "ALKEM.NS", "ABDL.NS", "ARE&M.NS",
    "AMBER.NS", "AMBUJACEM.NS", "ANANDRATHI.NS", "ANANTRAJ.NS", "ANGELONE.NS",
    "ANTHEM.NS", "ANURAS.NS", "APARINDS.NS", "APOLLOHOSP.NS", "APOLLOTYRE.NS",
    "APTUS.NS", "ASAHIINDIA.NS", "ASHOKLEY.NS", "ASIANPAINT.NS", "ASTERDM.NS",
    "ASTRAL.NS", "ATHERENERG.NS", "ATUL.NS", "AUROPHARMA.NS", "AIIL.NS",
    "DMART.NS", "AXISBANK.NS", "BEML.NS", "BLS.NS", "BSE.NS",
    "BAJAJ-AUTO.NS", "BAJFINANCE.NS", "BAJAJFINSV.NS", "BAJAJHLDNG.NS", "BAJAJHFL.NS",
    "BALKRISIND.NS", "BALRAMCHIN.NS", "BANDHANBNK.NS", "BANKBARODA.NS", "BANKINDIA.NS",
    "MAHABANK.NS", "BATAINDIA.NS", "BAYERCROP.NS", "BELRISE.NS", "BERGEPAINT.NS",
    "BDL.NS", "BEL.NS", "BHARATFORG.NS", "BHEL.NS", "BPCL.NS",
    "BHARTIARTL.NS", "BHARTIHEXA.NS", "BIKAJI.NS", "GROWW.NS", "BIOCON.NS",
    "BSOFT.NS", "BLUEDART.NS", "BLUEJET.NS", "BLUESTARCO.NS", "BBTC.NS",
    "BOSCHLTD.NS", "FIRSTCRY.NS", "BRIGADE.NS", "BRITANNIA.NS", "MAPMYINDIA.NS",
    "CCL.NS", "CESC.NS", "CGPOWER.NS", "CIEINDIA.NS", "CRISIL.NS",
    "CANFINHOME.NS", "CANBK.NS", "CANHLIFE.NS", "CAPLIPOINT.NS", "CGCL.NS",
    "CARBORUNIV.NS", "CARTRADE.NS", "CASTROLIND.NS", "CEATLTD.NS", "CEMPRO.NS",
    "CENTRALBK.NS", "CDSL.NS", "CHALET.NS", "CHAMBLFERT.NS", "CHENNPETRO.NS",
    "CHOICEIN.NS", "CHOLAHLDNG.NS", "CHOLAFIN.NS", "CIPLA.NS", "CUB.NS",
    "CLEAN.NS", "COALINDIA.NS", "COCHINSHIP.NS", "COFORGE.NS", "COHANCE.NS",
    "COLPAL.NS", "CAMS.NS", "CONCORDBIO.NS", "CONCOR.NS", "COROMANDEL.NS",
    "CRAFTSMAN.NS", "CREDITACC.NS", "CROMPTON.NS", "CUMMINSIND.NS", "CYIENT.NS",
    "DCMSHRIRAM.NS", "DLF.NS", "DOMS.NS", "DABUR.NS", "DALBHARAT.NS",
    "DATAPATTNS.NS", "DEEPAKFERT.NS", "DEEPAKNTR.NS", "DELHIVERY.NS", "DEVYANI.NS",
    "DIVISLAB.NS", "DIXON.NS", "LALPATHLAB.NS", "DRREDDY.NS", "EIDPARRY.NS",
    "EIHOTEL.NS", "EICHERMOT.NS", "ELECON.NS", "ELGIEQUIP.NS", "EMAMILTD.NS",
    "EMCURE.NS", "EMMVEE.NS", "ENDURANCE.NS", "ENGINERSIN.NS", "ERIS.NS",
    "ESCORTS.NS", "ETERNAL.NS", "EXIDEIND.NS", "NYKAA.NS", "FEDERALBNK.NS",
    "FACT.NS", "FINCABLES.NS", "FSL.NS", "FIVESTAR.NS", "FORCEMOT.NS",
    "FORTIS.NS", "GAIL.NS", "GVT&D.NS", "GMRAIRPORT.NS", "GABRIEL.NS",
    "GALLANTT.NS", "GRSE.NS", "GICRE.NS", "GILLETTE.NS", "GLAND.NS",
    "GLAXO.NS", "GLENMARK.NS", "MEDANTA.NS", "GODIGIT.NS", "GPIL.NS",
    "GODFRYPHLP.NS", "GODREJCP.NS", "GODREJIND.NS", "GODREJPROP.NS", "GRANULES.NS",
    "GRAPHITE.NS", "GRASIM.NS", "GRAVITA.NS", "GESHIP.NS", "FLUOROCHEM.NS",
    "GMDCLTD.NS", "HEG.NS", "HBLENGINE.NS", "HCLTECH.NS", "HDBFS.NS",
    "HDFCAMC.NS", "HDFCBANK.NS", "HDFCLIFE.NS", "HFCL.NS", "HAVELLS.NS",
    "HEROMOTOCO.NS", "HEXT.NS", "HSCL.NS", "HINDALCO.NS", "HAL.NS",
    "HINDCOPPER.NS", "HINDPETRO.NS", "HINDUNILVR.NS", "HINDZINC.NS", "POWERINDIA.NS",
    "HOMEFIRST.NS", "HONASA.NS", "HONAUT.NS", "HUDCO.NS", "HYUNDAI.NS",
    "ICICIBANK.NS", "ICICIGI.NS", "ICICIAMC.NS", "ICICIPRULI.NS", "IDBI.NS",
    "IDFCFIRSTB.NS", "IFCI.NS", "IIFL.NS", "IRB.NS", "IRCON.NS",
    "ITCHOTELS.NS", "ITC.NS", "ITI.NS", "INDGN.NS", "INDIACEM.NS",
    "INDIAMART.NS", "INDIANB.NS", "IEX.NS", "INDHOTEL.NS", "IOC.NS",
    "IOB.NS", "IRCTC.NS", "IRFC.NS", "IREDA.NS", "IGL.NS",
    "INDUSTOWER.NS", "INDUSINDBK.NS", "NAUKRI.NS", "INFY.NS", "INOXWIND.NS",
    "INTELLECT.NS", "INDIGO.NS", "IGIL.NS", "IKS.NS", "IPCALAB.NS",
    "JKCEMENT.NS", "JBMA.NS", "JKTYRE.NS", "JMFINANCIL.NS", "JSWCEMENT.NS",
    "JSWDULUX.NS", "JSWENERGY.NS", "JSWINFRA.NS", "JSWSTEEL.NS", "JAINREC.NS",
    "JPPOWER.NS", "J&KBANK.NS", "JINDALSAW.NS", "JSL.NS", "JINDALSTEL.NS",
    "JIOFIN.NS", "JUBLFOOD.NS", "JUBLINGREA.NS", "JUBLPHARMA.NS", "JWL.NS",
    "JYOTICNC.NS", "KPRMILL.NS", "KEI.NS", "KPITTECH.NS", "KAJARIACER.NS",
    "KPIL.NS", "KALYANKJIL.NS", "KARURVYSYA.NS", "KAYNES.NS", "KEC.NS",
    "KFINTECH.NS", "KIRLOSENG.NS", "KOTAKBANK.NS", "KIMS.NS", "LTF.NS",
    "LTTS.NS", "LGEINDIA.NS", "LICHSGFIN.NS", "LTFOODS.NS", "LTM.NS",
    "LT.NS", "LATENTVIEW.NS", "LAURUSLABS.NS", "THELEELA.NS", "LEMONTREE.NS",
    "LENSKART.NS", "LICI.NS", "LINDEINDIA.NS", "LLOYDSME.NS", "LODHA.NS",
    "LUPIN.NS", "MMTC.NS", "MRF.NS", "MGL.NS", "M&MFIN.NS",
    "M&M.NS", "MANAPPURAM.NS", "MRPL.NS", "MANKIND.NS", "MARICO.NS",
    "MARUTI.NS", "MFSL.NS", "MAXHEALTH.NS", "MAZDOCK.NS", "MEESHO.NS",
    "MINDACORP.NS", "MSUMI.NS", "MOTILALOFS.NS", "MPHASIS.NS", "MCX.NS",
    "MUTHOOTFIN.NS", "NATCOPHARM.NS", "NBCC.NS", "NCC.NS", "NHPC.NS",
    "NLCINDIA.NS", "NMDC.NS", "NSLNISP.NS", "NTPCGREEN.NS", "NTPC.NS",
    "NH.NS", "NATIONALUM.NS", "NAVA.NS", "NAVINFLUOR.NS", "NESTLEIND.NS",
    "NETWEB.NS", "NEULANDLAB.NS", "NEWGEN.NS", "NAM-INDIA.NS", "NIVABUPA.NS",
    "NUVAMA.NS", "NUVOCO.NS", "OBEROIRLTY.NS", "ONGC.NS", "OIL.NS",
    "OLAELEC.NS", "OLECTRA.NS", "PAYTM.NS", "ONESOURCE.NS", "OFSS.NS",
    "POLICYBZR.NS", "PCBL.NS", "PGEL.NS", "PIIND.NS", "PNBHOUSING.NS",
    "PTCIL.NS", "PVRINOX.NS", "PAGEIND.NS", "PARADEEP.NS", "PATANJALI.NS",
    "PERSISTENT.NS", "PETRONET.NS", "PFIZER.NS", "PHOENIXLTD.NS", "PWL.NS",
    "PIDILITIND.NS", "PINELABS.NS", "PIRAMALFIN.NS", "PPLPHARMA.NS", "POLYMED.NS",
    "POLYCAB.NS", "POONAWALLA.NS", "PFC.NS", "POWERGRID.NS", "PREMIERENE.NS",
    "PRESTIGE.NS", "PFOCUS.NS", "PNB.NS", "RRKABEL.NS", "RBLBANK.NS",
    "RECLTD.NS", "RHIM.NS", "RITES.NS", "RADICO.NS", "RVNL.NS",
    "RAILTEL.NS", "RAINBOW.NS", "RKFORGE.NS", "REDINGTON.NS", "RELIANCE.NS",
    "RPOWER.NS", "SBFC.NS", "SBICARD.NS", "SBILIFE.NS", "SJVN.NS",
    "SRF.NS", "SAGILITY.NS", "SAILIFE.NS", "SAMMAANCAP.NS", "MOTHERSON.NS",
    "SAPPHIRE.NS", "SARDAEN.NS", "SAREGAMA.NS", "SCHAEFFLER.NS", "SCHNEIDER.NS",
    "SCI.NS", "SHREECEM.NS", "SHRIRAMFIN.NS", "SHYAMMETL.NS", "ENRIN.NS",
    "SIEMENS.NS", "SIGNATURE.NS", "SOBHA.NS", "SOLARINDS.NS", "SONACOMS.NS",
    "SONATSOFTW.NS", "STARHEALTH.NS", "SBIN.NS", "SAIL.NS", "SUMICHEM.NS",
    "SUNPHARMA.NS", "SUNTV.NS", "SUNDARMFIN.NS", "SUPREMEIND.NS", "SPLPETRO.NS",
    "SUZLON.NS", "SWANCORP.NS", "SWIGGY.NS", "SYNGENE.NS", "SYRMA.NS",
    "TBOTEK.NS", "TVSMOTOR.NS", "TATACAP.NS", "TATACHEM.NS", "TATACOMM.NS",
    "TCS.NS", "TATACONSUM.NS", "TATAELXSI.NS", "TATAINVEST.NS", "TMCV.NS",
    "TMPV.NS", "TATAPOWER.NS", "TATASTEEL.NS", "TATATECH.NS", "TTML.NS",
    "TECHM.NS", "TECHNOE.NS", "TEGA.NS", "TEJASNET.NS", "TENNIND.NS",
    "NIACL.NS", "RAMCOCEM.NS", "THERMAX.NS", "TIMKEN.NS", "TITAGARH.NS",
    "TITAN.NS", "TORNTPHARM.NS", "TORNTPOWER.NS", "TARIL.NS", "TRAVELFOOD.NS",
    "TRENT.NS", "TRIDENT.NS", "TRITURBINE.NS", "TIINDIA.NS", "UCOBANK.NS",
    "UNOMINDA.NS", "UPL.NS", "UTIAMC.NS", "ULTRACEMCO.NS", "UNIONBANK.NS",
    "UBL.NS", "UNITDSPR.NS", "URBANCO.NS", "USHAMART.NS", "VTL.NS",
    "VBL.NS", "VEDL.NS", "VIJAYA.NS", "VMM.NS", "IDEA.NS",
    "VOLTAS.NS", "WAAREEENER.NS", "WELCORP.NS", "WELSPUNLIV.NS", "WHIRLPOOL.NS",
    "WIPRO.NS", "WOCKPHARMA.NS", "YESBANK.NS", "ZFCVINDIA.NS", "ZEEL.NS",
    "ZENTEC.NS", "ZENSARTECH.NS", "ZYDUSLIFE.NS", "ZYDUSWELL.NS", "ECLERX.NS",
]
# ==========================================================================

# ==========================================================================
# COMPLETE NSE EQUITY UNIVERSE (refreshed once per day)
# ==========================================================================
NSE_EQUITY_MASTER_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

@st.cache_data(ttl=86400, max_entries=2, show_spinner=False)
def load_nse_all_stock_tickers():
    """Load current NSE EQ-series shares and convert them to Yahoo Finance symbols."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        "Accept": "text/csv,application/octet-stream,*/*",
        "Referer": "https://www.nseindia.com/",
    }
    try:
        session = requests.Session()
        # NSE archive downloads may reject a direct request without homepage cookies.
        session.get("https://www.nseindia.com/", headers=headers, timeout=(8, 15))
        response = session.get(NSE_EQUITY_MASTER_URL, headers=headers, timeout=(10, 25))
        response.raise_for_status()
        equity = pd.read_csv(io.BytesIO(response.content), encoding="utf-8-sig")
        equity.columns = [
            str(col).replace("\ufeff", "").replace("ï»¿", "").strip().upper()
            for col in equity.columns
        ]

        if "SYMBOL" not in equity.columns or "SERIES" not in equity.columns:
            raise ValueError("NSE equity CSV me SYMBOL/SERIES columns nahi mile.")

        equity["SYMBOL"] = equity["SYMBOL"].astype(str).str.strip().str.upper()
        equity["SERIES"] = equity["SERIES"].astype(str).str.strip().str.upper()
        equity = equity[equity["SERIES"] == "EQ"]

        # Exclude common non-company instruments included in NSE's Equity segment.
        name_col = next((col for col in ("NAME OF COMPANY", "NAME", "COMPANY NAME")
                         if col in equity.columns), None)
        if name_col:
            non_stock = equity[name_col].astype(str).str.upper().str.contains(
                r"\bETF\b|EXCHANGE TRADED FUND|\bREIT\b|REAL ESTATE INVESTMENT TRUST|"
                r"\bINVIT\b|INFRASTRUCTURE INVESTMENT TRUST|MUTUAL FUND|SOVEREIGN GOLD BOND",
                regex=True, na=False,
            )
            equity = equity[~non_stock]

        symbols = equity["SYMBOL"]
        symbols = symbols[symbols.str.fullmatch(r"[A-Z0-9&._-]+", na=False)]
        tickers = sorted({f"{symbol}.NS" for symbol in symbols if symbol and symbol != "NAN"})
        if not tickers:
            raise ValueError("NSE CSV se koi valid EQ stock symbol nahi mila.")
        return tickers, None
    except Exception as exc:
        return list(NIFTY_500), str(exc)


NSE_ALL_STOCK_TICKERS, NSE_ALL_STOCK_ERROR = load_nse_all_stock_tickers()

# 🔥 MARKET PRESETS - NIFTY 50, NIFTY 100, NIFTY 500 ADDED
# ==========================================================================

MARKET_PRESETS = {
    "🇮🇳 NIFTY 50": {
        "suffix_hint": "e.g. RELIANCE.NS, TCS.NS",
        "tickers": NIFTY_50,
    },
    "🇮🇳 NIFTY 100": {
        "suffix_hint": "e.g. RELIANCE.NS, TCS.NS",
        "tickers": NIFTY_100,
    },
    "🇮🇳 NIFTY 500": {
        "suffix_hint": "e.g. RELIANCE.NS, TCS.NS",
        "tickers": NIFTY_500,
    },
    "🇮🇳 NIFTY ALL STOCK": {
        "suffix_hint": "All available NSE EQ-series stocks (ETF/REIT/InvIT excluded)",
        "tickers": NSE_ALL_STOCK_TICKERS,
    },
    "🇺🇸 US Stocks / Index": {
        "suffix_hint": "e.g. AAPL, TSLA, ^GSPC, ^DJI",
        "tickers": [
            "AAPL", "TSLA", "MSFT", "GOOGL", "AMZN", "NVDA", "META",
            "NFLX", "ADBE", "CRM", "ORCL", "IBM", "CSCO", "INTC",
            "AMD", "QCOM", "TXN", "AVGO", "MU",
            "JPM", "BAC", "WFC", "C", "GS", "MS", "V", "MA", "PYPL",
            "COIN", "BLK", "AXP", "USB", "PNC", "TFC",
            "JNJ", "PFE", "MRK", "UNH", "CVS", "ABBV", "LLY",
            "GILD", "BIIB", "AMGN", "VRTX", "REGN", "MRNA",
            "PG", "KO", "PEP", "WMT", "COST", "HD", "MCD", "SBUX",
            "NKE", "DIS", "UPS", "FDX", "TGT", "LOW", "KHC",
            "XOM", "CVX", "COP", "SLB", "EOG", "OXY", "PSX", "VLO",
            "GE", "CAT", "BA", "RTX", "LMT", "HON", "UNP", "DHR",
            "T", "VZ", "TMUS", "CMCSA",
            "^GSPC", "^DJI", "^IXIC", "^RUT", "^VIX",
        ],
    },
    "💱 Forex": {
        "suffix_hint": "Forex pairs + Commodities + Crypto symbols",
        "tickers": FOREX_MARKET_TICKERS,
    },
}

st.title("📊 Demand & Supply Dashboard")
st.caption("Python/Streamlit port of the Pine Script RBD / DBD / DBR / RBR zone-detection indicator")

# ==========================================================================
# ⚙️ SETTINGS
# ==========================================================================
st.markdown("## ⚙️ Settings")
settings_box = st.container(border=True)

with settings_box:
    row1_c1, row1_c2, row1_c3, row1_c4 = st.columns([1.2, 1.6, 1.4, 1])
    with row1_c1:
        market = st.selectbox("Market Type", list(MARKET_PRESETS.keys()))
        preset = MARKET_PRESETS[market]
    with row1_c2:
        select_all_tickers = st.checkbox("✅ Select ALL tickers", value=False)
        tickers_selected = st.multiselect(
            "Ticker Symbol(s)",
            options=preset["tickers"],
            default=preset["tickers"] if select_all_tickers else preset["tickers"][:1],
            disabled=select_all_tickers,
            help=preset["suffix_hint"],
        )
        if market == "🇮🇳 NIFTY ALL STOCK":
            st.caption(f"📊 Available NSE stocks: {len(preset['tickers']):,} · NSE list daily refresh hoti hai.")
            if NSE_ALL_STOCK_ERROR:
                st.warning("NSE ki live list abhi load nahi hui; filhaal NIFTY 500 fallback list use ho rahi hai. " + str(NSE_ALL_STOCK_ERROR)[:180])
    with row1_c3:
        status_choice = st.multiselect(
            "🎯 Zone Status Filter",
            options=["All", "Fresh Zone", "Active Zone", "SL Zone", "Target Zone", "Invalid Zone"],
            default=["All"],
        )
    # Market-specific timeframe choices requested for the dashboard.
    if market == "🇮🇳 NIFTY ALL STOCK":
        market_interval_options = INDIA_INTERVAL_OPTIONS
        # Start with Daily to avoid tens of thousands of jobs on a full-universe scan.
        default_interval_selection = ["1d"]
    elif market in ("🇮🇳 NIFTY 50", "🇮🇳 NIFTY 100", "🇮🇳 NIFTY 500"):
        market_interval_options = INDIA_INTERVAL_OPTIONS
        default_interval_selection = INDIA_INTERVAL_OPTIONS
    elif market == "🇺🇸 US Stocks / Index":
        market_interval_options = US_INTERVAL_OPTIONS
        default_interval_selection = US_INTERVAL_OPTIONS
    elif market == "💱 Forex":
        market_interval_options = FOREX_INTERVAL_OPTIONS
        default_interval_selection = FOREX_INTERVAL_OPTIONS
    else:
        market_interval_options = INTERVAL_OPTIONS
        default_interval_selection = ["1d"]

    with row1_c4:
        select_all_intervals = st.checkbox("✅ Select ALL timeframes", value=False)
        intervals_selected = st.multiselect(
            "Timeframe(s)",
            options=market_interval_options,
            default=default_interval_selection,
            disabled=select_all_intervals,
        )

    if select_all_tickers:
        final_tickers = list(preset["tickers"])
    else:
        final_tickers = list(dict.fromkeys(tickers_selected))
    final_intervals = market_interval_options if select_all_intervals else intervals_selected

    st.divider()

    # 🔥 TIME PERIOD QUICK SELECT
    st.markdown("**⏰ Custom Time Period**")
    time_col1, time_col2, time_col3 = st.columns([1.5, 2.5, 1])
    
    with time_col1:
        time_period = st.radio(
            "Time Range",
            ["📅 Today", "📅 Last 2 Days", "📅 1 Week", "🗓️ Specific Date", "📊 Custom"],
            index=4,
            horizontal=False,
        )
    
    specific_date = None
    with time_col2:
        if time_period == "📅 Today":
            period_display = "1d"
            period_help = "Today's data only"
        elif time_period == "📅 Last 2 Days":
            period_display = "5d"
            period_help = "Last 2 business days"
        elif time_period == "📅 1 Week":
            period_display = "1mo"
            period_help = "Last 1 week of data"
        elif time_period == "🗓️ Specific Date":
            specific_date = st.date_input(
                "Konsi date ka zone dekhna hai? (calendar se koi bhi din chunein)",
                value=dt.date.today(),
                max_value=dt.date.today(),
            )
            # Pattern detection ko peeche ke bars chahiye hote hain, isliye
            # background me poora 1y data fetch hoga, phir result sirf
            # is chuni hui date tak filter ho jayega.
            period_display = "1y"
            period_help = f"Specific Date: {specific_date} (result sirf isi date ka dikhega)"
        else:  # Custom
            period_display = st.selectbox(
                "Select custom period",
                PERIOD_OPTIONS,
                index=4,
                help="Choose any period for scanning"
            )
            period_help = f"Custom: {period_display}"
        
        st.caption(f"🔍 Scanning: {period_help}")
    
    with time_col3:
        if st.button("📊 Scan Now", use_container_width=True):
            st.session_state["force_scan"] = True
            st.rerun()
    
    # Use the selected period for scanning
    period = period_display
    st.session_state["specific_date_filter"] = specific_date
    
    st.divider()

    row2_c1, row2_c2, row2_c3, row2_c4, row2_c5, row2_c6, row2_c7 = st.columns([1, 1, 1, 1, 1, 1.2, 1.2])
    with row2_c1:
        st.caption("Period: " + period)
    with row2_c2:
        atr_length = st.number_input("ATR Length", min_value=1, value=14)
    with row2_c3:
        atr_multiplier = st.number_input("ATR Multiplier", min_value=0.0, value=0.35, step=0.05)
    with row2_c4:
        rr_choice = st.selectbox(
            "Risk:Reward",
            ["1:1", "1:2", "1:3", "1:4", "1:5", "Custom"],
            index=2,
            help="Selected ratio is used to calculate zone targets during the next scan.",
        )
        if rr_choice == "Custom":
            rr_target = st.number_input(
                "Custom RR (1:X)", min_value=0.1, value=3.0, step=0.1
            )
        else:
            rr_target = float(rr_choice.split(":")[1])
    with row2_c5:
        pre_entry_mult = st.number_input("Alert Dist (x ATR)", min_value=0.0, value=1.5, step=0.1)
    with row2_c6:
        base_count_filter = st.selectbox("Base Candle Count", ["All", "1", "2", "3"], index=0)
    with row2_c7:
        legout_count_filter = st.selectbox(
            "Legout Candle Count", ["All", "1", "2", "3"], index=0,
            help="Sirf wahi zones dikhao jinka legout candle count is value ke barabar ho.",
        )

    # Net Win Ratio settings: editable per-target reward and per-stop-loss risk.
    st.markdown("**🏆 Net Win Ratio Settings**")
    net_c1, net_c2 = st.columns(2)
    with net_c1:
        sl_risk_pct = st.number_input(
            "SL Risk (%)", min_value=0.0, max_value=100.0,
            value=0.5, step=0.1,
            help="Har SL Hit ke liye itna percentage minus hoga."
        )
    with net_c2:
        target_reward_pct = st.number_input(
            "Target Reward (%)", min_value=0.0, max_value=100.0,
            value=1.5, step=0.1,
            help="Har Target Hit ke liye itna percentage plus hoga."
        )

    row2c_c1, row2c_c2, row2c_c3 = st.columns([1.2, 1.8, 1.5])
    with row2c_c1:
        max_base_count = st.selectbox("Max Base Candles", [1, 2, 3], index=2)
    with row2c_c2:
        proximal_method = st.selectbox("Zone Boundary", ["Wick to Wick", "Wick to Body"], index=0)
    with row2c_c3:
        tr_validation_on = st.checkbox(
            "TR Validation", value=False,
            help=(
                "ON: First Leg-out candle ka True Range > Leg-in candle ka True Range "
                "> har Base candle ka True Range hona chahiye."
            ),
        )

    candle_behind_legin = st.checkbox(
        "Candle Behind Leg-in (Max 50% Overlap)", value=False,
        help=(
            "ON: Leg-in se turant pehle wali candle ka High-Low range, "
            "Leg-in candle ki High-Low range ka 50% se zyada overlap nahi kar sakta. "
            "Exactly 50% allowed. Ye RBR, DBR, RBD aur DBD sab par lagega."
        ),
    )

    legout_open_beyond_proximal_base_close = st.checkbox(
        "Leg-out Open Beyond Proximal Base Candle Close", value=False,
        help=(
            "ON: Demand zone mein proximal ke sabse nazdeek body wali base candle ka Close, "
            "leg-out Open se neeche hona chahiye. Supply zone mein leg-out Open us Close se neeche hona chahiye. "
            "OFF: Existing zone detection unchanged."
        ),
    )

    st.markdown("**📏 TradingView-Matched Candle Filters (All Markets)**")
    body_c1, body_c2, body_c3 = st.columns(3)
    with body_c1:
        legin_body_min = st.number_input(
            "Leg-in Body / Range Minimum %", min_value=0.0, max_value=100.0,
            value=60.0, step=1.0
        )
    with body_c2:
        base_body_max = st.number_input(
            "Base Body / Range Maximum %", min_value=0.0, max_value=100.0,
            value=55.0, step=1.0
        )
    with body_c3:
        legout_body_min = st.number_input(
            "Leg-out Body / Range Minimum %", min_value=0.0, max_value=100.0,
            value=65.0, step=1.0
        )

    legin_base_range_filter = st.checkbox(
        "Enable Leg-in / Base Range Filter", value=True,
        help="ON: Leg-in candle range must be at least the selected multiplier times EACH individual base candle range."
    )
    ratio_c1, ratio_c2 = st.columns(2)
    with ratio_c1:
        legin_to_base_range_ratio = st.number_input(
            "Leg-in Range Multiplier", min_value=1.0, max_value=5.0,
            value=1.0, step=0.1, disabled=not legin_base_range_filter,
            help="1.0 means Leg-in range must be >= each individual Base candle range."
        )
    with ratio_c2:
        legout_to_legin_range_ratio = st.number_input(
            "Leg-out Range / Leg-in Range Multiplier", min_value=1.0, max_value=5.0,
            value=1.0, step=0.1,
            help="1-legout range OR combined 2-legout range must be greater than this multiple of Leg-in range."
        )

    row2b_c1, row2b_c2 = st.columns([1.6, 3])
    with row2b_c1:
        validation_checklist_on = st.checkbox(
            "✅ Validation Checklist (Legin/Legout)", value=False,
            help=(
                "ON karne par RBD/DBD/DBR/RBR har pattern par 2 extra validation "
                "conditions lagengi:\n\n"
                "1) Legout candle ka open, legin candle ki High-Low range ke andar hi hona chahiye "
                "(legin se upar/niche gap na ho).\n\n"
                "2) Legout candle ka open, base candle ke body (open/close) se clean gap ke saath hona chahiye "
                "- base candle ki body legout ki body se cover nahi honi chahiye (sirf wick cover ho sakta hai).\n\n"
                "OFF rehne par default zone-finding condition hi chalegi (koi extra filter nahi)."
            ),
        )
    with row2b_c2:
        if validation_checklist_on:
            st.caption(
                "🔎 Validation checklist ON hai — sirf strict legin/legout gap wale zones hi dikhenge."
            )

    st.divider()

    row3_c1, row3_c2, row3_c3, row3_c4 = st.columns([1, 1.3, 1.3, 1])
    with row3_c1:
        telegram_on = st.checkbox("📨 Enable Telegram alerts", value=False)
    with row3_c2:
        bot_token = st.text_input("Bot Token", type="password") if telegram_on else ""
    with row3_c3:
        chat_id = st.text_input("Chat ID") if telegram_on else ""
    with row3_c4:
        only_latest = st.checkbox("Only latest bar", value=True) if telegram_on else True

    st.divider()

    st.markdown("**🔔 Alert System**")
    row4_c1, row4_c2, row4_c3, row4_c4 = st.columns([1.3, 1, 1, 1])
    with row4_c1:
        auto_scan_on = st.checkbox("♻️ Auto-Scan", value=False)
    with row4_c2:
        autoscan_interval = st.number_input("Interval (sec)", min_value=15, value=60, step=5, disabled=not auto_scan_on)
    with row4_c3:
        sound_on = st.checkbox("🔊 Sound on new alert", value=True)
    with row4_c4:
        toast_on = st.checkbox("📳 In-app popup (toast)", value=True)

    if auto_scan_on and not AUTOREFRESH_AVAILABLE:
        st.warning("⚠️ `streamlit-autorefresh` package required for auto-scan.")

    # Main scan button or triggered by time period quick select
    run_btn = st.button("🔄 Fetch & Scan", type="primary", use_container_width=True)
    
    # Check if scan was triggered by time period selector
    if "force_scan" in st.session_state and st.session_state.get("force_scan"):
        run_btn = True
        st.session_state["force_scan"] = False  # Reset flag

if auto_scan_on and AUTOREFRESH_AVAILABLE:
    st_autorefresh(interval=int(autoscan_interval * 1000), key="autoscan_timer")


def resolve_status_filter(choice_list):
    if not choice_list or "All" in choice_list:
        return set(STATUS_LABELS.values())
    return {STATUS_LABELS[c] for c in choice_list if c in STATUS_LABELS}


def zone_display_status(z) -> str:
    """
    'active' status ke andar 2 alag situations hoti hain:
      - zone abhi tak touch/enter nahi hua         -> FRESH
      - zone touch/enter ho chuka (activated=True)
        lekin abhi SL na Target hit hua            -> ACTIVE
    SL / Target hit zones apna status waise hi rakhte hain.
    """
    if z.status == "sl":
        return "SL"
    if z.status == "tp":
        return "TARGET"
    if z.status == "invalid":
        return "INVALID"
    return "FRESH" if not z.activated else "ACTIVE"


# ==========================================================================
# 🔎 SINGLE-ZONE POPUP CHART
# ==========================================================================

@st.dialog("Zone Chart Preview", width="large")
def show_zone_popup(df: pd.DataFrame, z, ticker: str, interval: str, rr_target: float):
    """Show one selected zone with surrounding candles and pattern components."""
    import plotly.graph_objects as go
    if df.empty:
        st.warning("Is zone ke liye chart data available nahi hai.")
        return

    # Keep the selected pattern prominent while retaining useful context.
    chart_start = max(0, int(z.start_bar) - 30)
    chart_end = min(len(df) - 1, max(int(z.end_bar), int(z.trigger_bar)) + 35)
    chart_df = df.iloc[chart_start:chart_end + 1].copy()

    # pattern_engine stores start_bar as the FIRST BASE candle index.
    # The Leg-in candle is immediately before it; do not shift markers forward.
    base_start = int(z.start_bar)
    legin_idx = base_start - 1
    base_end = base_start + int(z.base_count) - 1
    legout_start = base_end + 1
    legout_end = int(z.trigger_bar)

    zone_type = "SUPPLY" if z.is_supply else "DEMAND"
    status = zone_display_status(z)
    top = max(float(z.proximal), float(z.distal))
    bottom = min(float(z.proximal), float(z.distal))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Pattern", str(z.pattern_name))
    m2.metric("Zone Type", zone_type)
    m3.metric("Status", status)
    m4.metric("Risk : Reward", f"1 : {rr_target:g}")

    p1, p2, p3 = st.columns(3)
    p1.metric("Proximal / Entry", f"{float(z.proximal):.6g}")
    p2.metric("Distal / Stop Loss", f"{float(z.distal):.6g}")
    p3.metric("Target", f"{float(z.target):.6g}")

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=chart_df.index,
        open=chart_df["Open"],
        high=chart_df["High"],
        low=chart_df["Low"],
        close=chart_df["Close"],
        name=ticker,
        increasing_line_color="#26a69a",
        decreasing_line_color="#ef5350",
    ))

    # Shade the complete zone from the base candles to the end of the preview.
    zone_color = "rgba(255, 82, 82, 0.12)" if z.is_supply else "rgba(0, 200, 120, 0.12)"
    zone_line = "#ff5252" if z.is_supply else "#00c878"
    fig.add_shape(
        type="rect",
        x0=df.index[base_start],
        x1=chart_df.index[-1],
        y0=bottom,
        y1=top,
        fillcolor=zone_color,
        line=dict(color=zone_line, width=1.5),
        layer="below",
    )

    # Price levels: proximal is entry; distal is stop-loss boundary.
    # Keep the price lines clean; put their labels in a fixed right-side stack
    # so nearby Entry/SL levels never collide on low-volatility instruments.
    fig.add_hline(y=float(z.proximal), line_dash="dash", line_color="#00d4ff",
                  line_width=1.8)
    fig.add_hline(y=float(z.distal), line_dash="dot", line_color="#ff9800",
                  line_width=1.8)
    fig.add_hline(y=float(z.target), line_dash="dash", line_color="#7cfc00",
                  line_width=1.8)
    level_labels = [
        ("ENTRY / PROXIMAL", float(z.proximal), "#00d4ff"),
        ("STOP LOSS / DISTAL", float(z.distal), "#ff9800"),
        (f"TARGET ({rr_target:g}R)", float(z.target), "#7cfc00"),
    ]
    for label_index, (label_text, label_price, label_color) in enumerate(level_labels):
        fig.add_annotation(
            x=0.995, y=0.98 - label_index * 0.085,
            xref="paper", yref="paper",
            text=f"{label_text}  {label_price:.6g}",
            showarrow=False, xanchor="right", yanchor="top",
            font=dict(size=10, color=label_color),
            bgcolor="rgba(20,20,20,0.88)", bordercolor=label_color,
            borderwidth=1, borderpad=4,
        )

    # Use a small offset based on the visible chart price range, not a
    # percentage of the instrument price (which is excessive for Forex).
    visible_high = float(chart_df["High"].max())
    visible_low = float(chart_df["Low"].min())
    marker_step = max((visible_high - visible_low) * 0.008, abs(visible_high) * 0.00001)
    label_offsets = {"LEG-IN": 1, "BASE": 2, "LEG-OUT": 3}
    def add_pattern_markers(first_idx, last_idx, label, color, symbol):
        first_idx = max(chart_start, int(first_idx))
        last_idx = min(chart_end, int(last_idx))
        if first_idx > last_idx:
            return
        ids = list(range(first_idx, last_idx + 1))
        offset = marker_step * label_offsets[label]
        marker_y = [
            float(df["High"].iloc[k]) + offset if not z.is_supply
            else float(df["Low"].iloc[k]) - offset
            for k in ids
        ]
        fig.add_trace(go.Scatter(
            x=[df.index[k] for k in ids],
            y=marker_y,
            mode="markers",
            name=label,
            marker=dict(color=color, size=10, symbol=symbol,
                        line=dict(color="white", width=1)),
            hovertemplate=label + "<br>%{x}<br>Price: %{y:.6g}<extra></extra>",
        ))

    add_pattern_markers(legin_idx, legin_idx, "LEG-IN", "#ffb300", "circle")
    add_pattern_markers(base_start, base_end, "BASE", "#ab47bc", "square")
    add_pattern_markers(legout_start, legout_end, "LEG-OUT", "#29b6f6", "diamond")

    fig.update_layout(
        title=dict(
            text=f"{ticker} · {interval} · {z.pattern_name} {zone_type} · {status}",
            x=0,
            xanchor="left",
            y=0.98,
            yanchor="top",
        ),
        height=680,
        template="plotly_dark",
        xaxis_rangeslider_visible=False,
        margin=dict(l=15, r=20, t=105, b=35),
        legend=dict(orientation="h", yanchor="top", y=1.0, xanchor="left", x=0,
                     bgcolor="rgba(20,20,20,0.65)", font=dict(size=11)),
        hovermode="x unified",
    )

    # Indian cash-market intraday charts: hide weekends and closed-market hours.
    is_indian_ticker = str(ticker).upper().endswith((".NS", ".BO"))
    is_intraday = str(interval).lower() in {
        "1m", "2m", "5m", "10m", "15m", "20m", "30m", "60m", "90m",
        "75m", "125m", "2h", "4h",
    }
    if is_indian_ticker and is_intraday:
        fig.update_xaxes(
            rangebreaks=[
                dict(bounds=["sat", "mon"]),
                dict(bounds=[15.5, 9.25], pattern="hour"),
            ]
        )

    fig.update_xaxes(showgrid=True, gridcolor="rgba(128,128,128,0.18)")
    fig.update_yaxes(showgrid=True, gridcolor="rgba(128,128,128,0.18)",
                      tickformat=".6g", title_text="Price", automargin=True)
    fig.update_xaxes(title_text="Time", automargin=True)
    st.plotly_chart(fig, use_container_width=True,
                    config={"displaylogo": False, "scrollZoom": True})

    # --------------------------------------------------------------
    # FILTER DETAILS: calculate the exact candles used by this zone.
    # Zone.start_bar points to the first base candle; derive the
    # Leg-in and Leg-out indices from trigger_bar/base_count/legout_count.
    # --------------------------------------------------------------
    trigger_idx = int(z.trigger_bar)
    legout_start_idx = trigger_idx - int(z.legout_count) + 1
    base_end_idx = legout_start_idx - 1
    base_start_idx = base_end_idx - int(z.base_count) + 1
    legin_idx = base_start_idx - 1
    behind_idx = legin_idx - 1

    def candle_range(idx):
        return float(df["High"].iloc[idx] - df["Low"].iloc[idx])

    def candle_body_pct(idx):
        rng = candle_range(idx)
        if rng <= 0:
            return 0.0
        return abs(float(df["Close"].iloc[idx] - df["Open"].iloc[idx])) / rng * 100.0

    base_indices = list(range(base_start_idx, base_end_idx + 1))
    legout_indices = list(range(legout_start_idx, trigger_idx + 1))
    legin_size = candle_range(legin_idx)
    base_sizes = [candle_range(k) for k in base_indices]
    legout_sizes = [candle_range(k) for k in legout_indices]
    base_high = max(float(df["High"].iloc[k]) for k in base_indices)
    base_low = min(float(df["Low"].iloc[k]) for k in base_indices)
    base_envelope_size = base_high - base_low
    legout_open = float(df["Open"].iloc[legout_start_idx])
    legin_high = float(df["High"].iloc[legin_idx])
    legin_low = float(df["Low"].iloc[legin_idx])
    demand_zone = not bool(z.is_supply)

    behind_overlap_pct = None
    if behind_idx >= 0 and legin_size > 0:
        overlap = max(
            0.0,
            min(float(df["High"].iloc[behind_idx]), legin_high)
            - max(float(df["Low"].iloc[behind_idx]), legin_low),
        )
        behind_overlap_pct = overlap / legin_size * 100.0

    open_beyond_base = (legout_open > base_high) if demand_zone else (legout_open < base_low)
    if demand_zone:
        proximal_base_idx = max(base_indices, key=lambda k: max(float(df["Open"].iloc[k]), float(df["Close"].iloc[k])))
        proximal_base_close_pass = legout_open > float(df["Close"].iloc[proximal_base_idx])
    else:
        proximal_base_idx = min(base_indices, key=lambda k: min(float(df["Open"].iloc[k]), float(df["Close"].iloc[k])))
        proximal_base_close_pass = legout_open < float(df["Close"].iloc[proximal_base_idx])

    behind_filter_on = bool(st.session_state.get("scan_candle_behind_legin", False))
    base_range_filter_on = bool(st.session_state.get("scan_legin_base_range_filter", True))
    validation_on = bool(st.session_state.get("scan_validation_checklist", False))
    open_filter_on = bool(st.session_state.get("scan_legout_open_filter", False))
    legin_body_min_saved = float(st.session_state.get("scan_legin_body_min", 60.0))
    base_body_max_saved = float(st.session_state.get("scan_base_body_max", 55.0))
    legout_body_min_saved = float(st.session_state.get("scan_legout_body_min", 65.0))
    legin_base_ratio_saved = float(st.session_state.get("scan_legin_base_ratio", 1.0))
    legout_legin_ratio_saved = float(st.session_state.get("scan_legout_legin_ratio", 1.0))

    detail_rows = [
        {"Filter / Measurement": "Candle Behind Leg-in overlap", "Actual": f"{behind_overlap_pct:.1f}%" if behind_overlap_pct is not None else "Previous candle unavailable", "Rule / Status": "PASS" if behind_filter_on and behind_overlap_pct is not None and behind_overlap_pct <= 50 else ("FAIL" if behind_filter_on else "Not Applied")},
        {"Filter / Measurement": "Leg-in size (High − Low)", "Actual": f"{legin_size:.8g}", "Rule / Status": f"Body {candle_body_pct(legin_idx):.1f}% (minimum {legin_body_min_saved:g}%)"},
        {"Filter / Measurement": "Base candle size(s)", "Actual": ", ".join(f"{v:.8g}" for v in base_sizes), "Rule / Status": f"Combined base envelope: {base_envelope_size:.8g}"},
        {"Filter / Measurement": "Leg-in vs each Base range", "Actual": f"Leg-in {legin_size:.8g}; Base(s) {', '.join(f'{v:.8g}' for v in base_sizes)}", "Rule / Status": ("PASS" if all(legin_size >= v * legin_base_ratio_saved for v in base_sizes) else "FAIL") if base_range_filter_on else "Not Applied"},
        {"Filter / Measurement": "Leg-out candle size(s)", "Actual": ", ".join(f"{v:.8g}" for v in legout_sizes), "Rule / Status": f"Combined leg-out range: {sum(legout_sizes):.8g}"},
        {"Filter / Measurement": "Leg-out vs Leg-in range", "Actual": f"{sum(legout_sizes):.8g} / {legin_size:.8g} = {sum(legout_sizes) / legin_size:.2f}x" if legin_size else "-", "Rule / Status": f"PASS (must be > {legout_legin_ratio_saved:g}x)"},
        {"Filter / Measurement": "First Leg-out Open vs Base", "Actual": f"Open {legout_open:.8g}; Base High {base_high:.8g}; Base Low {base_low:.8g}", "Rule / Status": ("Above Base High" if open_beyond_base else "Not above Base High") if demand_zone else ("Below Base Low" if open_beyond_base else "Not below Base Low")},
        {"Filter / Measurement": "Open beyond proximal Base Close", "Actual": f"Reference Close {float(df['Close'].iloc[proximal_base_idx]):.8g}; Leg-out Open {legout_open:.8g}", "Rule / Status": ("PASS" if proximal_base_close_pass else "FAIL") if open_filter_on else "Not Applied"},
        {"Filter / Measurement": "Leg-in body %", "Actual": f"{candle_body_pct(legin_idx):.1f}%", "Rule / Status": f"PASS (minimum {legin_body_min_saved:g}%)"},
        {"Filter / Measurement": "Base body % (each candle)", "Actual": ", ".join(f"{candle_body_pct(k):.1f}%" for k in base_indices), "Rule / Status": f"PASS (each must be < {base_body_max_saved:g}%)"},
        {"Filter / Measurement": "Leg-out body % (each candle)", "Actual": ", ".join(f"{candle_body_pct(k):.1f}%" for k in legout_indices), "Rule / Status": f"PASS (each must be ≥ {legout_body_min_saved:g}%)"},
    ]
    if validation_on:
        open_inside_legin = legin_low <= legout_open <= legin_high
        base_body_high = max(max(float(df["Open"].iloc[k]), float(df["Close"].iloc[k])) for k in base_indices)
        base_body_low = min(min(float(df["Open"].iloc[k]), float(df["Close"].iloc[k])) for k in base_indices)
        clean_gap = legout_open > base_body_high if demand_zone else legout_open < base_body_low
        detail_rows.extend([
            {"Filter / Measurement": "Validation: Leg-out Open inside Leg-in range", "Actual": f"Leg-in Low {legin_low:.8g}; Open {legout_open:.8g}; High {legin_high:.8g}", "Rule / Status": "PASS" if open_inside_legin else "FAIL"},
            {"Filter / Measurement": "Validation: Open clear of Base body", "Actual": f"Base body {base_body_low:.8g}–{base_body_high:.8g}", "Rule / Status": "PASS" if clean_gap else "FAIL"},
        ])
    else:
        detail_rows.append({"Filter / Measurement": "Validation Checklist", "Actual": "OFF", "Rule / Status": "Not Applied"})

    with st.expander("🔍 View Filter Details — is zone mein kaun se filters lage?", expanded=False):
        st.dataframe(pd.DataFrame(detail_rows), use_container_width=True, hide_index=True)

    st.caption(
        f"Chart window: 30 candles before the pattern and up to 35 candles after it. "
        f"Leg-in: {df.index[legin_idx]} · "
        f"Base candles: {z.base_count} · "
        f"Leg-out candles: {z.legout_count}"
    )


@st.cache_data(show_spinner=False)
def get_beep_b64(freq: int = 880, duration: float = 0.3, volume: float = 0.5, rate: int = 44100) -> str:
    n_samples = int(rate * duration)
    buf = io.BytesIO()
    wf = wave.open(buf, "wb")
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(rate)
    frames = bytearray()
    fade_start = int(n_samples * 0.7)
    for i in range(n_samples):
        t = i / rate
        value = volume * math.sin(2 * math.pi * freq * t)
        fade = 1.0 if i < fade_start else max(0.0, (n_samples - i) / (n_samples - fade_start))
        sample = int(max(-1.0, min(1.0, value * fade)) * 32767)
        frames += struct.pack("<h", sample)
    wf.writeframes(bytes(frames))
    wf.close()
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def play_beep():
    b64 = get_beep_b64()
    st.markdown(
        f'<audio autoplay="true"><source src="data:audio/wav;base64,{b64}" type="audio/wav"></audio>',
        unsafe_allow_html=True,
    )


def _resample_custom_timeframe(df: pd.DataFrame, ticker: str, interval: str) -> pd.DataFrame:
    """Build session-aligned custom candles from real 5-minute OHLC data."""
    minutes = CUSTOM_INTERVAL_MINUTES.get(interval)
    if not minutes or df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()
    out = out[["Open", "High", "Low", "Close"]].dropna().sort_index()
    idx = pd.DatetimeIndex(out.index)

    if ticker in FOREX_TICKERS or ticker in CRYPTO_TICKERS:
        # Forex and crypto trade continuously; do not apply stock-market hours.
        tz_name, session_open, session_close, offset = "UTC", None, None, "0min"
    elif ticker.endswith((".NS", ".BO")):
        tz_name, session_open, session_close, offset = "Asia/Kolkata", "09:15", "15:30", "9h15min"
    else:
        tz_name, session_open, session_close, offset = "America/New_York", "09:30", "16:00", "9h30min"

    if idx.tz is None:
        idx = idx.tz_localize(tz_name)
    else:
        idx = idx.tz_convert(tz_name)
    out.index = idx

    # Exchange instruments: use regular trading sessions only. Forex stays
    # continuous and is aligned to UTC midnight.
    if session_open:
        local_times = out.index.strftime("%H:%M")
        weekdays = out.index.weekday < 5
        out = out.loc[
            weekdays
            & (local_times >= session_open)
            & (local_times < session_close)
        ]
    if out.empty:
        return pd.DataFrame()

    rule = f"{minutes}min"
    try:
        result = out.resample(
            rule, origin="start_day", offset=offset, label="left", closed="left"
        ).agg({
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
        }).dropna()
    except Exception:
        return pd.DataFrame()

    # Drop empty buckets and retain only candles containing source observations.
    return result.dropna()


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def fetch_data(tkr: str, itv: str, per: str) -> pd.DataFrame:
    if itv in CUSTOM_INTERVAL_MINUTES:
        # Yahoo and the shared Forex provider supply real 5-minute candles;
        # pandas aggregates them into the requested custom timeframe.
        # Reuse the cached 5-minute source data across custom intervals.
        # This avoids downloading identical 5-minute history separately for
        # 75m, 125m, 2h and 4h scans of the same ticker and period.
        base_df = fetch_data(tkr, "5m", per)
        return _resample_custom_timeframe(base_df, tkr, itv)

    if tkr in FOREX_TICKERS:
        from forex_data import fetch_forex_data
        return fetch_forex_data(tkr, itv, per)

    import yfinance as yf
    yf_itv = YF_INTERVAL_MAP_APP.get(itv, itv)
    try:
        df = yf.download(tkr, interval=yf_itv, period=per, progress=False,
                         auto_adjust=False, threads=False)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    return df


def fetch_data_smart(tkr: str, itv: str, requested_period: str):
    start_idx = PERIOD_OPTIONS.index(requested_period)
    candidates = [PERIOD_OPTIONS[i] for i in range(start_idx, -1, -1)]
    for cand in candidates:
        df = fetch_data(tkr, itv, cand)
        if not df.empty:
            return df, cand
    return pd.DataFrame(), None


# ==========================================================================
# RUN SCAN
# ==========================================================================
st.session_state.setdefault("seen_alert_keys", set())
st.session_state.setdefault("telegram_sent_keys", set())
st.session_state.setdefault("alert_log", [])

trigger_scan = run_btn or auto_scan_on

if trigger_scan:
    if not final_tickers:
        st.error("Kam se kam ek ticker select karein.")
        st.stop()
    if not final_intervals:
        st.error("Kam se kam ek timeframe select karein.")
        st.stop()

    # Release the previous scan's retained DataFrames/results before starting a new scan.
    previous_results = st.session_state.pop("combo_results", None)
    if previous_results is not None:
        del previous_results
        gc.collect()

    combo_results = {}
    skipped = []
    downgraded = []
    scan_jobs = [(tkr, itv) for tkr in final_tickers for itv in final_intervals]
    total_combos = len(scan_jobs)
    if total_combos > 100:
        st.warning(
            f"⚠️ Aapne {total_combos:,} ticker/timeframe combinations select kiye hain. "
            "Isse memory usage badh sakta hai aur scan ko kaafi samay lag sakta hai. "
            "Kam combinations select karne se resource usage kam rahega."
        )
    progress = st.progress(0, text="Fetching & scanning...")
    done = 0

    # Fetch data concurrently, but run zone detection one combo at a time
    # to keep peak memory usage low on Streamlit Community Cloud.
    pipeline_kwargs = {
        "atr_length": atr_length,
        "atr_multiplier": atr_multiplier,
        "rr_target": rr_target,
        "pre_entry_mult": pre_entry_mult,
        "base_count_filter": base_count_filter,
        "validation_checklist": validation_checklist_on,
        "proximal_method": proximal_method,
        "max_base_count": max_base_count,
        "base_range_max_legin": legin_base_range_filter,
        "legin_to_base_range_ratio": legin_to_base_range_ratio,
        "legout_to_legin_range_ratio": legout_to_legin_range_ratio,
        "legin_body_min": legin_body_min,
        "base_body_max": base_body_max,
        "legout_body_min": legout_body_min,
        "legout_open_beyond_proximal_base_close": legout_open_beyond_proximal_base_close,
        "candle_behind_legin": candle_behind_legin,
    }

    # Process small batches with only two download workers. This bounds queued
    # futures and peak memory while keeping independent downloads concurrent.
    for batch_start in range(0, total_combos, 10):
        batch_jobs = scan_jobs[batch_start:batch_start + 10]
        with ThreadPoolExecutor(max_workers=2) as executor:
            future_to_combo = {
                executor.submit(fetch_data_smart, tkr, itv, period): (tkr, itv)
                for tkr, itv in batch_jobs
            }
            for future in as_completed(future_to_combo):
                tkr, itv = future_to_combo[future]
                done += 1
                progress.progress(
                    done / total_combos,
                    text=f"Fetched {done}/{total_combos}: {tkr} ({itv}) — detecting zones..."
                )
                try:
                    df, period_used = future.result()
                except Exception:
                    df, period_used = pd.DataFrame(), None
    
                if df.empty:
                    skipped.append(f"{tkr} [{itv}]")
                    continue
                if period_used != period:
                    downgraded.append(f"{tkr} [{itv}] → {period_used}")
    
                # Exclude the currently-forming candle, preserving existing scan behavior.
                if len(df) > 1:
                    df = df.iloc[:-1].copy()
    
                try:
                    if tr_validation_on:
                        from pattern_engine import detect_patterns, wilder_atr, track_zones
    
                        detected = detect_patterns(
                            df,
                            base_count_filter=pipeline_kwargs["base_count_filter"],
                            max_base_count=pipeline_kwargs["max_base_count"],
                            proximal_method=pipeline_kwargs["proximal_method"],
                            legin_body_min=pipeline_kwargs["legin_body_min"],
                            base_body_max=pipeline_kwargs["base_body_max"],
                            legout_body_min=pipeline_kwargs["legout_body_min"],
                            base_range_max_legin=pipeline_kwargs["base_range_max_legin"],
                            legin_to_base_range_ratio=pipeline_kwargs["legin_to_base_range_ratio"],
                            legout_to_legin_range_ratio=pipeline_kwargs["legout_to_legin_range_ratio"],
                            legout_must_respect_base_distal=pipeline_kwargs["legout_must_respect_base_distal"],
                            legout_open_beyond_proximal_base_close=pipeline_kwargs["legout_open_beyond_proximal_base_close"],
                            candle_behind_legin=pipeline_kwargs["candle_behind_legin"],
                        )
                        atr_values = wilder_atr(df, pipeline_kwargs["atr_length"])
                        previous_close = df["Close"].shift(1)
                        true_range = pd.concat(
                            [
                                df["High"] - df["Low"],
                                (df["High"] - previous_close).abs(),
                                (df["Low"] - previous_close).abs(),
                            ],
                            axis=1,
                        ).max(axis=1)
    
                        # Validate each detected pattern before zone tracking.
                        pattern_flags = [
                            "is_RBD", "is_DBD", "is_DBR", "is_RBR",
                            "rbd_2base", "rbd_3base", "rbd_ext",
                            "dbd_2base", "dbd_3base", "dbd_ext",
                            "dbr_2base", "dbr_3base", "dbr_ext",
                            "rbr_2base", "rbr_3base", "rbr_ext",
                        ]
                        for signal_idx in range(len(detected)):
                            pattern_name = str(detected["selected_pattern"].iloc[signal_idx])
                            if not pattern_name:
                                continue
                            base_count = int(detected["selected_base_count"].iloc[signal_idx])
                            legout_count = int(detected["selected_legout_count"].iloc[signal_idx])
                            first_legout_idx = signal_idx - legout_count + 1
                            last_base_idx = first_legout_idx - 1
                            first_base_idx = last_base_idx - base_count + 1
                            legin_idx = first_base_idx - 1
                            base_indices = range(first_base_idx, last_base_idx + 1)
    
                            valid_indices = [legin_idx, first_legout_idx, *base_indices]
                            valid = (
                                legin_idx >= 0
                                and first_legout_idx >= 0
                                and all(pd.notna(true_range.iloc[k]) for k in valid_indices)
                            )
                            if valid:
                                # Required order: first Leg-out TR > Leg-in TR > every Base candle TR.
                                legout_tr = float(true_range.iloc[first_legout_idx])
                                legin_tr = float(true_range.iloc[legin_idx])
                                valid = (
                                    legout_tr >= legin_tr
                                    and all(legin_tr >= float(true_range.iloc[k]) for k in base_indices)
                                )
                            if not valid:
                                for flag in pattern_flags:
                                    detected.iat[signal_idx, detected.columns.get_loc(flag)] = False
                                detected.iat[signal_idx, detected.columns.get_loc("selected_base_count")] = 0
                                detected.iat[signal_idx, detected.columns.get_loc("selected_legout_count")] = 0
                                detected.iat[signal_idx, detected.columns.get_loc("selected_pattern")] = ""
    
                        result = track_zones(
                            detected,
                            atr_values,
                            pipeline_kwargs["atr_multiplier"],
                            pipeline_kwargs["rr_target"],
                            pipeline_kwargs["pre_entry_mult"],
                            validation_checklist=pipeline_kwargs["validation_checklist"],
                        )
                    else:
                        from pattern_engine import run_full_pipeline
                        result = run_full_pipeline(df, **pipeline_kwargs)
                except Exception as exc:
                    skipped.append(f"{tkr} [{itv}] — detection error: {type(exc).__name__}")
                    continue
    
                combo_results[(tkr, itv)] = {
                    "df": df, "result": result, "period_used": period_used
                }
    
    progress.empty()

    if not combo_results:
        st.error("Kisi bhi ticker/interval combination me data nahi mila.")
        st.stop()

    if downgraded:
        st.info("ℹ️ In combos ke liye chhota period use hua:\n\n" + "\n".join(f"- {x}" for x in downgraded[:10]))
    if skipped:
        st.warning("⚠️ Inme data nahi mila:\n\n" + "\n".join(f"- {x}" for x in skipped[:10]))

    st.session_state["combo_results"] = combo_results
    st.session_state["last_tickers"] = final_tickers
    st.session_state["last_intervals"] = final_intervals
    st.session_state["rr_target"] = rr_target
    st.session_state["validation_checklist_on"] = validation_checklist_on
    st.session_state["scan_candle_behind_legin"] = candle_behind_legin
    st.session_state["scan_tr_validation"] = tr_validation_on
    st.session_state["scan_legin_base_range_filter"] = legin_base_range_filter
    st.session_state["scan_validation_checklist"] = validation_checklist_on
    st.session_state["scan_legout_open_filter"] = legout_open_beyond_proximal_base_close
    st.session_state["scan_legin_body_min"] = legin_body_min
    st.session_state["scan_base_body_max"] = base_body_max
    st.session_state["scan_legout_body_min"] = legout_body_min
    st.session_state["scan_legin_base_ratio"] = legin_to_base_range_ratio
    st.session_state["scan_legout_legin_ratio"] = legout_to_legin_range_ratio
    st.session_state["last_scan_time"] = dt.datetime.now().strftime("%d-%b-%Y %H:%M:%S")

    from alert_common import alert_key, build_alert_text, ALERT_ICONS
    collected = []
    for (tkr, itv), data in combo_results.items():
        result = data["result"]
        df = data["df"]
        events = result.events
        if only_latest:
            last_bar = len(df) - 1
            events = [e for e in events if e["bar"] == last_bar]
        for e in events:
            key = alert_key(tkr, itv, e)
            txt = build_alert_text(tkr, itv, e, df, rr_target)
            collected.append({
                "key": key, "ticker": tkr, "interval": itv, "type": e["type"],
                "event": e, "df": df, "text": txt,
            })

    new_for_app = [c for c in collected if c["key"] not in st.session_state["seen_alert_keys"]]
    for c in new_for_app:
        st.session_state["seen_alert_keys"].add(c["key"])

    if new_for_app:
        now_str = dt.datetime.now().strftime("%H:%M:%S")
        log_entries = [
            {"key": c["key"], "ticker": c["ticker"], "interval": c["interval"],
             "type": c["type"], "text": c["text"], "time": now_str}
            for c in new_for_app
        ]
        st.session_state["alert_log"] = (log_entries[::-1] + st.session_state["alert_log"])[:100]

        if toast_on:
            for c in new_for_app[:5]:
                st.toast(
                    f"{ALERT_ICONS.get(c['type'], '🔔')} {c['ticker']} [{c['interval']}] — {c['type'].replace('_', ' ').title()}",
                    icon=ALERT_ICONS.get(c["type"], "🔔"),
                )
        if sound_on:
            play_beep()

    if telegram_on:
        is_fresh_only = "Fresh Zone" in status_choice and "All" not in status_choice
        
        if is_fresh_only:
            to_send = [
                c for c in collected 
                if c["key"] not in st.session_state["telegram_sent_keys"] 
                and c["event"]["zone"].status == "active"
            ]
            if to_send:
                st.info(f"📨 Sirf {len(to_send)} Fresh Zones Telegram par bheje ja rahe hain...")
        else:
            to_send = [c for c in collected if c["key"] not in st.session_state["telegram_sent_keys"]]
            if to_send:
                st.info(f"📨 {len(to_send)} alerts (All Zones) Telegram par bheje ja rahe hain...")
        
        if not bot_token or not chat_id:
            if to_send:
                st.warning("📨 Bot Token / Chat ID missing.")
        
        sent_count = 0
        for c in to_send:
            if sent_count > 0 and sent_count % 3 == 0:
                st.info(f"⏱️ Rate limit: Waiting 2 seconds... ({sent_count} messages sent)")
                time.sleep(2)
            
            from alert_common import render_zone_chart
            from telegram_utils import send_telegram_message, send_telegram_photo
            chart_bytes = render_zone_chart(c["df"], c["event"], c["ticker"], c["interval"])
            if chart_bytes:
                ok, msg = send_telegram_photo(bot_token, chat_id, chart_bytes, caption=c["text"])
            else:
                ok, msg = send_telegram_message(bot_token, chat_id, c["text"])
            
            st.session_state["telegram_sent_keys"].add(c["key"])
            if ok:
                sent_count += 1
                status_text = zone_display_status(c["event"]["zone"]).title()
                st.success(f"✅ Telegram sent: {c['ticker']} [{c['interval']}] - {c['type']} ({status_text})")
            else:
                st.warning(f"Telegram ({c['ticker']} [{c['interval']}]): {msg}")


# ==========================================================================
# DISPLAY RESULTS
# ==========================================================================
if "combo_results" in st.session_state:
    combo_results = st.session_state["combo_results"]
    allowed_status = resolve_status_filter(status_choice)

    status_line = f"🕒 Last scan: {st.session_state.get('last_scan_time', '-')}"
    if auto_scan_on:
        status_line += f"  |  ♻️ Auto-Scan ON (har {int(autoscan_interval)}s me refresh hoga)"
    st.caption(status_line)

    with st.expander(f"🔔 Live Alerts ({len(st.session_state['alert_log'])})", expanded=bool(st.session_state["alert_log"])):
        if st.session_state["alert_log"]:
            if st.button("🗑️ Clear alerts"):
                st.session_state["alert_log"] = []
                st.rerun()
            for a in st.session_state["alert_log"][:30]:
                icon = ALERT_ICONS.get(a["type"], "🔔")
                st.markdown(f"**{icon} [{a['time']}] {a['ticker']} [{a['interval']}]** — {a['text'].splitlines()[0]}")
        else:
            st.caption("Abhi tak koi alert nahi aaya.")

    combo_keys = list(combo_results.keys())
    combo_labels = [
        f"{t} [{i} · {combo_results[(t, i)]['period_used']}]" for t, i in combo_keys
    ]

    picked_date_for_summary = st.session_state.get("specific_date_filter")

    def _zone_date(df_c, z):
        ts = pd.Timestamp(df_c.index[z.start_bar])
        if ts.tzinfo is not None:
            ts = ts.tz_convert("UTC").tz_localize(None)
        return ts.date()

    total_zones_all = 0
    total_fresh_all = 0
    total_active_all = 0
    total_sl_all = 0
    total_tp_all = 0
    for data in combo_results.values():
        df_c = data["df"]
        for z in data["result"].all_zones:
            if picked_date_for_summary is not None and _zone_date(df_c, z) != picked_date_for_summary:
                continue
            total_zones_all += 1
            if z.status == "active":
                if z.activated:
                    total_active_all += 1
                else:
                    total_fresh_all += 1
            elif z.status == "sl":
                total_sl_all += 1
            elif z.status == "tp":
                total_tp_all += 1

    st.divider()
    summary_title = "### 📋 Final Summary — sab tickers & timeframes"
    if picked_date_for_summary is not None:
        summary_title = f"### 📋 Final Summary — {picked_date_for_summary} ka data"
    st.markdown(summary_title)
    overall_winrate = (total_tp_all * target_reward_pct) - (total_sl_all * sl_risk_pct)
    s1, s2, s3, s4, s5, s6 = st.columns(6)
    s1.metric("Total Zones Detected", total_zones_all)
    s2.metric("🟡 Fresh Zones", total_fresh_all)
    s3.metric("🔵 Active Zones", total_active_all)
    s4.metric("🔴 SL Hit", total_sl_all)
    s5.metric("🟢 Target Hit", total_tp_all)
    s6.metric(
        "🏆 Net Win Ratio",
        f"{overall_winrate:+.1f}%",
        help=f"(Target Hit × {target_reward_pct:.1f}%) − (SL Hit × {sl_risk_pct:.1f}%). Fresh/Active zones excluded."
    )

    dc = st.container()
    with dc:
        st.divider()
        chosen_label = st.selectbox("📈 Chart dikhayein:", combo_labels, index=0)
        chosen_key = combo_keys[combo_labels.index(chosen_label)]
        df = combo_results[chosen_key]["df"]
        result = combo_results[chosen_key]["result"]
        ticker = chosen_key[0]

        zones_filtered = [
            z for z in result.all_zones
            if zone_display_status(z) in allowed_status
            and (legout_count_filter == "All" or z.legout_count == int(legout_count_filter))
        ]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("SL Hits", result.sl_count)
        c2.metric("TP Hits", result.tp_count)
        net_win_ratio = (result.tp_count * target_reward_pct) - (result.sl_count * sl_risk_pct)
        c3.metric(
            "Net Win Ratio", f"{net_win_ratio:+.1f}%",
            help=f"(TP Hits × {target_reward_pct:.1f}%) − (SL Hits × {sl_risk_pct:.1f}%)."
        )
        c4.metric("Zones Shown", f"{len(zones_filtered)} / {len(result.all_zones)}")

        # Keep Plotly available in the chart-rendering scope.
        import plotly.graph_objects as go
        fig = go.Figure()
        fig.add_trace(
            go.Candlestick(
                x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
                name=ticker, increasing_line_color="#26a69a", decreasing_line_color="#ef5350",
            )
        )

        for z in zones_filtered:
            x0, x1 = df.index[z.start_bar], df.index[min(z.end_bar, len(df) - 1)]
            top = max(z.proximal, z.distal)
            bottom = min(z.proximal, z.distal)
            if z.status == "sl":
                color = "rgba(255,0,0,0.35)"
            elif z.status == "tp":
                color = "rgba(0,200,0,0.35)"
            else:
                color = "rgba(255,0,0,0.12)" if z.is_supply else "rgba(0,255,0,0.12)"

            fig.add_shape(
                type="rect", x0=x0, x1=x1, y0=bottom, y1=top,
                fillcolor=color, line=dict(width=1, color=color.replace("0.12", "0.6").replace("0.35", "0.9")),
            )
            fig.add_annotation(
                x=x0, y=top, text=f"{z.pattern_name} {'Supply' if z.is_supply else 'Demand'} [{zone_display_status(z)}]",
                showarrow=False, yshift=10, font=dict(size=9, color="white"),
                bgcolor="#FF0000" if z.is_supply else "#00AA00",
            )

        fig.update_layout(
            height=700, xaxis_rangeslider_visible=False,
            margin=dict(l=10, r=10, t=30, b=10),
            template="plotly_dark",
        )
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("Zone Log (all selected tickers & timeframes)")

        def normalize_ts(ts):
            ts = pd.Timestamp(ts)
            if ts.tzinfo is not None:
                ts = ts.tz_convert("UTC").tz_localize(None)
            return ts

        import numpy as np

        # Possible RR measures the best favorable excursion after zone entry.
        # SL zones are measured only up to the candle before SL; TP/active zones
        # continue to the latest available candle so movement beyond target counts.
        _possible_rr_arrays = {}

        def possible_rr_label(df_c, z):
            if not z.activated:
                return "0"

            cache_key = id(df_c)
            if cache_key not in _possible_rr_arrays:
                _possible_rr_arrays[cache_key] = (
                    df_c["High"].to_numpy(dtype=float),
                    df_c["Low"].to_numpy(dtype=float),
                )
            highs, lows = _possible_rr_arrays[cache_key]

            first_bar = max(0, int(z.trigger_bar) + 1)
            last_bar = len(df_c) - 1
            if z.status == "sl":
                # Do not count a favorable extreme from the same candle that
                # hit SL because OHLC data cannot establish intrabar ordering.
                last_bar = min(last_bar, int(z.end_bar) - 1)
            if last_bar < first_bar:
                return "0"

            entry = float(getattr(z, "entry_price", None) if getattr(z, "entry_price", None) is not None else z.proximal)
            risk = abs(entry - float(z.distal))
            if not math.isfinite(risk) or risk <= 0:
                return "0"

            window_highs = highs[first_bar:last_bar + 1]
            window_lows = lows[first_bar:last_bar + 1]
            if z.is_supply:
                entered = (window_highs > entry) & (window_lows <= entry)
            else:
                entered = (window_lows < entry) & (window_highs >= entry)

            entry_offsets = np.flatnonzero(entered)
            if len(entry_offsets) == 0:
                return "0"
            entered_bar = first_bar + int(entry_offsets[0])

            if z.is_supply:
                best_price = float(np.nanmin(lows[entered_bar:last_bar + 1]))
                achieved_r = (entry - best_price) / risk
            else:
                best_price = float(np.nanmax(highs[entered_bar:last_bar + 1]))
                achieved_r = (best_price - entry) / risk

            rr_level = min(15, max(0, int(math.floor(achieved_r + 1e-9))))
            return f"1:{rr_level}" if rr_level >= 1 else "0"

        rows = []
        for (tkr, itv), data in combo_results.items():
            r = data["result"]
            d = data["df"]
            for zone_index, z in enumerate(r.all_zones):
                if zone_display_status(z) not in allowed_status:
                    continue
                if legout_count_filter != "All" and z.legout_count != int(legout_count_filter):
                    continue
                rows.append({
                    "_combo_key": (tkr, itv),
                    "_zone_index": zone_index,
                    "Ticker": tkr,
                    "Interval": itv,
                    "Pattern": z.pattern_name,
                    "Type": "Supply" if z.is_supply else "Demand",
                    "Base Count": z.base_count,
                    "Legout Count": z.legout_count,
                    "Start": normalize_ts(d.index[z.start_bar]),
                    "Proximal": round(z.proximal, 4),
                    "Distal": round(z.distal, 4),
                    "Entry": round(float(getattr(z, "entry_price", None) if getattr(z, "entry_price", None) is not None else z.proximal), 4),
                    "Target": round(z.target, 4),
                    "Possible RR": possible_rr_label(d, z),
                    "Status": zone_display_status(z),
                })
        if rows:
            zone_df = pd.DataFrame(rows)
            zone_df["Start"] = pd.to_datetime(zone_df["Start"], errors="coerce")
            zone_df = zone_df.sort_values("Start", ascending=False)

            # ======================================================
            # 🗓️ Agar "Specific Date" mode chuna gaya hai (settings me
            # upar Custom Time Period ke andar), to result sirf usi
            # din tak automatically filter ho jayega.
            # ======================================================
            picked_date = st.session_state.get("specific_date_filter")
            table_df = zone_df
            if picked_date is not None:
                table_df = zone_df[zone_df["Start"].dt.date == picked_date]
                st.caption(f"🗓️ Sirf **{picked_date}** ka result — **{len(table_df)}** zone(s) mile.")

            # Render the complete Zone Log as one native table instead of
            # creating 12 Streamlit widgets for every row (very expensive for large scans).
            visible_columns = [
                "Ticker", "Interval", "Pattern", "Type",
                "Base Count", "Legout Count", "Start",
                "Proximal", "Distal", "Entry", "Target", "Possible RR", "Status",
            ]
            display_df = table_df[visible_columns].copy()
            st.caption("📌 Chart popup kholne ke liye Zone Log mein us symbol ki row par click karein.")
            zone_table_event = st.dataframe(
                display_df,
                use_container_width=True,
                hide_index=True,
                height=min(650, max(220, 38 * (len(display_df) + 1))),
                on_select="rerun",
                selection_mode="single-row",
                key="zone_log_table",
            )

            # Row selection opens the matching zone chart in a popup. This keeps
            # the table lightweight without creating a button for every result.
            selected_rows = zone_table_event.selection.rows
            if selected_rows:
                selected_row_number = int(selected_rows[0])
                if 0 <= selected_row_number < len(table_df):
                    selected_record = table_df.iloc[selected_row_number]
                    selected_identity = (
                        selected_record["Ticker"],
                        selected_record["Interval"],
                        int(selected_record["_zone_index"]),
                    )
                    if st.session_state.get("last_zone_popup_identity") != selected_identity:
                        st.session_state["last_zone_popup_identity"] = selected_identity
                        selected_combo_key = selected_record["_combo_key"]
                        selected_zone_index = int(selected_record["_zone_index"])
                        selected_data = combo_results[selected_combo_key]
                        selected_zone = selected_data["result"].all_zones[selected_zone_index]
                        show_zone_popup(
                            selected_data["df"],
                            selected_zone,
                            selected_combo_key[0],
                            selected_combo_key[1],
                            float(st.session_state.get("rr_target", 3.0)),
                        )

            # ======================================================
            # 📆 CALENDAR SUMMARY — konsi date ko kitne zone (Fresh/
            # Active/SL/Target) aaye, taaki khud month-wise (Aug/
            # Sept/Oct...) dekh sakein
            # ======================================================
            st.markdown("**📆 Date-wise Zone Count (sab dates ka summary)**")
            cal_df = zone_df.copy()
            cal_df["Date"] = cal_df["Start"].dt.date
            summary = (
                cal_df.groupby(["Date", "Status"]).size().unstack(fill_value=0).reset_index()
            )
            for col in ["FRESH", "ACTIVE", "SL", "TARGET"]:
                if col not in summary.columns:
                    summary[col] = 0
            summary["Total"] = summary[["FRESH", "ACTIVE", "SL", "TARGET"]].sum(axis=1)
            summary = summary[["Date", "FRESH", "ACTIVE", "SL", "TARGET", "Total"]].sort_values(
                "Date", ascending=False
            )
            st.dataframe(summary, use_container_width=True, hide_index=True)
        else:
            st.info("Selected filter/timeframe/ticker combination me koi zone nahi mila.")

else:
    st.info("Upar settings choose karke **🔄 Fetch & Scan** dabayein.")
