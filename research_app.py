"""Standalone RBR/DBR/RBD/DBD research dashboard.

Run: streamlit run research_app.py
This app is intentionally separate from app.py and production alert modules.
"""
from __future__ import annotations

import io
import time
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from research_data import (
    TIMEFRAME_OPTIONS, INTRADAY_TIMEFRAMES, fetch_timeframe,
    provider_limits, clear_data_cache,
)
from research_engine import (
    PATTERNS, DetectionConfig, run_backtest, summarize_trades,
)
from research_universe import MARKETS

st.set_page_config(page_title="Supply & Demand Research Lab", page_icon="📊", layout="wide")
st.title("📊 Supply & Demand Research Lab")
st.caption("Independent historical research for RBR · DBR · RBD · DBD. Does not change the production dashboard or alert system.")

with st.expander("⚠️ Data and testing limitations", expanded=True):
    st.write(provider_limits())
    st.write(
        "This is a rule-based research implementation, not a claim of profitability. "
        "Results depend on the chosen pattern definitions, available history, execution assumptions "
        "and provider data. Run out-of-sample tests before drawing conclusions."
    )

st.sidebar.header("Backtest configuration")
selected_markets = st.sidebar.multiselect(
    "Markets", list(MARKETS.keys()), default=list(MARKETS.keys())
)
selected_timeframes = st.sidebar.multiselect(
    "Timeframes", TIMEFRAME_OPTIONS, default=["15m", "60m", "240m", "1d"]
)
selected_rr = st.sidebar.multiselect("Risk : Reward targets", [1.0, 1.5, 2.0, 3.0], default=[1.0, 2.0, 3.0])
history_intraday = st.sidebar.selectbox("Intraday history", ["5d", "1mo", "3mo"], index=1)
history_daily = st.sidebar.selectbox("Daily / weekly / monthly history", ["1y", "2y", "5y", "10y", "max"], index=2)
all_symbols = st.sidebar.checkbox("Scan complete selected market universe", value=False)
symbol_limit = st.sidebar.slider("Symbols per market (when full scan is OFF)", 1, 50, 10)
cost_bps = st.sidebar.number_input("Estimated round-trip trading cost (bps of price)", min_value=0.0, max_value=100.0, value=2.0, step=0.5)
max_base = st.sidebar.slider("Maximum base candles", 1, 6, 6)
leg_in_atr = st.sidebar.slider("Minimum leg-in size (ATR)", 0.2, 3.0, 0.8, 0.1)
leg_out_atr = st.sidebar.slider("Minimum leg-out body (ATR)", 0.2, 3.0, 0.8, 0.1)
base_range_atr = st.sidebar.slider("Maximum total base range (ATR)", 0.5, 5.0, 2.5, 0.1)
max_hold = st.sidebar.number_input("Maximum holding bars", min_value=20, max_value=5000, value=500, step=20)

st.markdown("### Pattern definitions")
st.markdown(""" 
- **RBR / DBR:** Demand zones (long)
- **RBD / DBD:** Supply zones (short)
- Base: 1–N compact candles; leg-in measured over the three candles before base; leg-out requires an ATR-sized candle closing beyond the base.
- Zone proximal uses the base candle bodies; distal uses the full base wick range. Entry is the first retest of proximal; SL is distal; targets are fixed R multiples.
""")

run = st.button("▶ Run backtest", type="primary", disabled=not (selected_markets and selected_timeframes and selected_rr))
if run:
    if not selected_markets or not selected_timeframes or not selected_rr:
        st.error("Select at least one market, timeframe and R:R target.")
        st.stop()
    config = DetectionConfig(
        max_base_candles=int(max_base),
        min_leg_in_atr=float(leg_in_atr),
        min_leg_out_atr=float(leg_out_atr),
        max_base_range_atr=float(base_range_atr),
    )
    total = sum(len(MARKETS[m]) if all_symbols else min(symbol_limit, len(MARKETS[m])) for m in selected_markets) * len(selected_timeframes)
    progress = st.progress(0.0, text="Preparing historical data…")
    status = st.empty()
    all_zone_frames, all_trade_frames, all_summary_frames, errors = [], [], [], []
    done = 0
    for market in selected_markets:
        symbols = MARKETS[market] if all_symbols else MARKETS[market][:symbol_limit]
        for symbol in symbols:
            for timeframe in selected_timeframes:
                done += 1
                status.write(f"{market} · {symbol} · {timeframe} ({done}/{total})")
                try:
                    data, note = fetch_timeframe(
                        symbol, timeframe, market,
                        intraday_period=history_intraday,
                        daily_period=history_daily,
                    )
                    if data.empty or len(data) < 30:
                        errors.append({"market": market, "symbol": symbol, "timeframe": timeframe, "reason": note or "Insufficient candles"})
                        progress.progress(done / total, text=f"Scanning {symbol} · {timeframe}")
                        continue
                    if len(data) < 60:
                        errors.append({"market": market, "symbol": symbol, "timeframe": timeframe, "reason": "Not enough candles for chronological 70/30 split"})
                        progress.progress(done / total, text=f"Insufficient sample: {symbol} · {timeframe}")
                        continue
                    split_at = int(len(data) * 0.70)
                    samples = [
                        ("In-Sample (first 70%)", data.iloc[:split_at]),
                        ("Out-of-Sample (last 30%)", data.iloc[split_at:]),
                    ]
                    for sample_name, sample_data in samples:
                        zones, trades, _ = run_backtest(
                            sample_data, symbol, market, timeframe,
                            rr_values=selected_rr, config=config, max_holding_bars=int(max_hold),
                        )
                        if not zones.empty:
                            z = zones.copy()
                            z.insert(0, "sample", sample_name)
                            z.insert(1, "market", market)
                            z.insert(2, "symbol", symbol)
                            z.insert(3, "timeframe", timeframe)
                            all_zone_frames.append(z)
                        if not trades.empty:
                            # Apply estimated round-trip cost in R units, without changing gross SL/TP labels.
                            t = trades.copy()
                            t["sample"] = sample_name
                            t["cost_bps"] = float(cost_bps)
                            entry_prices = pd.to_numeric(t.get("entry", pd.Series(np.nan, index=t.index)), errors="coerce")
                            widths = pd.to_numeric(t["zone_width"], errors="coerce")
                            t["cost_r"] = np.where(
                                entry_prices.notna() & widths.gt(0),
                                (entry_prices.abs() * float(cost_bps) / 10000.0) / widths,
                                0.0,
                            )
                            has_entry = t["entry_time"].notna()
                            t.loc[has_entry, "r_multiple"] = t.loc[has_entry, "r_multiple"] - t.loc[has_entry, "cost_r"]
                            all_trade_frames.append(t)
                    progress.progress(done / total, text=f"Scanned {symbol} · {timeframe}")
                except Exception as exc:
                    errors.append({"market": market, "symbol": symbol, "timeframe": timeframe, "reason": str(exc)[:300]})
                    progress.progress(done / total, text=f"Skipped {symbol} · {timeframe}")
    zones_df = pd.concat(all_zone_frames, ignore_index=True) if all_zone_frames else pd.DataFrame()
    trades_df = pd.concat(all_trade_frames, ignore_index=True) if all_trade_frames else pd.DataFrame()
    if not trades_df.empty:
        summary_rows = []
        for (sample, market, timeframe, pattern, rr), group in trades_df.groupby(["sample", "market", "timeframe", "pattern", "rr_target"]):
            metrics = summarize_trades(group)
            summary_rows.append({
                "sample": sample, "market": market, "timeframe": timeframe, "pattern": pattern,
                "rr_target": rr, "zones_found": int(len(group.drop_duplicates(["symbol", "formation_time"]))),
                "sample_quality": "Insufficient (<100 closed trades)" if metrics["trades"] < 100 else "100+ closed trades",
                **metrics,
            })
        summary_df = pd.DataFrame(summary_rows)
    else:
        summary_df = pd.DataFrame()
    st.session_state["sd_research_results"] = {
        "zones": zones_df, "trades": trades_df, "summary": summary_df,
        "errors": pd.DataFrame(errors),
        "config": {
            "markets": selected_markets, "timeframes": selected_timeframes,
            "rr": selected_rr, "intraday_history": history_intraday,
            "daily_history": history_daily, "cost_bps": cost_bps,
            "full_universe": all_symbols, "symbol_limit": symbol_limit,
            "detection": config.__dict__,
        },
    }
    progress.progress(1.0, text="Backtest complete.")
    status.success(f"Completed {done} symbol/timeframe combinations. {len(zones_df)} zones detected; {len(trades_df)} zone/target simulations recorded.")

results = st.session_state.get("sd_research_results")
if results:
    zones_df = results["zones"]
    trades_df = results["trades"]
    summary_df = results["summary"]
    errors_df = results["errors"]

    st.divider()
    st.header("Results")
    if summary_df.empty:
        st.warning("No completed trades found for the selected universe and data window. Check data availability or relax the detection filters.")
    else:
        rr_for_view = st.selectbox("Show target", sorted(summary_df["rr_target"].dropna().unique().tolist()), index=0)
        sample_options = summary_df["sample"].dropna().unique().tolist()
        sample_for_view = st.selectbox("Evaluation sample", sample_options, index=sample_options.index("Out-of-Sample (last 30%)") if "Out-of-Sample (last 30%)" in sample_options else 0)
        view = summary_df[(summary_df["rr_target"] == rr_for_view) & (summary_df["sample"] == sample_for_view)].copy()
        totals = view.groupby("pattern", as_index=False).agg(
            zones=("zones_found", "sum"),
            trades=("trades", "sum"),
            net_r=("net_r", "sum"),
            wins=("wins", "sum"),
            losses=("losses", "sum"),
            timeouts=("timeouts", "sum"),
        )
        totals["win_rate_pct"] = np.where(
            (totals["wins"] + totals["losses"] + totals["timeouts"]) > 0,
            totals["wins"] / (totals["wins"] + totals["losses"] + totals["timeouts"]) * 100, np.nan
        )
        cols = st.columns(4)
        for col, pattern in zip(cols, PATTERNS):
            row = totals[totals["pattern"] == pattern]
            if row.empty:
                col.metric(pattern, "No trades")
            else:
                col.metric(pattern, f"{row.iloc[0]['net_r']:.1f} R", f"{row.iloc[0]['win_rate_pct']:.1f}% win · {int(row.iloc[0]['trades'])} trades")
        st.subheader(f"Four patterns — {sample_for_view} — separate results")
        display = view.sort_values(["market", "timeframe", "pattern"])
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.subheader("Pattern comparison")
        chart_data = totals.melt(id_vars="pattern", value_vars=["net_r"], var_name="metric", value_name="value")
        st.plotly_chart(px.bar(chart_data, x="pattern", y="value", title=f"Net R by pattern · target {rr_for_view}:1"), use_container_width=True)
        st.subheader("Market and timeframe comparison")
        st.dataframe(
            view.pivot_table(index=["market", "timeframe"], columns="pattern", values="net_r", aggfunc="sum").reset_index(),
            use_container_width=True, hide_index=True,
        )
        st.subheader("Trade-level audit")
        wanted = st.multiselect("Filter patterns", list(PATTERNS), default=list(PATTERNS))
        filtered = trades_df[trades_df["pattern"].isin(wanted)] if not trades_df.empty else trades_df
        st.dataframe(filtered, use_container_width=True, hide_index=True)
    if not zones_df.empty:
        st.subheader("Detected zones")
        st.dataframe(zones_df, use_container_width=True, hide_index=True)
    if not errors_df.empty:
        with st.expander(f"Data gaps / skipped combinations ({len(errors_df)})"):
            st.dataframe(errors_df, use_container_width=True, hide_index=True)

    st.subheader("Download research files")
    c1, c2, c3, c4 = st.columns(4)
    for col, label, frame, filename in [
        (c1, "Zones CSV", zones_df, "supply_demand_zones.csv"),
        (c2, "Trades CSV", trades_df, "supply_demand_trades.csv"),
        (c3, "Summary CSV", summary_df, "supply_demand_summary.csv"),
        (c4, "Errors CSV", errors_df, "data_gaps.csv"),
    ]:
        col.download_button(label, frame.to_csv(index=False).encode("utf-8"), filename, "text/csv", disabled=frame.empty)
    config_json = pd.Series(results["config"]).to_json(indent=2)
    st.download_button("Download run configuration", config_json, "backtest_config.json", "application/json")

    # Multi-sheet Excel export for offline analysis.
    excel_buffer = io.BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        zones_df.to_excel(writer, sheet_name="Zones", index=False)
        trades_df.to_excel(writer, sheet_name="Trades", index=False)
        summary_df.to_excel(writer, sheet_name="Summary", index=False)
        errors_df.to_excel(writer, sheet_name="Data Gaps", index=False)
        pd.DataFrame([results["config"]]).to_excel(writer, sheet_name="Configuration", index=False)
    st.download_button("Download complete Excel workbook", excel_buffer.getvalue(),
                       "supply_demand_backtest.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # Concise PDF report with the complete run's summary.
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(pdf_buffer, pagesize=landscape(A4))
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Supply &amp; Demand Backtest Report", styles["Title"]),
        Paragraph("RBR · DBR · RBD · DBD | Historical research only", styles["Normal"]),
        Spacer(1, 12),
        Paragraph("Configuration: " + str(results["config"]), styles["BodyText"]),
        Spacer(1, 12),
    ]
    pdf_table = summary_df.head(150).copy()
    if not pdf_table.empty:
        pdf_table = pdf_table.replace([np.inf, -np.inf], np.nan).fillna("")
        table_data = [list(pdf_table.columns)] + pdf_table.astype(str).values.tolist()
        table = Table(table_data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#263648")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)
    story.extend([Spacer(1, 10), Paragraph(
        "Limitations: provider data coverage, OHLC intrabar ambiguity, simplified fills and estimated costs can affect results. Out-of-sample historical performance does not guarantee future results.",
        styles["BodyText"]
    )])
    doc.build(story)
    st.download_button("Download PDF report", pdf_buffer.getvalue(),
                       "supply_demand_backtest.pdf", "application/pdf")

st.sidebar.divider()
if st.sidebar.button("Clear cached market data"):
    clear_data_cache()
    st.sidebar.success("Market-data cache cleared.")
