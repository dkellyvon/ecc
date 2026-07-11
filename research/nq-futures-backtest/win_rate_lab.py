#!/usr/bin/env python3
"""Win-rate lab: empirically test popular 'high win rate' strategies from
trading sites on our Nasdaq-100 daily data, with costs.

These systems enter/exit on the close (market-on-close order at 15:58),
so this uses a close-fill simulator, unlike backtest.run_daily's
next-open fills. Costs: cash-CFD style, 1-pt round-trip spread
($20/pt sizing => $10/side), no swap (holds are 1-6 days; adds ~0.03%/day
drag at 2024 rates — noted in the report).
"""
import argparse
import os

import numpy as np
import pandas as pd

import backtest as bt
import strategies as st

COST_SIDE = 10.0  # $ per side at $20/pt: half of a 1-pt spread


def run_close_fill(daily: pd.DataFrame, target: pd.Series) -> pd.DataFrame:
    """Fill position changes on the close of the signal day; return trades."""
    c = daily.close.values
    tgt = target.reindex(daily.index).fillna(0).astype(int).values
    trades = []
    held, entry_px, entry_i = 0, 0.0, 0
    for t in range(len(daily)):
        if tgt[t] != held:
            if held != 0:
                side = 1 if held > 0 else -1
                pts = side * (c[t] - entry_px)
                trades.append({
                    "entry_date": daily.index[entry_i],
                    "exit_date": daily.index[t], "side": side,
                    "points": pts,
                    "dollars": pts * bt.POINT_VALUE - 2 * COST_SIDE,
                    "days": t - entry_i,
                })
            if tgt[t] != 0:
                entry_px, entry_i = c[t], t
            held = tgt[t]
    return pd.DataFrame(trades)


def stats(trades: pd.DataFrame, name: str) -> dict:
    if not len(trades):
        return {"strategy": name, "trades": 0}
    w = trades[trades.dollars > 0].dollars
    l = trades[trades.dollars <= 0].dollars
    eq = trades.dollars.cumsum()
    dd = (eq - eq.cummax()).min()
    return {
        "strategy": name,
        "win_rate_pct": round(100 * len(w) / len(trades), 1),
        "trades": len(trades),
        "net_profit": round(trades.dollars.sum()),
        "avg_win": round(w.mean()) if len(w) else 0,
        "avg_loss": round(l.mean()) if len(l) else 0,
        "payoff": round(abs(w.mean() / l.mean()), 2) if len(l) and len(w) else np.inf,
        "profit_factor": round(w.sum() / -l.sum(), 2) if len(l) and l.sum() < 0 else np.inf,
        "max_dd": round(dd),
        "avg_days_held": round(trades.days.mean(), 1),
        "expectancy": round(trades.dollars.mean()),
    }


# ---- the contenders ------------------------------------------------------

def double_seven(d):
    """Connors Double 7: uptrend, buy 7-day low close, sell 7-day high."""
    up = d.close > d.close.rolling(200).mean()
    low7 = d.close <= d.close.rolling(7).min()
    high7 = d.close >= d.close.rolling(7).max()
    pos, holding = np.zeros(len(d), dtype=int), 0
    for i in range(len(d)):
        if holding == 0 and up.iloc[i] and low7.iloc[i]:
            holding = 1
        elif holding == 1 and high7.iloc[i]:
            holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def rsi2_85(d, buy=15, sell=85):
    """RSI(2) < 15 with RSI(30) > 50 regime, exit RSI(2) > 85."""
    r2, r30 = st._rsi(d.close, 2), st._rsi(d.close, 30)
    pos, holding = np.zeros(len(d), dtype=int), 0
    for i in range(len(d)):
        if holding == 0 and r30.iloc[i] > 50 and r2.iloc[i] < buy:
            holding = 1
        elif holding == 1 and r2.iloc[i] > sell:
            holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def rsi2_extreme(d):
    return rsi2_85(d, buy=5, sell=70)


def three_down_days(d, max_hold=5):
    """3 straight lower closes in an uptrend; exit first up close/5 days."""
    up = d.close > d.close.rolling(200).mean()
    dn3 = ((d.close < d.close.shift(1)) & (d.close.shift(1) < d.close.shift(2))
           & (d.close.shift(2) < d.close.shift(3)))
    pos, holding, held_days = np.zeros(len(d), dtype=int), 0, 0
    for i in range(1, len(d)):
        if holding == 0 and up.iloc[i] and dn3.iloc[i]:
            holding, held_days = 1, 0
        elif holding == 1:
            held_days += 1
            if d.close.iloc[i] > d.close.iloc[i - 1] or held_days >= max_hold:
                holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def turnaround_tuesday(d):
    """Buy Monday's close if Monday closed below Friday's close; exit on
    the first close above entry, or after 5 sessions."""
    dow = d.index.dayofweek
    pos, holding, held_days, entry = np.zeros(len(d), dtype=int), 0, 0, 0.0
    for i in range(1, len(d)):
        if holding == 0:
            if dow[i] == 0 and d.close.iloc[i] < d.close.iloc[i - 1]:
                holding, held_days, entry = 1, 0, d.close.iloc[i]
        else:
            held_days += 1
            if d.close.iloc[i] > entry or held_days >= 5:
                holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def gap_fade_trades(d, min_gap_pct=0.3):
    """Fade opening gaps intraday: gap up => short open, cover close;
    gap down => buy open, sell close. Daily-bar approximation."""
    gap = (d.open - d.close.shift(1)) / d.close.shift(1) * 100
    recs = []
    for i in range(1, len(d)):
        g = gap.iloc[i]
        if pd.isna(g) or abs(g) < min_gap_pct:
            continue
        side = -1 if g > 0 else 1
        pts = side * (d.close.iloc[i] - d.open.iloc[i])
        recs.append({"entry_date": d.index[i], "exit_date": d.index[i],
                     "side": side, "points": pts,
                     "dollars": pts * bt.POINT_VALUE - 2 * COST_SIDE,
                     "days": 0})
    return pd.DataFrame(recs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    d = pd.read_csv(os.path.join(args.data, "daily.csv"),
                    index_col=0, parse_dates=True)

    rows = []
    for name, fn in {
        "double_seven": double_seven,
        "rsi2_15_85": rsi2_85,
        "rsi2_5_70": rsi2_extreme,
        "three_down_days": three_down_days,
        "turnaround_tuesday": turnaround_tuesday,
    }.items():
        rows.append(stats(run_close_fill(d, fn(d)), name))
    rows.append(stats(gap_fade_trades(d, 0.3), "gap_fade_0.3pct"))
    rows.append(stats(gap_fade_trades(d, 1.0), "gap_fade_1pct"))

    # reference: the chosen swing strategy, same close-fill accounting
    rows.append(stats(run_close_fill(d, st.macd_trend(d, 12, 26, 6)),
                      "macd_12_26_6 (ours)"))

    t = pd.DataFrame(rows).sort_values("win_rate_pct", ascending=False)
    print(t.to_string(index=False))
    t.to_csv(os.path.join(args.out, "win_rate_lab.csv"), index=False)


if __name__ == "__main__":
    main()
