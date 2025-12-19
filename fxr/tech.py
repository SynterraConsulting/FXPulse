from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from fxr.fx import Candle


def sma(values: list[float], period: int) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("period must be > 0")
    out: list[Optional[float]] = [None] * len(values)
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= period:
            running -= values[i - period]
        if i >= period - 1:
            out[i] = running / period
    return out


def rsi(values: list[float], period: int = 14) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("period must be > 0")
    out: list[Optional[float]] = [None] * len(values)
    if len(values) < period + 1:
        return out

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def rs_to_rsi(rs: float) -> float:
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = 100.0 if avg_loss == 0 else rs_to_rsi(avg_gain / avg_loss)

    for i in range(period + 1, len(values)):
        delta = values[i] - values[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0 else rs_to_rsi(avg_gain / avg_loss)

    return out


def true_range(prev_close: float, high: float, low: float) -> float:
    return max(high - low, abs(high - prev_close), abs(low - prev_close))


def atr(candles: Iterable[Candle], period: int = 14) -> Optional[float]:
    cs = list(candles)
    if len(cs) < period + 1:
        return None
    trs: list[float] = []
    for i in range(1, len(cs)):
        trs.append(true_range(cs[i - 1].close, cs[i].high, cs[i].low))
    if len(trs) < period:
        return None
    return sum(trs[-period:]) / period


@dataclass(frozen=True)
class KeyLevels:
    prior_day_high: Optional[float]
    prior_day_low: Optional[float]
    prior_week_high: Optional[float]
    prior_week_low: Optional[float]


def key_levels_from_daily(daily: list[Candle], weekly: list[Candle]) -> KeyLevels:
    prior_day_high = daily[-2].high if len(daily) >= 2 else None
    prior_day_low = daily[-2].low if len(daily) >= 2 else None
    prior_week_high = weekly[-2].high if len(weekly) >= 2 else None
    prior_week_low = weekly[-2].low if len(weekly) >= 2 else None
    return KeyLevels(
        prior_day_high=prior_day_high,
        prior_day_low=prior_day_low,
        prior_week_high=prior_week_high,
        prior_week_low=prior_week_low,
    )

