#!/usr/bin/env python3
"""Mechanical backtest of the ICC method (Indication -> Correction ->
Continuation, the smart-money-concepts template popular for NAS100).

Codified rules (the standard template, made mechanical):

  INDICATION   on 1H bars: close breaks the last *confirmed* swing high
               (3-bar pivot, confirmed 3 bars later - no lookahead)
               => long bias. Break of swing low => short bias.
  CORRECTION   on 5m bars: after the indication, track the running
               extreme H; a correction is a retrace of >= 38.2% of the
               leg (origin = the broken structure's opposite swing).
               Bias is invalidated if price retraces past 100% of the
               leg or after `bias_ttl_hours`.
  CONTINUATION on 5m bars: while/after the correction zone is tagged,
               enter when a 5m close breaks the minor swing high formed
               during the correction (5-bar pivot). Stop = correction
               low. Target = `rr` * risk. Optional same-day 16:00 ET
               flat ("intraday" mode) and NY-killzone entry filter.

Costs: cash-CFD style, 1-pt round-trip spread at $20/pt, modeled as
0.5 pt worse fills on entry and stop exits (limit-target fills clean).
"""
import argparse
import os

import numpy as np
import pandas as pd

POINT_VALUE = 20.0
HALF_SPREAD = 0.5      # points, per side
PIVOT_1H = 3           # bars each side for HTF swing pivots
PIVOT_5M = 5           # bars each side for correction minor structure
RETRACE_MIN = 0.382    # correction must reach 38.2% of the leg


def resample(minute: pd.DataFrame, rule: str) -> pd.DataFrame:
    o = minute.resample(rule).agg({"open": "first", "high": "max",
                                   "low": "min", "close": "last"})
    return o.dropna()


def confirmed_pivots(h: np.ndarray, l: np.ndarray, k: int):
    """Yield (confirm_index, level, kind) for k-bar swing pivots."""
    out = []
    for i in range(k, len(h) - k):
        if h[i] == max(h[i - k:i + k + 1]) and \
           h[i] > max(np.delete(h[i - k:i + k + 1], k)):
            out.append((i + k, h[i], "H"))
        if l[i] == min(l[i - k:i + k + 1]) and \
           l[i] < min(np.delete(l[i - k:i + k + 1], k)):
            out.append((i + k, l[i], "L"))
    return sorted(out)


def indications(h1: pd.DataFrame):
    """1H structure-break events: (time, dir, origin_level)."""
    h, l, c = h1.high.values, h1.low.values, h1.close.values
    piv = confirmed_pivots(h, l, PIVOT_1H)
    events, pi = [], 0
    last_hi = last_lo = None
    for i in range(len(h1)):
        while pi < len(piv) and piv[pi][0] <= i:
            if piv[pi][2] == "H":
                last_hi = piv[pi][1]
            else:
                last_lo = piv[pi][1]
            pi += 1
        if i == 0:
            continue
        if last_hi is not None and last_lo is not None:
            if c[i] > last_hi and c[i - 1] <= last_hi:
                events.append((h1.index[i], 1, last_lo))
                last_hi = None      # consume the level
            elif c[i] < last_lo and c[i - 1] >= last_lo:
                events.append((h1.index[i], -1, last_hi))
                last_lo = None
    return events


def run_icc(minute: pd.DataFrame, rr: float = 2.0, intraday: bool = True,
            killzone: "tuple | None" = None, longs_only: bool = False,
            bias_ttl_hours: int = 48) -> pd.DataFrame:
    m5 = resample(minute, "5min")
    h1 = resample(minute, "1h")
    events = indications(h1)
    if longs_only:
        events = [e for e in events if e[1] == 1]

    t5 = m5.index
    o5, h5, l5, c5 = (m5[k].values for k in ("open", "high", "low", "close"))
    ev_i, n = 0, len(m5)
    trades = []

    bias = 0            # 0 none, +-1 armed
    origin = extreme = 0.0
    corr_low = np.inf   # correction extreme (low for longs)
    minor_hi = None     # minor structure to break for entry
    in_zone = False
    bias_start = None
    pos = 0
    entry = stop = target = 0.0
    entry_time = None

    def minor_pivot(i, direction):
        j = i - PIVOT_5M
        if j < PIVOT_5M:
            return None
        w = slice(j - PIVOT_5M, j + PIVOT_5M + 1)
        if direction == 1:
            if h5[j] == h5[w].max():
                return h5[j]
        else:
            if l5[j] == l5[w].min():
                return l5[j]
        return None

    for i in range(1, n):
        now = t5[i]
        # manage open position first
        if pos != 0:
            hit_stop = l5[i] <= stop if pos == 1 else h5[i] >= stop
            hit_tgt = h5[i] >= target if pos == 1 else l5[i] <= target
            exit_px = exit_kind = None
            if hit_stop:    # conservative: stop wins ties
                px = min(o5[i], stop) if pos == 1 else max(o5[i], stop)
                exit_px, exit_kind = px - pos * HALF_SPREAD, "stop"
            elif hit_tgt:
                exit_px, exit_kind = target, "target"
            elif intraday and (now.time() >= pd.Timestamp("15:55").time()
                               and now.time() <= pd.Timestamp("16:00").time()):
                exit_px, exit_kind = c5[i] - pos * HALF_SPREAD, "eod"
            elif (now - entry_time) > pd.Timedelta(hours=72):
                exit_px, exit_kind = c5[i] - pos * HALF_SPREAD, "timeout"
            if exit_px is not None:
                pts = pos * (exit_px - entry)
                trades.append({"entry_time": entry_time, "exit_time": now,
                               "side": pos, "points": pts,
                               "dollars": pts * POINT_VALUE,
                               "exit": exit_kind})
                pos = 0
            else:
                continue

        # pick up new indication events
        while ev_i < len(events) and events[ev_i][0] <= now:
            _, d, org = events[ev_i]
            bias, origin, bias_start = d, org, events[ev_i][0]
            extreme = c5[i]
            corr_low, minor_hi, in_zone = (np.inf if d == 1 else -np.inf,
                                           None, False)
            ev_i += 1

        if bias == 0:
            continue
        # bias expiry / invalidation
        if (now - bias_start) > pd.Timedelta(hours=bias_ttl_hours):
            bias = 0
            continue
        leg = extreme - origin if bias == 1 else origin - extreme
        if leg <= 0:
            bias = 0
            continue
        if bias == 1:
            extreme = max(extreme, h5[i])
            corr_low = min(corr_low, l5[i])
            retr = (extreme - c5[i]) / (extreme - origin)
            if c5[i] < origin:          # 100%+ retrace: structure failed
                bias = 0
                continue
            if retr >= RETRACE_MIN:
                in_zone = True
            if in_zone:
                p = minor_pivot(i, 1)
                if p is not None:
                    minor_hi = p
                if minor_hi is not None and c5[i] > minor_hi:
                    if killzone is None or \
                       killzone[0] <= now.time() <= killzone[1]:
                        pos, entry_time = 1, now
                        entry = c5[i] + HALF_SPREAD
                        stop = corr_low - HALF_SPREAD
                        risk = entry - stop
                        if risk <= 0 or risk > 0.02 * entry:
                            pos = 0     # degenerate/oversized risk
                        else:
                            target = entry + rr * risk
                            bias = 0
        else:
            extreme = min(extreme, l5[i])
            corr_low = max(corr_low, h5[i])
            retr = (c5[i] - extreme) / (origin - extreme)
            if c5[i] > origin:
                bias = 0
                continue
            if retr >= RETRACE_MIN:
                in_zone = True
            if in_zone:
                p = minor_pivot(i, -1)
                if p is not None:
                    minor_hi = p
                if minor_hi is not None and c5[i] < minor_hi:
                    if killzone is None or \
                       killzone[0] <= now.time() <= killzone[1]:
                        pos, entry_time = -1, now
                        entry = c5[i] - HALF_SPREAD
                        stop = corr_low + HALF_SPREAD
                        risk = stop - entry
                        if risk <= 0 or risk > 0.02 * entry:
                            pos = 0
                        else:
                            target = entry - rr * risk
                            bias = 0
    return pd.DataFrame(trades)


def stats(tr: pd.DataFrame, name: str) -> dict:
    if not len(tr):
        return {"variant": name, "trades": 0}
    w = tr[tr.dollars > 0].dollars
    l = tr[tr.dollars <= 0].dollars
    eq = tr.dollars.cumsum()
    return {
        "variant": name,
        "trades": len(tr),
        "win_rate_pct": round(100 * len(w) / len(tr), 1),
        "net_profit": round(tr.dollars.sum()),
        "profit_factor": round(w.sum() / -l.sum(), 2) if len(l) else np.inf,
        "avg_trade": round(tr.dollars.mean()),
        "max_dd": round((eq - eq.cummax()).min()),
        "stop_exits_pct": round(100 * (tr["exit"] == "stop").mean(), 1),
        "target_exits_pct": round(100 * (tr["exit"] == "target").mean(), 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    minute = pd.read_pickle(os.path.join(args.data, "minute.pkl"))

    import datetime as dt
    ny_kz = (dt.time(9, 30), dt.time(12, 0))
    variants = {
        "icc_2R_intraday": dict(rr=2.0, intraday=True),
        "icc_3R_intraday": dict(rr=3.0, intraday=True),
        "icc_2R_killzone": dict(rr=2.0, intraday=True, killzone=ny_kz),
        "icc_2R_swing72h": dict(rr=2.0, intraday=False),
        "icc_2R_longs_only": dict(rr=2.0, intraday=True, longs_only=True),
    }
    rows = []
    for name, kw in variants.items():
        tr = run_icc(minute, **kw)
        rows.append(stats(tr, name))
        print(rows[-1])
        tr.to_csv(os.path.join(args.out, f"{name}_trades.csv"), index=False)
    pd.DataFrame(rows).to_csv(os.path.join(args.out, "icc_results.csv"),
                              index=False)


if __name__ == "__main__":
    main()
