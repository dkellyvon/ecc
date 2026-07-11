#!/usr/bin/env python3
"""Robustness checks for the MACD trend strategy: parameter sweep plus
long/short and regime-filter variants."""
import argparse
import os

import pandas as pd

import backtest as bt
import strategies as st


def macd_variant(d, fast, slow, sig, short=False, ma_filter=0):
    macd = st._ema(d.close, fast) - st._ema(d.close, slow)
    signal = st._ema(macd, sig)
    pos = pd.Series(0, index=d.index)
    pos[macd > signal] = 1
    if short:
        pos[macd < signal] = -1
    if ma_filter:
        ok = d.close > d.close.rolling(ma_filter).mean()
        pos[(pos == 1) & ~ok] = 0
    return pos


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    daily = pd.read_csv(os.path.join(args.data, "daily.csv"),
                        index_col=0, parse_dates=True)

    rows = []
    for fast in (8, 10, 12, 14, 16):
        for slow in (21, 26, 30, 35):
            if slow <= fast + 4:
                continue
            for sig in (6, 9, 12):
                res = bt.run_daily(daily, macd_variant(daily, fast, slow, sig))
                m = bt.metrics(res, f"macd_{fast}_{slow}_{sig}")
                oos = {k: v for k, v in bt.metrics(
                    {kk: (vv.loc["2015-01-01":] if kk != "trades" else
                          vv[vv.exit_date >= "2015-01-01"] if len(vv) else vv)
                     for kk, vv in res.items()}, "").items()}
                m["oos_sharpe"] = oos["sharpe"]
                m["fast"], m["slow"], m["sig"] = fast, slow, sig
                rows.append(m)
    t = pd.DataFrame(rows)
    t = t.sort_values("sharpe", ascending=False)
    cols = ["strategy", "net_profit", "sharpe", "oos_sharpe", "max_dd",
            "profit_factor", "win_rate_pct", "trades"]
    print(t[cols].to_string(index=False))
    print(f"\nsweep median sharpe: {t.sharpe.median():.2f}   "
          f"min: {t.sharpe.min():.2f}   profitable: "
          f"{(t.net_profit > 0).mean() * 100:.0f}% of {len(t)}")
    t.to_csv(os.path.join(args.out, "macd_sweep.csv"), index=False)

    print("\n=== variants (12,26,9) ===")
    for name, kw in {
        "macd_long_flat": {},
        "macd_long_short": dict(short=True),
        "macd_lf_ma200": dict(ma_filter=200),
    }.items():
        res = bt.run_daily(daily, macd_variant(daily, 12, 26, 9, **kw))
        print(bt.metrics(res, name))


if __name__ == "__main__":
    main()
