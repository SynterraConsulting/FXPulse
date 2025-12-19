from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Optional, Tuple

import requests


COUNTRY_TO_CCY: dict[str, str] = {
    "US": "USD",
    "United States": "USD",
    "UK": "GBP",
    "United Kingdom": "GBP",
    "Japan": "JPY",
    "Switzerland": "CHF",
    "Canada": "CAD",
    "Australia": "AUD",
    "New Zealand": "NZD",
    "Eurozone": "EUR",
    "EU": "EUR",
    "Germany": "EUR",
    "France": "EUR",
    "Italy": "EUR",
    "Spain": "EUR",
    "Netherlands": "EUR",
}

_STRIP_TOKENS = {
    "prelim",
    "preliminary",
    "final",
    "revised",
    "revision",
    "rev",
    "flash",
    "advance",
    "mom",
    "yoy",
    "qoq",
    "sa",
    "nsa",
}

_SYNONYMS = {
    "non farm payrolls": "nonfarm payrolls",
    "nfp": "nonfarm payrolls",
    "cpi": "consumer price index",
    "ppi": "producer price index",
    "gdp": "gross domestic product",
    "fomc": "federal open market committee",
}

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^a-z0-9\s]")


@dataclass(frozen=True)
class UnifiedEvent:
    event_name: str
    country: Optional[str]
    currency: Optional[str]
    scheduled_time_utc: datetime
    impact: Optional[str]
    actual: Optional[str]
    forecast: Optional[str]
    previous: Optional[str]
    unit: Optional[str]
    updated_utc: Optional[datetime]
    confidence: float
    raw: dict[str, Any]


def parse_dt_any_to_utc(x: Any) -> Optional[datetime]:
    if x is None:
        return None
    if isinstance(x, datetime):
        return x.astimezone(timezone.utc) if x.tzinfo else x.replace(tzinfo=timezone.utc)
    if isinstance(x, (int, float)):
        try:
            return datetime.fromtimestamp(float(x), tz=timezone.utc)
        except Exception:
            return None
    if isinstance(x, str):
        s = x.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M%z", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(s, fmt)
                return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
    return None


def normalize_event_name(event_name: str) -> str:
    if not event_name or not isinstance(event_name, str):
        return ""

    s = event_name.lower().strip()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = _PUNCT_RE.sub(" ", s)

    s = _WHITESPACE_RE.sub(" ", s).strip()
    if s in _SYNONYMS:
        s = _SYNONYMS[s]
    else:
        tokens = s.split()
        tokens = [_SYNONYMS.get(t, t) for t in tokens]
        s = " ".join(tokens)

    tokens = [t for t in s.split() if t not in _STRIP_TOKENS]
    s = " ".join(tokens)
    return _WHITESPACE_RE.sub(" ", s).strip()


def normalize_impact(impact: Any) -> Optional[str]:
    if impact is None or impact == "":
        return None
    s = str(impact).strip().lower()
    if s in {"high", "h", "3"}:
        return "HIGH"
    if s in {"medium", "med", "m", "2"}:
        return "MED"
    if s in {"low", "l", "1"}:
        return "LOW"
    return str(impact).strip()


def tolerance_minutes_for_event(event_name: str) -> int:
    n = normalize_event_name(event_name)
    if any(k in n for k in ("press conference", "press conf", "q&a")):
        return 15
    if any(k in n for k in ("testimony", "hearing", "parliament", "congress")):
        return 30
    if any(k in n for k in ("speech", "remarks", "panel", "fireside", "keynote", "address")):
        return 60
    if any(k in n for k in ("rate decision", "interest rate decision", "policy decision", "statement")):
        return 15
    return 5


def extract_institution_or_speaker(event_name: str) -> set[str]:
    n = normalize_event_name(event_name)
    tokens = set(n.split())
    whitelist = {
        "powell",
        "lagarde",
        "bailey",
        "ueda",
        "fed",
        "fomc",
        "ecb",
        "boe",
        "boj",
        "snb",
        "rba",
        "rbnz",
        "treasury",
        "parliament",
        "congress",
    }
    return {t for t in tokens if t in whitelist}


def match_events(a: UnifiedEvent, b: UnifiedEvent, *, name_similarity_threshold: float = 0.90) -> Tuple[bool, dict[str, Any]]:
    debug: dict[str, Any] = {"reasons": []}
    if a.currency and b.currency and a.currency.upper() != b.currency.upper():
        debug["reasons"].append(f"currency_mismatch:{a.currency}!={b.currency}")
        return False, debug

    tol = max(tolerance_minutes_for_event(a.event_name), tolerance_minutes_for_event(b.event_name))
    diff = abs((a.scheduled_time_utc - b.scheduled_time_utc).total_seconds())
    debug["time_diff_seconds"] = diff
    if diff > tol * 60:
        debug["reasons"].append(f"time_out_of_tolerance:{diff:.0f}s>{tol*60}s")
        return False, debug

    name_a = normalize_event_name(a.event_name)
    name_b = normalize_event_name(b.event_name)
    sim = SequenceMatcher(a=name_a, b=name_b).ratio()
    debug["name_similarity"] = sim
    if sim < name_similarity_threshold:
        debug["reasons"].append(f"name_similarity_low:{sim:.3f}<{name_similarity_threshold}")
        return False, debug

    if tol >= 60:
        guard_a = extract_institution_or_speaker(a.event_name)
        guard_b = extract_institution_or_speaker(b.event_name)
        debug["speech_guard_a"] = sorted(guard_a)
        debug["speech_guard_b"] = sorted(guard_b)
        if guard_a and guard_b and guard_a.isdisjoint(guard_b):
            debug["reasons"].append("speech_guard_mismatch")
            return False, debug

    debug["reasons"].append("match")
    return True, debug


class FmpCalendarClient:
    def __init__(self, api_key: str, *, base_url: str = "https://financialmodelingprep.com") -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def fetch(self, *, start: date, end: date) -> list[UnifiedEvent]:
        url = f"{self._base_url}/stable/economic-calendar"
        resp = requests.get(
            url,
            params={"from": start.isoformat(), "to": end.isoformat(), "apikey": self._api_key},
            timeout=30,
        )
        resp.raise_for_status()
        payload: list[dict[str, Any]] = resp.json()

        out: list[UnifiedEvent] = []
        for row in payload:
            event_raw = str(row.get("event") or row.get("eventName") or "").strip()
            scheduled = parse_dt_any_to_utc(row.get("date") or row.get("datetime") or row.get("time"))
            if not event_raw or not scheduled:
                continue
            country = row.get("country") or row.get("countryName")
            currency = row.get("currency") or (COUNTRY_TO_CCY.get(str(country).strip()) if country else None)
            out.append(
                UnifiedEvent(
                    event_name=normalize_event_name(event_raw),
                    country=country,
                    currency=currency,
                    scheduled_time_utc=scheduled,
                    impact=normalize_impact(row.get("impact") or row.get("importance")),
                    actual=_to_str(row.get("actual")),
                    forecast=_to_str(row.get("forecast") or row.get("estimate") or row.get("consensus")),
                    previous=_to_str(row.get("previous") or row.get("prev")),
                    unit=_to_str(row.get("unit")),
                    updated_utc=_best_updated_ts(row),
                    confidence=0.7,
                    raw={"source": "FMP", "payload": row},
                )
            )
        return out


class FinnhubCalendarClient:
    def __init__(self, api_key: str, *, base_url: str = "https://finnhub.io") -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def fetch(self, *, start: date, end: date) -> list[UnifiedEvent]:
        url = f"{self._base_url}/api/v1/calendar/economic"
        resp = requests.get(
            url,
            params={"from": start.isoformat(), "to": end.isoformat(), "token": self._api_key},
            timeout=30,
        )
        resp.raise_for_status()
        payload: dict[str, Any] = resp.json()

        events = payload.get("economicCalendar") or []
        out: list[UnifiedEvent] = []
        for row in events:
            event_raw = str(row.get("event") or "").strip()
            scheduled = parse_dt_any_to_utc(row.get("time"))
            if not event_raw or not scheduled:
                continue
            country = row.get("country")
            currency = row.get("currency") or (COUNTRY_TO_CCY.get(str(country).strip()) if country else None)
            out.append(
                UnifiedEvent(
                    event_name=normalize_event_name(event_raw),
                    country=country,
                    currency=currency,
                    scheduled_time_utc=scheduled,
                    impact=normalize_impact(row.get("impact")),
                    actual=_to_str(row.get("actual")),
                    forecast=_to_str(row.get("estimate")),
                    previous=_to_str(row.get("prev")),
                    unit=_to_str(row.get("unit")),
                    updated_utc=_best_updated_ts(row),
                    confidence=0.5,
                    raw={"source": "FINNHUB", "payload": row},
                )
            )
        return out


def merge_fmp_base_with_finnhub_patch(*, fmp_events: list[UnifiedEvent], finnhub_events: list[UnifiedEvent]) -> list[UnifiedEvent]:
    out: list[UnifiedEvent] = []
    used_patch: set[int] = set()

    for base in fmp_events:
        merged = base
        for i, patch in enumerate(finnhub_events):
            if i in used_patch:
                continue
            is_match, _debug = match_events(base, patch)
            if not is_match:
                continue

            used_patch.add(i)
            merged = UnifiedEvent(
                event_name=base.event_name or patch.event_name,
                country=base.country or patch.country,
                currency=base.currency or patch.currency,
                scheduled_time_utc=base.scheduled_time_utc,
                impact=base.impact or patch.impact,
                actual=base.actual or patch.actual,
                forecast=base.forecast or patch.forecast,
                previous=base.previous or patch.previous,
                unit=base.unit or patch.unit,
                updated_utc=base.updated_utc or patch.updated_utc,
                confidence=1.0,
                raw={
                    "base_source": "FMP",
                    "patch_source": "FINNHUB",
                    "base": base.raw,
                    "patch": patch.raw,
                },
            )
            break
        out.append(merged)

    for i, patch in enumerate(finnhub_events):
        if i in used_patch:
            continue
        out.append(
            UnifiedEvent(
                event_name=patch.event_name,
                country=patch.country,
                currency=patch.currency,
                scheduled_time_utc=patch.scheduled_time_utc,
                impact=patch.impact,
                actual=patch.actual,
                forecast=patch.forecast,
                previous=patch.previous,
                unit=patch.unit,
                updated_utc=patch.updated_utc,
                confidence=0.5,
                raw={"base_source": None, "patch_source": "FINNHUB", "base": None, "patch": patch.raw},
            )
        )

    out.sort(key=lambda e: e.scheduled_time_utc)
    return out


def _to_str(x: Any) -> Optional[str]:
    if x is None or x == "":
        return None
    return str(x)


def _best_updated_ts(row: dict[str, Any]) -> Optional[datetime]:
    for k in ("updated", "updatedAt", "lastUpdate", "lastUpdated"):
        if k in row:
            return parse_dt_any_to_utc(row.get(k))
    return None

