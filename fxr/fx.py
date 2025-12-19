from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import requests


@dataclass(frozen=True)
class Candle:
    time_utc: datetime
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None


class TwelveDataClient:
    def __init__(self, api_key: str, *, base_url: str = "https://api.twelvedata.com") -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    @staticmethod
    def _parse_ts(ts: str) -> datetime:
        # Typical: "YYYY-MM-DD HH:MM:SS"
        dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
        return dt.replace(tzinfo=timezone.utc)

    def time_series(self, *, symbol: str, interval: str, outputsize: int) -> list[Candle]:
        url = f"{self._base_url}/time_series"
        resp = requests.get(
            url,
            params={
                "symbol": symbol,
                "interval": interval,
                "outputsize": outputsize,
                "format": "JSON",
                "timezone": "UTC",
                "apikey": self._api_key,
            },
            timeout=30,
        )
        resp.raise_for_status()
        payload: dict[str, Any] = resp.json()

        if payload.get("status") == "error":
            raise RuntimeError(f"Twelve Data error: {payload.get('message')}")

        values = payload.get("values") or []
        candles: list[Candle] = []
        for v in values:
            candles.append(
                Candle(
                    time_utc=self._parse_ts(v["datetime"]),
                    open=float(v["open"]),
                    high=float(v["high"]),
                    low=float(v["low"]),
                    close=float(v["close"]),
                    volume=float(v["volume"]) if v.get("volume") not in (None, "") else None,
                )
            )

        candles.sort(key=lambda c: c.time_utc)
        return candles

