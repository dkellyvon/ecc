#!/usr/bin/env python3
"""Re-run the winning strategy under cash-CFD economics (US Tech 100 /
NAS100 cash) instead of futures economics.

Cash CFD differences vs NQ futures:
  * cost per trade = spread (no commission, no exchange fees)
  * overnight financing (swap) charged on notional every night a long is
    held: roughly benchmark short rate + broker markup (~2.5%)
Sizing is normalized to $20/point (1 NQ-equivalent) so results compare
directly with the futures tables; scale linearly for your $/pt lot size.
"""
import argparse
import os

import pandas as pd

import backtest as bt
import strategies as st

# average effective Fed Funds rate by year (approx, %)
FED_FUNDS = {
    2005: 3.2, 2006: 5.0, 2007: 5.0, 2008: 1.9, 2009: 0.16, 2010: 0.18,
    2011: 0.10, 2012: 0.14, 2013: 0.11, 2014: 0.09, 2015: 0.13, 2016: 0.40,
    2017: 1.00, 2018: 1.83, 2019: 2.16, 2020: 0.36,
}
BROKER_MARKUP = 2.5  # % added by CFD brokers on long financing


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--spread", type=float, default=1.0,
                    help="round-trip spread in index points")
    args = ap.parse_args()
    daily = pd.read_csv(os.path.join(args.data, "daily.csv"),
                        index_col=0, parse_dates=True)

    target = st.macd_trend(daily, 12, 26, 6)
    spread_side = args.spread / 2 * bt.POINT_VALUE
    fin = pd.Series({y: (r + BROKER_MARKUP) / 100
                     for y, r in FED_FUNDS.items()})

    scenarios = {
        "futures_nq":  dict(cost_side=bt.COST_SIDE, financing=None),
        "cfd_no_swap": dict(cost_side=spread_side, financing=None),
        "cfd_swap":    dict(cost_side=spread_side, financing=fin),
        "cfd_swap_wide_3pt": dict(cost_side=3.0 / 2 * bt.POINT_VALUE,
                                  financing=fin),
    }
    rows = []
    for name, kw in scenarios.items():
        res = bt.run_daily(daily, target, **kw)
        m = bt.metrics(res, name)
        rows.append(m)
        # rough total financing paid
        if kw["financing"] is not None:
            base = bt.run_daily(daily, target, cost_side=kw["cost_side"],
                                financing=None)
            m["financing_paid"] = round(
                base["pnl"].sum() - res["pnl"].sum())
    t = pd.DataFrame(rows)
    print(t.to_string(index=False))
    t.to_csv(os.path.join(args.out, "cfd_scenarios.csv"), index=False)


if __name__ == "__main__":
    main()
