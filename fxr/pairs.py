from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Pair:
    code: str  # e.g. EURUSD
    display: str  # e.g. EUR/USD (vendor symbol)
    base: str
    quote: str


PAIRS = {
    "EURUSD": Pair(code="EURUSD", display="EUR/USD", base="EUR", quote="USD"),
    "GBPJPY": Pair(code="GBPJPY", display="GBP/JPY", base="GBP", quote="JPY"),
    "EURGBP": Pair(code="EURGBP", display="EUR/GBP", base="EUR", quote="GBP"),
}


def get_pair(pair_code: str) -> Pair:
    normalized = pair_code.upper().replace("/", "")
    if normalized not in PAIRS:
        raise ValueError(f"Unsupported pair for POC: {pair_code}")
    return PAIRS[normalized]

