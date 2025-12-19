from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional


@dataclass(frozen=True)
class SourceItem:
    timestamp_utc: datetime
    source: str
    title: str
    url: str


@dataclass(frozen=True)
class PairReport:
    pair_display: str
    session_name: str
    data_cutoff_utc: datetime
    generated_utc: datetime
    handover_bullets: list[str]
    deep_dive_paragraphs: list[str]
    sources_selected: list[SourceItem]
    customer_id: str
    debug: Optional[dict[str, Any]] = None

