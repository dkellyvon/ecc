#!/usr/bin/env python3
"""Backtest engine for NQ futures strategies.

Cost model (per contract, per side):
  commission $2.10 + exchange fees ~ $4.20 round turn
  slippage   1 tick (0.25 pt = $5.00)
Point value $20 (NQ e-mini). All results assume a fixed 1-contract size on a
$25,000 account base, no compounding, so strategies are directly comparable.
"""
import numpy as np
import pandas as pd

POINT_VALUE = 20.0
TICK = 0.25
COMMISSION_SIDE = 2.10
SLIPPAGE_PT = TICK          # 1 tick per side
ACCOUNT_BASE = 25_000.0
COST_SIDE = COMMISSION_SIDE + SLIPPAGE_PT * POINT_VALUE  # $7.10/side


def run_daily(daily: pd.DataFrame, target: pd.Series,
              cost_side: float = COST_SIDE,
              financing: "pd.Series | float | None" = None) -> dict:
    """Execute a daily-bar strategy.

    `target[t]` is the desired position (-1/0/+1 contracts) decided on the
    close of day t; it is filled at the next day's open. P&L is marked to
    market daily.

    `cost_side` is the all-in dollar cost per side per contract (futures:
    commission + tick slippage; cash CFD: half the spread in dollars).
    `financing`, if given, is an annual overnight-financing rate (scalar,
    or a Series indexed by year) charged on notional while a long position
    is held — the cash-CFD swap. Futures embed carry in the basis, so
    leave it None for futures.
    """
    df = daily
    tgt = target.reindex(df.index).fillna(0).astype(int)
    if financing is not None and np.isscalar(financing):
        financing = pd.Series(financing,
                              index=range(df.index.year.min(),
                                          df.index.year.max() + 1))
    o, c = df["open"].values, df["close"].values
    tgt_v = tgt.values

    n = len(df)
    pnl = np.zeros(n)
    held_arr = np.zeros(n, dtype=int)
    trades = []
    held = 0
    entry_px = 0.0
    entry_i = 0

    for t in range(1, n):
        overnight = held * (o[t] - c[t - 1])
        want = tgt_v[t - 1]
        cost = 0.0
        day_pnl_extra = 0.0
        if want != held:
            delta = abs(want - held)
            cost = delta * cost_side
            fill = o[t]
            if held != 0:  # closing (or flipping through) a position
                side = 1 if held > 0 else -1
                trades.append({
                    "entry_date": df.index[entry_i], "exit_date": df.index[t],
                    "side": side,
                    "points": side * (fill - entry_px),
                    "dollars": side * (fill - entry_px) * POINT_VALUE
                               - 2 * cost_side,
                })
            if want != 0:
                entry_px = fill
                entry_i = t
            held = want
        day = held * (c[t] - o[t])
        pnl[t] = (overnight + day + day_pnl_extra) * POINT_VALUE - cost
        if financing is not None and held > 0:
            rate = float(financing.get(df.index[t].year, financing.iloc[-1]))
            pnl[t] -= held * c[t] * POINT_VALUE * rate / 252
        held_arr[t] = held

    equity = ACCOUNT_BASE + np.cumsum(pnl)
    return {
        "pnl": pd.Series(pnl, index=df.index),
        "equity": pd.Series(equity, index=df.index),
        "held": pd.Series(held_arr, index=df.index),
        "trades": pd.DataFrame(trades),
    }


def metrics(result: dict, name: str = "") -> dict:
    pnl, equity, held = result["pnl"], result["equity"], result["held"]
    trades = result["trades"]
    years = (pnl.index[-1] - pnl.index[0]).days / 365.25
    net = float(pnl.sum())
    ann_ret = pnl.mean() * 252 / ACCOUNT_BASE
    sd = pnl.std()
    sharpe = float(pnl.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    peak = equity.cummax()
    dd = equity - peak
    max_dd = float(dd.min())
    wins = losses = 0.0
    win_rate = pf = avg_trade = 0.0
    if len(trades):
        wins = trades.loc[trades.dollars > 0, "dollars"].sum()
        losses = -trades.loc[trades.dollars <= 0, "dollars"].sum()
        win_rate = float((trades.dollars > 0).mean())
        pf = float(wins / losses) if losses > 0 else np.inf
        avg_trade = float(trades.dollars.mean())
    return {
        "strategy": name,
        "net_profit": round(net),
        "ann_return_pct": round(100 * ann_ret, 1),
        "sharpe": round(sharpe, 2),
        "max_dd": round(max_dd),
        "ret_over_dd": round(net / abs(max_dd), 2) if max_dd < 0 else np.inf,
        "profit_factor": round(pf, 2),
        "win_rate_pct": round(100 * win_rate, 1),
        "trades": int(len(trades)),
        "avg_trade": round(avg_trade),
        "exposure_pct": round(100 * float((held != 0).mean()), 1),
        "years": round(years, 1),
    }


def run_orb(rth: pd.DataFrame, or_minutes: int = 15, target_r: float = 0.0,
            trend_filter: pd.Series | None = None,
            exit_time: str = "15:55") -> dict:
    """Opening range breakout on RTH minute bars.

    First `or_minutes` after 09:30 define the range. A stop order one tick
    beyond each side; first fill wins, one trade per day. Initial stop is the
    opposite side of the range; optional profit target at `target_r` times
    the range; otherwise exit MOC at `exit_time`.
    `trend_filter` (daily, +1 long-only / -1 short-only / 0 both allowed,
    indexed by date) restricts direction, evaluated with prior-day info.
    """
    import datetime as dt
    or_end = (dt.datetime(2000, 1, 1, 9, 30)
              + dt.timedelta(minutes=or_minutes)).time()
    exit_t = dt.time(*map(int, exit_time.split(":")))

    days = rth.groupby(rth.index.date)
    recs = []
    for day, bars in days:
        if len(bars) < or_minutes + 30:
            continue
        t = bars.index.time
        orb = bars[t < or_end]
        rest = bars[(t >= or_end) & (t <= exit_t)]
        if len(orb) < max(3, or_minutes // 3) or len(rest) < 10:
            continue
        hi, lo = orb.high.max(), orb.low.min()
        rng = hi - lo
        if rng <= 0:
            continue
        long_trig, short_trig = hi + TICK, lo - TICK
        allow_long = allow_short = True
        if trend_filter is not None:
            f = trend_filter.asof(pd.Timestamp(day) - pd.Timedelta(days=1))
            if f == 1:
                allow_short = False
            elif f == -1:
                allow_long = False
        side = 0
        entry = stop = tgt = 0.0
        exit_px = None
        for ts, b in rest.iterrows():
            if side == 0:
                if allow_long and b.high >= long_trig:
                    side = 1
                    entry = max(long_trig, b.open) + SLIPPAGE_PT
                    stop, tgt = lo, entry + target_r * rng
                    # stop could be hit same bar after entry: conservative
                    if b.close <= stop and b.low <= stop:
                        exit_px = stop - SLIPPAGE_PT
                        break
                elif allow_short and b.low <= short_trig:
                    side = -1
                    entry = min(short_trig, b.open) - SLIPPAGE_PT
                    stop, tgt = hi, entry - target_r * rng
                    if b.close >= stop and b.high >= stop:
                        exit_px = stop + SLIPPAGE_PT
                        break
            else:
                if side == 1:
                    if b.low <= stop:
                        exit_px = min(stop, b.open) - SLIPPAGE_PT
                        break
                    if target_r > 0 and b.high >= tgt:
                        exit_px = max(tgt, b.open)
                        break
                else:
                    if b.high >= stop:
                        exit_px = max(stop, b.open) + SLIPPAGE_PT
                        break
                    if target_r > 0 and b.low <= tgt:
                        exit_px = min(tgt, b.open)
                        break
        if side == 0:
            continue
        if exit_px is None:
            exit_px = rest.close.iloc[-1]
        points = side * (exit_px - entry)
        recs.append({
            "entry_date": pd.Timestamp(day), "exit_date": pd.Timestamp(day),
            "side": side, "points": points,
            "dollars": points * POINT_VALUE - 2 * COMMISSION_SIDE,
        })
    trades = pd.DataFrame(recs)
    pnl = trades.set_index("entry_date").dollars.groupby(level=0).sum()
    idx = pd.DatetimeIndex(sorted(set(rth.index.date)))
    pnl = pnl.reindex(idx).fillna(0.0)
    equity = ACCOUNT_BASE + pnl.cumsum()
    held = pd.Series(np.where(pnl != 0, 1, 0), index=idx)
    return {"pnl": pnl, "equity": equity, "held": held, "trades": trades}
