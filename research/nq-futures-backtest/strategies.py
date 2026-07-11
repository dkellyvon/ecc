#!/usr/bin/env python3
"""Signal generators. Each returns a target-position Series (-1/0/+1)
aligned to the daily bars: the value at date t is the position desired on
the close of t (filled next open by the engine)."""
import numpy as np
import pandas as pd


def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def _rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def buy_hold(d: pd.DataFrame) -> pd.Series:
    return pd.Series(1, index=d.index)


def sma_cross(d: pd.DataFrame, fast: int = 50, slow: int = 200,
              short: bool = False) -> pd.Series:
    f, s = d.close.rolling(fast).mean(), d.close.rolling(slow).mean()
    pos = pd.Series(0, index=d.index)
    pos[f > s] = 1
    pos[f < s] = -1 if short else 0
    return pos


def ema_cross(d: pd.DataFrame, fast: int = 20, slow: int = 50,
              short: bool = False) -> pd.Series:
    f, s = _ema(d.close, fast), _ema(d.close, slow)
    pos = pd.Series(0, index=d.index)
    pos[f > s] = 1
    pos[f < s] = -1 if short else 0
    return pos


def donchian(d: pd.DataFrame, entry: int = 20, exit_: int = 10,
             ma_filter: int = 0) -> pd.Series:
    hh = d.high.rolling(entry).max().shift(1)
    ll = d.low.rolling(exit_).min().shift(1)
    ok = (d.close > d.close.rolling(ma_filter).mean()) if ma_filter else True
    pos = np.zeros(len(d), dtype=int)
    holding = 0
    for i in range(len(d)):
        if holding == 0:
            if d.close.iloc[i] > (hh.iloc[i] or np.inf) and \
               (ok is True or bool(ok.iloc[i])):
                holding = 1
        else:
            if d.close.iloc[i] < (ll.iloc[i] or -np.inf):
                holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def tsmom(d: pd.DataFrame, lookback: int = 90, short: bool = False) -> pd.Series:
    mom = d.close - d.close.shift(lookback)
    pos = pd.Series(0, index=d.index)
    pos[mom > 0] = 1
    pos[mom < 0] = -1 if short else 0
    return pos


def macd_trend(d: pd.DataFrame, fast: int = 12, slow: int = 26,
               sig: int = 9) -> pd.Series:
    macd = _ema(d.close, fast) - _ema(d.close, slow)
    signal = _ema(macd, sig)
    return (macd > signal).astype(int)


def rsi2_reversion(d: pd.DataFrame, buy_below: float = 10.0,
                   exit_ma: int = 5, trend_ma: int = 200) -> pd.Series:
    """Connors RSI-2: buy weakness in an uptrend, exit on strength."""
    rsi = _rsi(d.close, 2)
    trend = d.close > d.close.rolling(trend_ma).mean()
    exit_sig = d.close > d.close.rolling(exit_ma).mean()
    pos = np.zeros(len(d), dtype=int)
    holding = 0
    for i in range(len(d)):
        if holding == 0:
            if trend.iloc[i] and rsi.iloc[i] < buy_below:
                holding = 1
        else:
            if exit_sig.iloc[i] or not trend.iloc[i]:
                holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)


def bollinger_reversion(d: pd.DataFrame, n: int = 20, k: float = 2.0,
                        trend_ma: int = 200) -> pd.Series:
    mid = d.close.rolling(n).mean()
    sd = d.close.rolling(n).std()
    lower = mid - k * sd
    trend = d.close > d.close.rolling(trend_ma).mean()
    pos = np.zeros(len(d), dtype=int)
    holding = 0
    for i in range(len(d)):
        if holding == 0:
            if trend.iloc[i] and d.close.iloc[i] < lower.iloc[i]:
                holding = 1
        else:
            if d.close.iloc[i] > mid.iloc[i] or not trend.iloc[i]:
                holding = 0
        pos[i] = holding
    return pd.Series(pos, index=d.index)
