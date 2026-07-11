#!/usr/bin/env python3
"""Prepare NQ/NAS100 minute data for backtesting.

Source: FutureSharks/financial-data (Oanda NAS100_USD CFD, 1-minute bars,
2005-2020, UTC timestamps). The CFD tracks the Nasdaq-100 index, which is
what NQ futures price off; point moves are near-identical to NQ for
strategy-comparison purposes.

Outputs (to --out dir):
  minute.pkl  - cleaned tz-aware minute bars (America/New_York)
  daily.csv   - session daily bars, Globex trade date (17:00 ET cut)
  rth.pkl     - regular-trading-hours minute bars only (09:30-16:00 ET)
"""
import argparse
import glob
import os

import pandas as pd


def load_minute(raw_dir: str) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(raw_dir, "*", "*.csv")))
    if not files:
        raise SystemExit(f"no csv files under {raw_dir}")
    frames = [pd.read_csv(f) for f in files]
    df = pd.concat(frames, ignore_index=True)
    df["time"] = pd.to_datetime(df["time"])
    df = df.drop_duplicates(subset="time").sort_values("time").set_index("time")
    df.index = df.index.tz_localize("UTC").tz_convert("America/New_York")
    df = df[["open", "high", "low", "close", "volume"]]
    # sanity: drop obviously bad rows
    df = df[(df[["open", "high", "low", "close"]] > 100).all(axis=1)]
    bad = (df.high < df.low) | (df.high < df.open) | (df.high < df.close) | (
        df.low > df.open) | (df.low > df.close)
    df = df[~bad]
    return df


def to_daily(minute: pd.DataFrame) -> pd.DataFrame:
    """Session daily bars using the Globex trade date: a session runs from
    18:00 ET the prior day to 17:00 ET, and is stamped with the calendar
    date of its close (this matches how NQ daily bars appear on charts)."""
    ts = minute.index
    # shift forward 6h so a 18:00 open lands on the next calendar date
    trade_date = (ts + pd.Timedelta(hours=6)).date
    g = minute.groupby(trade_date)
    daily = pd.DataFrame({
        "open": g["open"].first(),
        "high": g["high"].max(),
        "low": g["low"].min(),
        "close": g["close"].last(),
        "volume": g["volume"].sum(),
        "bars": g["close"].size(),
    })
    daily.index = pd.to_datetime(daily.index)
    daily.index.name = "date"
    # drop weekend stub sessions and thin holiday sessions
    daily = daily[daily.index.dayofweek < 5]
    daily = daily[daily["bars"] > 100]
    return daily


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, help="dir with <year>/<month>.csv files")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    minute = load_minute(args.raw)
    print(f"minute bars: {len(minute):,}  {minute.index[0]} .. {minute.index[-1]}")
    minute.to_pickle(os.path.join(args.out, "minute.pkl"))

    daily = to_daily(minute)
    print(f"daily bars:  {len(daily):,}")
    daily.to_csv(os.path.join(args.out, "daily.csv"))

    t = minute.index.time
    import datetime as dt
    rth = minute[(t >= dt.time(9, 30)) & (t < dt.time(16, 0))]
    rth.to_pickle(os.path.join(args.out, "rth.pkl"))
    print(f"rth bars:    {len(rth):,}")


if __name__ == "__main__":
    main()
