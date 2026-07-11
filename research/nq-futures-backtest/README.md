# NQ Futures — Strategy Research & Backtest

Research project: backtest multiple NQ (E-mini Nasdaq-100) strategies on
15.4 years of data, pick the most robust one, and ship it as a
TradingView indicator with webhook-ready alerts for automation.

**Winner: MACD trend filter (12/26/6), long/flat, daily bars.**

## TL;DR results (1 contract, $25k base, all costs included)

| | MACD 12/26/6 long/flat | Buy & hold |
|---|---|---|
| Net profit 2005–2020 | **$127,239** | $148,009 |
| Sharpe | **0.77** | 0.52 |
| Max drawdown | **-$24,848** | -$55,968 |
| Profit factor | 2.23 | — |
| Win rate | 49.2% | — |
| Trades (15.4 yrs) | 177 (~1/month) | — |
| Time in market | 52% | 100% |
| Worst year | -$8,251 (2008) | -$17,734 (2008) |

It captures ~86% of buy-and-hold's profit while being in the market only
half the time, with **less than half the drawdown** — and it made +$35.9k
in 2020 out-of-sample by side-stepping the COVID crash (buy & hold: +$5k
after a -$56k drawdown).

![equity](charts/equity_comparison.png)
![drawdown](charts/drawdown.png)
![yearly](charts/yearly_pnl.png)

## Data

- Source: Oanda NAS100 CFD 1-minute bars, 2005-01 → 2020-05 (4.28M bars),
  from the public [FutureSharks/financial-data](https://github.com/FutureSharks/financial-data)
  dataset. The CFD tracks the Nasdaq-100 index that NQ prices off; point
  moves are near-identical for strategy comparison. `fetch-data.sh`
  re-downloads it; the derived daily bars are committed at `data/daily.csv`.
- Sessions: Globex trade dates (17:00 ET cut), holidays/weekend stubs
  removed, bad bars filtered.
- Covers the 2008 crash, 2010-2015 grind, 2018 Q4, and the 2020 COVID
  crash — four distinct regimes.

## Cost model (per contract)

$2.10 commission + 1 tick (0.25 pt = $5) slippage **per side** →
~$14.20 per round turn. Signals fire on the daily close; fills happen at
the **next session open** (no look-ahead anywhere).

## What was tested

15 strategy variants across four families, split **in-sample 2005–2014 /
out-of-sample 2015–2020** (`results/summary.csv`):

| Family | Best variant | Sharpe full / OOS | Verdict |
|---|---|---|---|
| Momentum | MACD 12/26/6 long-flat | **0.77 / 1.11** | ✅ winner |
| Trend cross | SMA 50/200 long-flat | 0.42 / 0.40 | works, huge DD, 11 trades |
| Channel breakout | Donchian 20/10 | 0.39 / 0.41 | ok, weaker |
| Mean reversion | RSI-2 (Connors) | 0.32 / 0.21 | decayed OOS — edge fading |
| Intraday ORB | 15m & 30m open-range breakout | **-0.31 / -0.34** | ❌ loses after costs |
| Any + shorts | MACD long/short | 0.24 | shorting NQ destroys the edge |

Two findings worth as much as the winner:

1. **Opening-range breakout lost money in every variant** (15m/30m range,
   MOC exit, 2R target, trend filter) once realistic friction is charged —
   ~3,900 trades × small edge < $14.20/RT. If you trade ORB manually,
   measure your fills carefully.
2. **No shorts.** Every strategy got worse when allowed to short. NQ's
   downside is fast but rare; long/flat is the right posture for a system.

## ICC method (smart-money concepts) — tested

`icc_backtest.py` codifies the ICC template (Indication = 1H structure
break, Correction = 38-62% retrace on 5m, Continuation = minor-structure
break entry, stop at correction low, R-multiple targets) and runs it on
15 years of 5-minute data. **All 13 tested variants lose money**
(PF 0.77-0.95): 2R/3R targets, NY-killzone filter, longs-only, swing
holds, deeper retraces, stronger pivots (`results/icc_results.csv`,
`results/icc_sweep.csv`). The best variants converge toward breakeven
minus costs — i.e. the mechanical pattern itself is a coin flip and the
spread eats the rest. Any real ICC edge must come from the discretionary
overlay, which can't be verified in a backtest. Caveat: this is one
faithful mechanization of an inherently discretionary method.

## Why MACD 12/26/6 is the pick (robustness, not luck)

- Full 60-combo parameter sweep (fast 8–16, slow 21–35, signal 6–12):
  **100% of combos profitable**, median Sharpe 0.64, worst 0.41
  (`results/macd_sweep.csv`). The edge is structural, not a fitted spike.
- Faster signal (6 vs 9 vs 12) improves results *systematically* across
  the whole grid — it's a pattern, not cherry-picking.
- In-sample Sharpe 0.54 → out-of-sample 1.11. It got *better* in the
  unseen window while the best in-sample strategy (RSI-2) decayed.
- Optional 200-SMA regime filter: cuts max DD to -$14.7k at the cost of
  ~$26k profit — available as a toggle in the indicator.

## Files

| File | Purpose |
|---|---|
| `prep_data.py` | raw minute csvs → clean minute/RTH/daily bars |
| `backtest.py` | engine: daily next-open execution + intraday ORB, cost model, metrics |
| `strategies.py` | all signal generators |
| `run_backtests.py` | run everything, IS/OOS split, summary table |
| `sweep_macd.py` | 60-combo robustness sweep + variants |
| `final_report.py` | charts + yearly tables for the winner |
| `pine/nq-macd-swing-indicator.pine` | **the indicator** — signals, alerts, webhook JSON |
| `pine/nq-macd-swing-strategy.pine` | strategy version to re-verify on current TradingView NQ data |
| `results/`, `charts/` | outputs committed for review |

Reproduce: `bash fetch-data.sh /tmp/nq-raw && python3 prep_data.py --raw
/tmp/nq-raw/pyfinancialdata/data/currencies/oanda/NAS100_USD --out
/tmp/nqwork && python3 run_backtests.py --data /tmp/nqwork` (needs
`pandas`, `matplotlib`).

## Using the indicator

1. TradingView → Pine editor → paste `nq-macd-swing-indicator.pine` →
   add to a **daily** NQ1! chart.
2. Blue ▲ LONG = buy next open; red ▼ FLAT = exit next open. Background
   tint shows the current regime.
3. First, paste the **strategy** version and check the Strategy Tester on
   2021→today data — the research set ends May 2020 and you should see
   the edge hold on unseen data before risking money.

## Trading it on US Tech 100 cash (CFD) instead of NQ

The signals are identical — the research data *is* a NAS100 cash CFD feed —
but the cost structure changes: spread instead of commission, and
overnight **swap/financing** on every night you hold a long. Re-run of the
winner under CFD economics (`cfd_costs.py`, normalized to $20/pt so the
numbers compare 1:1 with the futures tables; scale to your $/pt lot size):

| Scenario | Net profit | Sharpe | Max DD |
|---|---|---|---|
| NQ futures ($14.20/RT) | $127,239 | 0.77 | -$24,848 |
| Cash CFD, 1-pt spread, no swap | $126,212 | 0.77 | -$24,900 |
| Cash CFD, 1-pt spread + swap (Fed Funds + 2.5%) | **$103,599** | **0.63** | -$26,061 |
| Cash CFD, 3-pt spread + swap | $96,519 | 0.59 | -$26,421 |

Takeaways:

- **The edge survives CFD costs.** Swap cost ~$22.6k over 15.4 years
  (~$1.5k/yr per $20/pt of size at 2019-level rates — more at today's
  rates, so check your broker's long swap on US Tech 100).
- **The relative advantage vs buy & hold grows on CFD**: holding the index
  24/7 pays swap on 100% of nights (buy & hold drops to Sharpe 0.38,
  -$56k DD) while the strategy pays on only ~52%.
- Spread sensitivity is mild for a ~monthly swing system: tripling the
  spread costs ~7% of profit.
- Sizing on CFD is flexible: at a broker where 1 lot = $10/pt, the
  backtest's $20/pt equals 2 lots; per the DD math, keep total size near
  $20/pt per $40-50k equity (e.g. $2/pt per $4-5k account).
- If your broker charges a fat swap, the same signals on **MNQ micro
  futures** avoid financing entirely — worth comparing side by side.

## Path to full automation

Signals fire at most once per day at the close, which makes this easy to
automate in stages:

1. **Now — alerts:** create a TradingView alert on the indicator
   ("Any alert() function call"). You get push/SMS and place the order
   yourself at the open.
2. **Semi-auto — webhook bridge:** point the same alert's webhook at an
   execution bridge and start in paper mode. The indicator already emits
   the JSON payload (`{"ticker":"NAS100","action":"buy",...}`).
   - Futures (NQ/MNQ): [TradersPost](https://traderspost.io) →
     Tradovate / Tradestation / IronBeam.
   - Cash CFD on MT4/MT5 (most "US Tech 100" brokers and prop firms):
     [PineConnector](https://pineconnector.com) — TradingView webhook →
     an EA running in your terminal places the order.
   - cTrader brokers: cTrader Open API or a webhook relay like Cracked
     Market/ctrader-webhooks.
3. **Full-auto — own bot:** a small script against the broker's API
   (Oanda v20 REST is the simplest for NAS100 cash; Tradovate REST or
   IBKR for futures) that computes the MACD state near the daily close
   and sends the order. The daily cadence means no colocation/latency
   concerns; ~50 lines of code reusing `strategies.py:macd_trend`. On
   MT5 the strategy is also trivially expressible as a native Expert
   Advisor with no TradingView dependency.

Recommended sizing: the strategy's max historical DD is ~$25k/contract —
trade 1 contract per **$40–50k** of account (or 1 MNQ micro per $4–5k,
identical signals, 1/10 the size) to survive a worse-than-history run.

## Honest caveats

- Research data ends May 2020; validate 2021→today with the Pine strategy
  version before trading it (regimes change — 2022's bear market is
  unseen by this backtest).
- CFD data is a close proxy for NQ, not NQ itself (basis/roll ignored;
  session volume differs). Daily-bar signals are robust to this.
- Results are 1-contract, non-compounded, and assume next-open fills with
  1-tick slippage; a market-on-open order on NQ realistically fills
  within that.
- A 0.77 Sharpe strategy **will** have losing years (2006, 2008, 2011,
  2018 here) and 6+ month flat stretches. The system only works if you
  take every signal.
- Nothing here is financial advice; it's a research framework with
  reproducible code.
