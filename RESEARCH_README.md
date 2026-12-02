# Supply & Demand Research Lab

A standalone Streamlit research app for independently testing RBR, DBR, RBD and DBD formations across India, USA and Forex instruments.

## Safety / separation

This research feature is isolated from the live dashboard. It does not import or modify `app.py`, `pattern_engine.py`, Telegram alert bots, daily reports, GitHub Actions workflows, or the existing production Entry / SL / Target logic.

## Run

Install the research-only dependencies:

```bash
pip install -r research_requirements.txt
streamlit run research_app.py
```

## Included files

- `research_app.py` — separate Streamlit interface, run controls, tables and CSV exports.
- `research_engine.py` — independent formation detection, first-retest simulation and R-multiple metrics.
- `research_data.py` — Yahoo Finance / yfinance historical data adapter and timeframe aggregation.
- `research_universe.py` — liquid starter watchlists for India, USA and Forex.

## Starter universe

- India: 50 large / liquid NSE symbols.
- USA: 46 large-cap / widely traded stocks and ETFs.
- Forex: 28 major and cross currency pairs.

These are configurable research watchlists, not investment recommendations. Symbols can be delisted, renamed or unsupported by the data provider.

## Timeframes

The app exposes 5m, 10m, 15m, 30m, 45m, 60m, 75m, 90m, 120m, 125m, 180m, 240m, 360m, 480m, 600m, 720m, 960m, 1d, 1wk and 1mo.

- Intraday bars are aggregated from Yahoo Finance 5-minute candles. Consequently 1m and 2m are not offered; 5-minute data cannot reconstruct them.
- Daily, weekly and monthly bars use Yahoo Finance daily history.
- Provider history limits differ by interval and symbol. Missing data is recorded in the Data Gaps table. The app cannot guarantee identical coverage across markets or timeframes.
- Aggregated intraday candles use a session offset for India and USA. Validate session alignment for each instrument and feed before using the results.

## Initial pattern rules

These are explicit, mechanical starting assumptions for reproducible testing, not a claim that every educator uses identical definitions:

1. Leg-in direction is the net move across the three candles immediately before the base, measured against ATR.
2. Base contains 1 to 6 candles; each base candle body must be no more than 60% of its range, and total base range must be within the configured ATR multiple.
3. The first candle after the base must have a body above the configured ATR threshold and close beyond the base range in its direction.
4. Rally → Base → Rally = RBR (Demand); Drop → Base → Rally = DBR (Demand); Rally → Base → Drop = RBD (Supply); Drop → Base → Drop = DBD (Supply).
5. Demand proximal is the highest base body price and distal is the lowest base wick. Supply proximal is the lowest base body price and distal is the highest base wick.
6. Entry is the first later retest of proximal; stop is distal; target is the selected fixed R multiple.
7. If SL and TP are both touched in one OHLC candle, SL is counted first (conservative assumption).

## Validation design

Each symbol/timeframe data series is split chronologically: first 70% In-Sample, final 30% Out-of-Sample. The two sections are tested independently to avoid using zones formed in the first section as trades in the second. The app reports each pattern separately for each market, timeframe, sample and target multiple.

Minimum sample sizes are not automatically guaranteed. Treat small samples as inconclusive. Compare the out-of-sample result with the in-sample result and avoid selecting parameters solely because they maximize historical results.

## Costs and execution assumptions

The UI includes an estimated round-trip cost in basis points of entry price, converted to R units using the zone width. This is a simplified cost model. It does not know your broker's actual commissions, taxes, exchange fees, spread, financing, borrow fees, slippage or market impact. For Forex, a single bps assumption may not accurately represent pip spreads. Replace it with instrument-specific costs before relying on net results.

## Important limitations

- OHLC bars cannot reveal the true sequence of intrabar price movement. SL-first tie handling is deliberately conservative but does not reconstruct tick execution.
- The first retest is simulated at the proximal price, which assumes a limit-style fill; gaps, partial fills and queue priority are not modeled.
- Open trades at the end of the sample are not counted as closed wins/losses.
- The current detector is a baseline research hypothesis. Change one rule at a time and record each configuration.
- Yahoo Finance data may be delayed, incomplete, adjusted, revised or unavailable for some symbols. Do not treat this as exchange-grade tick data.
- No profitability is promised or implied. Backtests are not live-trading results and do not guarantee future performance.

## Production deployment

Deploy this file as a separate Streamlit app entry point (`research_app.py`) using the `sd-research-backtest` branch. Do not replace the existing production app entry point.
