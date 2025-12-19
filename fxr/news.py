from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import requests


@dataclass(frozen=True)
class NewsItem:
    source: str
    published_utc: datetime
    title: str
    url: str
    excerpt: Optional[str]
    pair_tag: Optional[str] = None  # e.g. "EUR/USD"
    currencies: Optional[set[str]] = None  # e.g. {"EUR","USD"}
    raw: Optional[dict[str, Any]] = None


def fetch_rss(url: str, *, source: str, timeout_s: int = 20) -> list[NewsItem]:
    resp = requests.get(url, timeout=timeout_s, headers={"User-Agent": "fxr-poc/0.1"})
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    out: list[NewsItem] = []
    for entry in feed.entries:
        title = (entry.get("title") or "").strip()
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        published_utc = _entry_published_utc(entry)
        excerpt = _clean_excerpt(entry.get("summary") or entry.get("description"))
        pair_tag = _fxstreet_pair_tag(entry) if source.lower().startswith("fxstreet") else None

        out.append(
            NewsItem(
                source=source,
                published_utc=published_utc,
                title=title,
                url=normalize_url(link),
                excerpt=excerpt,
                pair_tag=pair_tag,
                currencies=None,
                raw={"entry": dict(entry)},
            )
        )

    out.sort(key=lambda x: x.published_utc)
    return out


class FmpForexNewsClient:
    def __init__(self, api_key: str, *, base_url: str) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def fetch(self, *, start_utc: datetime, end_utc: datetime, limit: int = 100) -> list[NewsItem]:
        resp = requests.get(
            self._base_url,
            params={
                "limit": int(limit),
                "from": start_utc.date().isoformat(),
                "to": end_utc.date().isoformat(),
                "apikey": self._api_key,
            },
            timeout=30,
        )
        resp.raise_for_status()
        payload: list[dict[str, Any]] = resp.json()

        out: list[NewsItem] = []
        for row in payload:
            title = str(row.get("title") or "").strip()
            url = str(row.get("url") or "").strip()
            published = _parse_fmp_published(row.get("publishedDate") or row.get("published_date"))
            if not title or not url or not published:
                continue
            excerpt = _clean_excerpt(row.get("text") or row.get("content") or row.get("summary"))
            origin = str(row.get("site") or row.get("source") or "FMP").strip()
            out.append(
                NewsItem(
                    source=f"{origin} (FMP)",
                    published_utc=published,
                    title=title,
                    url=normalize_url(url),
                    excerpt=excerpt,
                    pair_tag=None,
                    currencies=None,
                    raw={"source": "FMP", "payload": row},
                )
            )

        out.sort(key=lambda x: x.published_utc)
        return out


class FinnhubNewsClient:
    def __init__(self, api_key: str, *, base_url: str) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def fetch_forex(self, *, start_utc: datetime, end_utc: datetime) -> list[NewsItem]:
        # Finnhub endpoint returns latest; we filter by time window locally.
        resp = requests.get(
            self._base_url,
            params={"category": "forex", "token": self._api_key},
            timeout=30,
        )
        resp.raise_for_status()
        payload: list[dict[str, Any]] = resp.json()

        out: list[NewsItem] = []
        for row in payload:
            title = str(row.get("headline") or "").strip()
            url = str(row.get("url") or "").strip()
            published = _parse_finnhub_datetime(row.get("datetime"))
            if not title or not url or not published:
                continue
            if published < start_utc or published > end_utc:
                continue
            excerpt = _clean_excerpt(row.get("summary"))
            origin = str(row.get("source") or "Finnhub").strip()
            out.append(
                NewsItem(
                    source=f"{origin} (Finnhub)",
                    published_utc=published,
                    title=title,
                    url=normalize_url(url),
                    excerpt=excerpt,
                    pair_tag=None,
                    currencies=None,
                    raw={"source": "FINNHUB", "payload": row},
                )
            )

        out.sort(key=lambda x: x.published_utc)
        return out


def normalize_url(url: str) -> str:
    """
    Remove common tracking query parameters to improve cross-source dedupe.
    """
    try:
        p = urlparse(url)
    except Exception:
        return url

    q = [(k, v) for (k, v) in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    new_query = urlencode(q, doseq=True)
    return urlunparse((p.scheme, p.netloc, p.path, p.params, new_query, p.fragment))


def dedupe_news(items: list[NewsItem]) -> list[NewsItem]:
    seen: set[str] = set()
    out: list[NewsItem] = []
    for it in sorted(items, key=lambda x: x.published_utc):
        key = (it.url or "").strip().lower()
        if not key:
            key = f"{it.source.lower()}|{it.published_utc.isoformat()}|{it.title.lower()}"
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def _entry_published_utc(entry: dict[str, Any]) -> datetime:
    for k in ("published", "updated", "pubDate"):
        if k in entry and entry.get(k):
            try:
                dt = parsedate_to_datetime(entry[k])
                return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
    # feedparser sometimes provides structured time
    for k in ("published_parsed", "updated_parsed"):
        if entry.get(k):
            try:
                tm = entry[k]
                return datetime(*tm[:6], tzinfo=timezone.utc)
            except Exception:
                continue
    return datetime.now(timezone.utc)


def _clean_excerpt(x: Any, *, max_len: int = 500) -> Optional[str]:
    if x is None:
        return None
    s = str(x).strip()
    if not s:
        return None
    s = " ".join(s.split())
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def _parse_fmp_published(x: Any) -> Optional[datetime]:
    if x is None:
        return None
    s = str(x).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S%z"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except Exception:
            pass
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None


def _parse_finnhub_datetime(x: Any) -> Optional[datetime]:
    if x is None:
        return None
    try:
        return datetime.fromtimestamp(float(x), tz=timezone.utc)
    except Exception:
        return None


def _fxstreet_pair_tag(entry: dict[str, Any]) -> Optional[str]:
    """
    FXStreet RSS exposes a custom pair field in some feeds (e.g. MetaTrader feed).
    With feedparser, custom namespaces often appear under keys like:
      - "fxstnewsns_pair"
      - "fxstnewsns:pair"
    """
    for k in ("fxstnewsns_pair", "fxstnewsns:pair", "pair"):
        v = entry.get(k)
        if not v:
            continue
        s = str(v).strip()
        return s or None
    return None
