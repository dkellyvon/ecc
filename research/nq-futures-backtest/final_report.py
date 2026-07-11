#!/usr/bin/env python3
"""Charts + tables for the selected strategy (MACD 12/26/6 long/flat)."""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import pandas as pd

import backtest as bt
import strategies as st

# dataviz reference palette (light mode)
BLUE, AQUA, YELLOW, VIOLET, RED = ("#2a78d6", "#1baf7a", "#eda100",
                                   "#4a3aa7", "#e34948")
GRAY = "#52514e"
GRID = dict(alpha=0.18, linewidth=0.8)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", **GRID)
    ax.set_axisbelow(True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--charts", default="charts")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.charts, exist_ok=True)

    daily = pd.read_csv(os.path.join(args.data, "daily.csv"),
                        index_col=0, parse_dates=True)

    winner = bt.run_daily(daily, st.macd_trend(daily, 12, 26, 6))
    bh = bt.run_daily(daily, st.buy_hold(daily))
    don = bt.run_daily(daily, st.donchian(daily, 20, 10))
    sma = bt.run_daily(daily, st.sma_cross(daily, 50, 200))

    winner["trades"].to_csv(os.path.join(args.out, "winner_trades.csv"),
                            index=False)

    # ---- equity comparison ----------------------------------------------
    fig, ax = plt.subplots(figsize=(12, 6.5))
    series = [("MACD 12/26/6 long/flat", winner, BLUE, 2.0),
              ("Buy & hold", bh, GRAY, 1.4),
              ("Donchian 20/10", don, AQUA, 1.4),
              ("SMA 50/200", sma, YELLOW, 1.4)]
    for label, res, color, lw in series:
        eq = res["equity"]
        ax.plot(eq.index, eq.values, color=color, linewidth=lw, label=label)
        ax.annotate(label, (eq.index[-1], eq.iloc[-1]),
                    xytext=(6, 0), textcoords="offset points",
                    color=color, fontsize=9, va="center")
    ax.axvline(pd.Timestamp("2015-01-01"), color=GRAY, ls="--", lw=0.9)
    ax.text(pd.Timestamp("2015-02-01"), ax.get_ylim()[1] * 0.97,
            "out-of-sample →", color=GRAY, fontsize=9, va="top")
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("${x:,.0f}"))
    ax.set_title("NQ swing strategies — 1 contract, $25k base, "
                 "commission + slippage included (2005–2020)")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    style(ax)
    ax.margins(x=0.09)
    fig.tight_layout()
    fig.savefig(os.path.join(args.charts, "equity_comparison.png"), dpi=120)

    # ---- drawdown ---------------------------------------------------------
    fig, ax = plt.subplots(figsize=(12, 4.2))
    for label, res, color in [("MACD 12/26/6", winner, BLUE),
                              ("Buy & hold", bh, GRAY)]:
        eq = res["equity"]
        dd = eq - eq.cummax()
        ax.fill_between(dd.index, dd.values, 0, color=color, alpha=0.35,
                        label=label, linewidth=0)
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("${x:,.0f}"))
    ax.set_title("Drawdown ($ per contract)")
    ax.legend(frameon=False, fontsize=9, loc="lower left")
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(args.charts, "drawdown.png"), dpi=120)

    # ---- yearly P&L -------------------------------------------------------
    yearly = winner["pnl"].groupby(winner["pnl"].index.year).sum()
    yearly_bh = bh["pnl"].groupby(bh["pnl"].index.year).sum()
    tbl = pd.DataFrame({"macd_12_26_6": yearly.round(0),
                        "buy_hold": yearly_bh.round(0)})
    tbl.to_csv(os.path.join(args.out, "yearly_pnl.csv"))
    print(tbl.to_string())

    fig, ax = plt.subplots(figsize=(12, 4.5))
    colors = [BLUE if v >= 0 else RED for v in yearly.values]
    ax.bar(yearly.index.astype(str), yearly.values, color=colors, width=0.62)
    for x, v in zip(yearly.index.astype(str), yearly.values):
        ax.annotate(f"{v/1000:,.0f}k", (x, v),
                    xytext=(0, 5 if v >= 0 else -13),
                    textcoords="offset points", ha="center", fontsize=8,
                    color=GRAY)
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("${x:,.0f}"))
    ax.axhline(0, color=GRAY, lw=0.9)
    ax.set_title("MACD 12/26/6 long/flat — P&L by year ($, 1 contract)")
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(args.charts, "yearly_pnl.png"), dpi=120)

    print("\nfull-period:", bt.metrics(winner, "macd_12_26_6"))


if __name__ == "__main__":
    main()
