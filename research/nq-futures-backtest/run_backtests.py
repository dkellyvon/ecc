#!/usr/bin/env python3
"""Run all candidate NQ strategies and write results tables + charts.

Usage: python3 run_backtests.py --data <prep_data output dir> --out results
"""
import argparse
import os

import pandas as pd

import backtest as bt
import strategies as st

IS_END = "2014-12-31"      # in-sample:  2005-2014
OOS_START = "2015-01-01"   # out-of-sample: 2015-2020 (chop, 2018 Q4, covid)

DAILY_STRATS = {
    "buy_hold": lambda d: st.buy_hold(d),
    "sma_cross_50_200": lambda d: st.sma_cross(d, 50, 200),
    "sma_cross_50_200_ls": lambda d: st.sma_cross(d, 50, 200, short=True),
    "ema_cross_20_50": lambda d: st.ema_cross(d, 20, 50),
    "donchian_20_10": lambda d: st.donchian(d, 20, 10),
    "donchian_55_20_ma200": lambda d: st.donchian(d, 55, 20, ma_filter=200),
    "tsmom_90": lambda d: st.tsmom(d, 90),
    "tsmom_126": lambda d: st.tsmom(d, 126),
    "macd_12_26_9": lambda d: st.macd_trend(d),
    "rsi2_connors": lambda d: st.rsi2_reversion(d),
    "bollinger_rev_20_2": lambda d: st.bollinger_reversion(d),
}


def slice_result(res: dict, start=None, end=None) -> dict:
    out = {}
    for k in ("pnl", "equity", "held"):
        s = res[k]
        out[k] = s.loc[start:end]
    tr = res["trades"]
    if len(tr):
        m = pd.Series(True, index=tr.index)
        if start:
            m &= tr.exit_date >= pd.Timestamp(start)
        if end:
            m &= tr.exit_date <= pd.Timestamp(end)
        tr = tr[m]
    out["trades"] = tr
    # rebase equity so drawdown math is on the window
    out["equity"] = bt.ACCOUNT_BASE + out["pnl"].cumsum()
    return out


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
    rth = pd.read_pickle(os.path.join(args.data, "rth.pkl"))

    results, rows = {}, []
    for name, fn in DAILY_STRATS.items():
        res = bt.run_daily(daily, fn(daily))
        results[name] = res
        for label, (a, b) in {"full": (None, None),
                              "IS": (None, IS_END),
                              "OOS": (OOS_START, None)}.items():
            m = bt.metrics(slice_result(res, a, b), name)
            m["window"] = label
            rows.append(m)

    # --- intraday ORB variants -------------------------------------------
    sma50 = daily.close.rolling(50).mean()
    trend = pd.Series(0, index=daily.index)
    trend[daily.close > sma50] = 1
    trend[daily.close < sma50] = -1

    orb_variants = {
        "orb_15m_moc": dict(or_minutes=15),
        "orb_30m_moc": dict(or_minutes=30),
        "orb_30m_t2r": dict(or_minutes=30, target_r=2.0),
        "orb_30m_moc_trend": dict(or_minutes=30, trend_filter=trend),
    }
    for name, kw in orb_variants.items():
        res = bt.run_orb(rth, **kw)
        results[name] = res
        for label, (a, b) in {"full": (None, None),
                              "IS": (None, IS_END),
                              "OOS": (OOS_START, None)}.items():
            m = bt.metrics(slice_result(res, a, b), name)
            m["window"] = label
            rows.append(m)

    table = pd.DataFrame(rows)
    cols = ["strategy", "window", "net_profit", "ann_return_pct", "sharpe",
            "max_dd", "ret_over_dd", "profit_factor", "win_rate_pct",
            "trades", "avg_trade", "exposure_pct"]
    table = table[cols]
    table.to_csv(os.path.join(args.out, "summary.csv"), index=False)
    full = table[table.window == "full"].sort_values("sharpe", ascending=False)
    oos = table[table.window == "OOS"].sort_values("sharpe", ascending=False)
    print("=== FULL PERIOD (2005-2020) ===")
    print(full.to_string(index=False))
    print("\n=== OUT-OF-SAMPLE (2015-2020) ===")
    print(oos.to_string(index=False))

    # --- charts ----------------------------------------------------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(12, 6.75))
        for name, res in results.items():
            ax.plot(res["equity"].index, res["equity"].values, label=name,
                    linewidth=1.1)
        ax.axvline(pd.Timestamp(OOS_START), color="#999", ls="--", lw=1)
        ax.set_title("NQ strategies — equity, 1 contract, $25k base, costs incl.")
        ax.set_ylabel("Equity ($)")
        ax.legend(fontsize=7, ncol=2)
        ax.grid(alpha=0.25)
        fig.tight_layout()
        fig.savefig(os.path.join(args.charts, "equity_all.png"), dpi=110)
    except ImportError:
        print("matplotlib missing - charts skipped")


if __name__ == "__main__":
    main()
