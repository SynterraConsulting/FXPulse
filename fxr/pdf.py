from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from fxr.report import PairReport


@dataclass(frozen=True)
class PdfStyle:
    title_color: str = "#111827"
    text_color: str = "#111827"
    muted_color: str = "#6B7280"
    watermark_color: str = "#D1D5DB"


def render_pair_report_pdf(report: PairReport, *, out_path: Path, style: PdfStyle | None = None) -> Path:
    style = style or PdfStyle()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    c = canvas.Canvas(str(out_path), pagesize=LETTER)
    width, height = LETTER

    _watermark(c, report.customer_id, width=width, height=height, color=style.watermark_color)

    x = 0.75 * inch
    y = height - 0.85 * inch

    c.setFillColor(HexColor(style.title_color))
    c.setFont("Helvetica-Bold", 18)
    c.drawString(x, y, f"{report.pair_display} — {report.session_name.title()} Session Report")

    y -= 0.35 * inch
    c.setFillColor(HexColor(style.muted_color))
    c.setFont("Helvetica", 10)
    c.drawString(x, y, f"Data cutoff (UTC): {report.data_cutoff_utc.isoformat(timespec='seconds')}")
    y -= 0.18 * inch
    c.drawString(x, y, f"Generated (UTC): {report.generated_utc.isoformat(timespec='seconds')}")

    y -= 0.35 * inch
    c.setFillColor(HexColor(style.text_color))

    y = _section_title(c, x, y, "Handover")
    y = _bullets(c, x, y, report.handover_bullets)

    y -= 0.15 * inch
    y = _section_title(c, x, y, "Deep Dive")
    y = _paragraphs(c, x, y, report.deep_dive_paragraphs)

    y -= 0.15 * inch
    y = _section_title(c, x, y, "Sources (Selected)")
    y = _sources(c, x, y, report.sources_selected)

    _footer(c, report.customer_id, width=width)
    c.showPage()
    c.save()
    return out_path


def _watermark(c: canvas.Canvas, customer_id: str, *, width: float, height: float, color: str) -> None:
    c.saveState()
    c.setFillColor(HexColor(color))
    c.setFont("Helvetica-Bold", 36)
    c.translate(width / 2, height / 2)
    c.rotate(30)
    c.drawCentredString(0, 0, customer_id)
    c.restoreState()


def _footer(c: canvas.Canvas, customer_id: str, *, width: float) -> None:
    c.saveState()
    c.setFont("Helvetica", 9)
    c.setFillColor(HexColor("#6B7280"))
    c.drawString(0.75 * inch, 0.55 * inch, f"Customer ID: {customer_id}")
    c.drawRightString(width - 0.75 * inch, 0.55 * inch, "For informational purposes only. Not investment advice.")
    c.restoreState()


def _section_title(c: canvas.Canvas, x: float, y: float, title: str) -> float:
    if y < 1.6 * inch:
        c.showPage()
        width, height = LETTER
        y = height - 0.85 * inch
    c.setFont("Helvetica-Bold", 13)
    c.drawString(x, y, title)
    return y - 0.22 * inch


def _bullets(c: canvas.Canvas, x: float, y: float, bullets: list[str]) -> float:
    c.setFont("Helvetica", 11)
    for b in bullets:
        y = _ensure_space(c, y)
        c.drawString(x, y, "\u2022 " + b)
        y -= 0.18 * inch
    return y


def _paragraphs(c: canvas.Canvas, x: float, y: float, paragraphs: list[str]) -> float:
    c.setFont("Helvetica", 11)
    for p in paragraphs:
        y = _ensure_space(c, y)
        for line in _wrap(p, max_chars=105):
            y = _ensure_space(c, y)
            c.drawString(x, y, line)
            y -= 0.18 * inch
        y -= 0.08 * inch
    return y


def _sources(c: canvas.Canvas, x: float, y: float, sources: Iterable) -> float:
    c.setFont("Helvetica", 9.5)
    for s in sources:
        y = _ensure_space(c, y, min_y=1.1 * inch)
        line = f"{s.timestamp_utc.isoformat(timespec='minutes')} — {s.source}: {s.title} ({s.url})"
        for wline in _wrap(line, max_chars=120):
            y = _ensure_space(c, y, min_y=1.1 * inch)
            c.drawString(x, y, wline)
            y -= 0.16 * inch
    return y


def _wrap(text: str, *, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    buf: list[str] = []
    for w in words:
        candidate = (" ".join(buf + [w])).strip()
        if len(candidate) <= max_chars:
            buf.append(w)
        else:
            if buf:
                lines.append(" ".join(buf))
            buf = [w]
    if buf:
        lines.append(" ".join(buf))
    return lines


def _ensure_space(c: canvas.Canvas, y: float, *, min_y: float = 1.3 * inch) -> float:
    if y >= min_y:
        return y
    c.showPage()
    width, height = LETTER
    return height - 0.85 * inch

