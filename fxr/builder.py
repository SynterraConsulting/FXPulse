from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from fxr.econ import FinnhubCalendarClient, FmpCalendarClient, UnifiedEvent, merge_fmp_base_with_finnhub_patch
from fxr.fx import TwelveDataClient
from fxr.news import NewsItem, dedupe_news
from fxr.pairs import Pair
from fxr.report import PairReport, SourceItem
from fxr.tech import atr, key_levels_from_daily, rsi, sma


@dataclass(frozen=True)
class EvidenceItem:
    evidence_id: str
    timestamp_utc: datetime
    source: str
    title: str
    url: str
    excerpt: Optional[str] = None
    tier: str = "unknown"  # e.g. "news_tier1", "news_tier2", "calendar"
    score: float = 0.0


def build_session_inputs(
    *,
    pair: Pair,
    session: str,
    data_cutoff_utc: datetime,
    twelvedata: TwelveDataClient,
    fmp: FmpCalendarClient,
    finnhub: FinnhubCalendarClient,
    news_items: Optional[list[NewsItem]] = None,
) -> dict[str, Any]:
    candles_15m = twelvedata.time_series(symbol=pair.display, interval="15min", outputsize=500)
    candles_d1 = twelvedata.time_series(symbol=pair.display, interval="1day", outputsize=120)
    candles_w1 = twelvedata.time_series(symbol=pair.display, interval="1week", outputsize=156)

    closes_d1 = [c.close for c in candles_d1]
    sma20 = sma(closes_d1, 20)
    sma50 = sma(closes_d1, 50)
    rsi14 = rsi(closes_d1, 14)
    atr14 = atr(candles_d1, 14)
    levels = key_levels_from_daily(candles_d1, candles_w1)

    latest_15m = candles_15m[-1] if candles_15m else None

    start = data_cutoff_utc.date() - timedelta(days=1)
    end = data_cutoff_utc.date() + timedelta(days=7)
    merged_events = merge_fmp_base_with_finnhub_patch(
        fmp_events=fmp.fetch(start=start, end=end),
        finnhub_events=finnhub.fetch(start=start, end=end),
    )

    evidence: list[EvidenceItem] = _events_to_evidence(pair=pair, events=merged_events, limit=60)
    if news_items:
        evidence.extend(_news_to_evidence(pair=pair, items=dedupe_news(news_items), limit=60))
    evidence.sort(key=lambda e: (e.score, e.timestamp_utc), reverse=True)

    facts = {
        "pair": pair.display,
        "session": session,
        "data_cutoff_utc": data_cutoff_utc.isoformat(timespec="seconds"),
        "latest_15m": {
            "time_utc": latest_15m.time_utc.isoformat(timespec="seconds") if latest_15m else None,
            "close": latest_15m.close if latest_15m else None,
        },
        "daily": {
            "last_close": closes_d1[-1] if closes_d1 else None,
            "sma20": sma20[-1],
            "sma50": sma50[-1],
            "rsi14": rsi14[-1],
            "atr14": atr14,
        },
        "key_levels": {
            "prior_day_high": levels.prior_day_high,
            "prior_day_low": levels.prior_day_low,
            "prior_week_high": levels.prior_week_high,
            "prior_week_low": levels.prior_week_low,
        },
        "data_sources": {"prices": "Twelve Data", "calendar_base": "FMP", "calendar_patch": "Finnhub"},
    }

    return {"facts": facts, "evidence": [e.__dict__ for e in evidence]}


def build_pair_report(
    *,
    pair: Pair,
    session: str,
    data_cutoff_utc: datetime,
    generated_utc: datetime,
    customer_id: str,
    writer_json: dict[str, Any],
    evidence: list[dict[str, Any]],
    debug: Optional[dict[str, Any]] = None,
) -> PairReport:
    evidence_by_id = {e["evidence_id"]: e for e in evidence}
    sources: list[SourceItem] = []
    for eid in writer_json.get("selected_evidence_ids", [])[:12]:
        e = evidence_by_id.get(eid)
        if not e:
            continue
        sources.append(
            SourceItem(
                timestamp_utc=datetime.fromisoformat(e["timestamp_utc"]),
                source=str(e["source"]),
                title=str(e["title"]),
                url=str(e["url"]),
            )
        )

    return PairReport(
        pair_display=pair.display,
        session_name=session,
        data_cutoff_utc=data_cutoff_utc,
        generated_utc=generated_utc,
        handover_bullets=list(writer_json.get("handover_bullets") or []),
        deep_dive_paragraphs=list(writer_json.get("deep_dive_paragraphs") or []),
        sources_selected=sources,
        customer_id=customer_id,
        debug=debug,
    )


def _events_to_evidence(*, pair: Pair, events: list[UnifiedEvent], limit: int) -> list[EvidenceItem]:
    evidence: list[EvidenceItem] = []
    pair_ccy = {pair.base.upper(), pair.quote.upper()}
    filtered = [e for e in events if (e.currency or "").upper() in pair_ccy]
    for i, e in enumerate(filtered[:limit]):
        title = f"{e.currency or ''} {e.event_name}".strip()
        score = 0.6
        if e.impact == "HIGH":
            score = 0.9
        elif e.impact == "MED":
            score = 0.75
        elif e.impact == "LOW":
            score = 0.6
        evidence.append(
            EvidenceItem(
                evidence_id=f"ECON-{i+1:03d}",
                timestamp_utc=e.scheduled_time_utc,
                source="Economic calendar (FMP/Finnhub)",
                title=title,
                url="(calendar)",
                excerpt=_econ_excerpt(e),
                tier="calendar",
                score=score,
            )
        )
    return evidence


def _econ_excerpt(e: UnifiedEvent) -> str:
    bits: list[str] = []
    if e.impact:
        bits.append(f"Impact: {e.impact}")
    if e.forecast:
        bits.append(f"Forecast: {e.forecast}")
    if e.previous:
        bits.append(f"Prev: {e.previous}")
    if e.actual:
        bits.append(f"Actual: {e.actual}")
    return " | ".join(bits)


def _news_to_evidence(*, pair: Pair, items: list[NewsItem], limit: int) -> list[EvidenceItem]:
    relevant = _filter_news_for_pair(pair=pair, items=items)
    evidence: list[EvidenceItem] = []
    for i, it in enumerate(relevant[:limit]):
        score, tier = _news_score_and_tier(pair=pair, item=it)
        evidence.append(
            EvidenceItem(
                evidence_id=f"NEWS-{i+1:03d}",
                timestamp_utc=it.published_utc,
                source=it.source,
                title=it.title,
                url=it.url,
                excerpt=it.excerpt,
                tier=tier,
                score=score,
            )
        )
    return evidence


def _filter_news_for_pair(*, pair: Pair, items: list[NewsItem]) -> list[NewsItem]:
    """
    POC relevance:
    - If an item has a pair_tag matching this pair, include it.
    - Else include if the title mentions either currency code (EUR, USD, GBP, JPY).
    This intentionally favors recall over precision for POC; we will tighten later.
    """
    want_pair = pair.display.upper().replace(" ", "")
    want_ccy = {pair.base.upper(), pair.quote.upper()}

    def normalize_pair_tag(x: Optional[str]) -> str:
        if not x:
            return ""
        return str(x).upper().replace(" ", "")

    out: list[NewsItem] = []
    for it in items:
        if normalize_pair_tag(it.pair_tag) == want_pair:
            out.append(it)
            continue
        t = it.title.upper()
        if any(ccy in t for ccy in want_ccy):
            out.append(it)
            continue
    # Sort by impact preference then recency.
    out.sort(key=lambda x: (_news_score_and_tier(pair=pair, item=x)[0], x.published_utc), reverse=True)
    return out


def _news_score_and_tier(*, pair: Pair, item: NewsItem) -> tuple[float, str]:
    """
    POC scoring preference:
    - Tier-1 official RSS (Fed/ECB): high impact
    - FXStreet: high relevance, generally solid
    - Aggregators (FMP/Finnhub): useful, but treated as tier-2
    """
    src = (item.source or "").strip()
    src_u = src.upper()

    base = 0.6
    tier = "news_tier2"
    if src_u in {"FED", "ECB"}:
        base = 1.2
        tier = "news_tier1"
    elif src_u.startswith("FXSTREET"):
        base = 0.9
        tier = "news_tier1"
    elif src_u.endswith("(FMP)".upper()) or src_u.endswith("(FINNHUB)".upper()):
        base = 0.7
        tier = "news_tier2"

    title = (item.title or "").lower()
    boost = 0.0

    # Central bank communication keywords
    if any(k in title for k in ("rate", "interest", "policy", "statement", "minutes", "press conference")):
        boost += 0.25
    if any(k in title for k in ("speech", "remarks", "testimony", "hearing", "chair", "governor")):
        boost += 0.15
    if any(k in title for k in ("fomc", "ecb", "boe", "boj", "snb", "rba", "rbnz")):
        boost += 0.1

    # Pair-tag exact match is a strong relevance signal.
    want_pair = pair.display.upper().replace(" ", "")
    if (item.pair_tag or "").upper().replace(" ", "") == want_pair:
        boost += 0.5

    return base + boost, tier
