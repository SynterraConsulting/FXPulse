from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

from fxr.openai_client import OpenAiClient


WRITER_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "handover_bullets": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 8},
        "deep_dive_paragraphs": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 12},
        "selected_evidence_ids": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 20},
    },
    "required": ["handover_bullets", "deep_dive_paragraphs", "selected_evidence_ids"],
}


@dataclass(frozen=True)
class WriterResult:
    report_json: dict[str, Any]
    debug: dict[str, Any]


def build_writer_prompt(*, inputs: dict[str, Any]) -> str:
    return (
        "You are a professional FX desk note writer.\n"
        "\n"
        "Rules:\n"
        "- Use ONLY the provided facts and evidence; do not invent numbers, times, headlines, or events.\n"
        "- No trade advice. Observational language only.\n"
        "- Output must match the JSON schema exactly.\n"
        "- Prefer concrete wording tied to the facts table.\n"
        "\n"
        "FACTS (JSON):\n"
        f"{json.dumps(inputs['facts'], ensure_ascii=False, indent=2)}\n"
        "\n"
        "EVIDENCE ITEMS (JSON array; cite by evidence_id only):\n"
        f"{json.dumps(inputs['evidence'], ensure_ascii=False, indent=2)}\n"
        "\n"
        "TASK:\n"
        "1) Write 3–8 handover bullets summarizing prior session context + what to watch.\n"
        "2) Write 3–12 deep-dive paragraphs connecting technical regime, levels, and upcoming calendar risks.\n"
        "3) Select 3–12 evidence_ids that best support the report (no duplicates).\n"
    )


def write_report(
    *,
    openai: Optional[OpenAiClient],
    model_primary: str,
    model_escalate: str,
    inputs: dict[str, Any],
) -> WriterResult:
    if openai is None:
        return write_deterministic_fallback(inputs=inputs)

    prompt = build_writer_prompt(inputs=inputs)
    try:
        return _write_once(openai=openai, model=model_primary, prompt=prompt)
    except Exception as e:
        return _write_once(openai=openai, model=model_escalate, prompt=prompt, prior_error=str(e))


def _write_once(*, openai: OpenAiClient, model: str, prompt: str, prior_error: str | None = None) -> WriterResult:
    resp = openai.generate_text(model=model, input_text=prompt, json_schema=WRITER_JSON_SCHEMA, timeout_s=120)
    try:
        report_json = json.loads(resp.output_text)
    except Exception as e:
        raise RuntimeError(f"Failed to parse writer JSON output: {e}; raw={resp.output_text[:400]}") from e

    _validate_writer_json(report_json)
    debug = {"model": model, "response_id": resp.raw.get("id")}
    if prior_error:
        debug["escalated_from_error"] = prior_error[:300]
    return WriterResult(report_json=report_json, debug=debug)


def _validate_writer_json(report_json: dict[str, Any]) -> None:
    for key in ("handover_bullets", "deep_dive_paragraphs", "selected_evidence_ids"):
        if key not in report_json or not isinstance(report_json[key], list) or not report_json[key]:
            raise ValueError(f"Invalid writer output: missing/empty {key}")
    if len(report_json["handover_bullets"]) > 8:
        raise ValueError("handover_bullets too long")
    if len(report_json["deep_dive_paragraphs"]) > 12:
        raise ValueError("deep_dive_paragraphs too long")


def write_deterministic_fallback(*, inputs: dict[str, Any]) -> WriterResult:
    facts = inputs["facts"]
    pair = facts.get("pair")
    session = str(facts.get("session", "")).replace("_", " ")
    daily = facts.get("daily") or {}
    levels = facts.get("key_levels") or {}

    bullets = [
        f"{pair} — {session.title()} session prep based on frozen cutoff data.",
        _fmt_tech_bullet(daily),
        _fmt_levels_bullet(levels),
        "Upcoming macro events are listed in Sources (Selected).",
    ]
    paragraphs = [
        "This is a deterministic fallback report body (LLM disabled).",
        "It uses computed technical indicators and key levels for context and highlights upcoming scheduled events.",
        "Enable `OPENAI_API_KEY` to generate full professional prose from the same evidence pack.",
    ]
    selected = [e["evidence_id"] for e in inputs.get("evidence", [])[:8]]
    return WriterResult(
        report_json={"handover_bullets": bullets, "deep_dive_paragraphs": paragraphs, "selected_evidence_ids": selected},
        debug={"model": "fallback"},
    )


def _fmt_tech_bullet(daily: dict[str, Any]) -> str:
    parts: list[str] = []
    for k in ("sma20", "sma50", "rsi14", "atr14"):
        v = daily.get(k)
        if v is None:
            continue
        parts.append(f"{k.upper()}={v:.4f}" if isinstance(v, (int, float)) else f"{k.upper()}={v}")
    return "Technical snapshot: " + (", ".join(parts) if parts else "insufficient data for indicators.")


def _fmt_levels_bullet(levels: dict[str, Any]) -> str:
    def fmt(x: Any) -> str:
        return f"{x:.4f}" if isinstance(x, (int, float)) else "n/a"

    return (
        "Key levels: "
        f"prior day H/L {fmt(levels.get('prior_day_high'))}/{fmt(levels.get('prior_day_low'))}; "
        f"prior week H/L {fmt(levels.get('prior_week_high'))}/{fmt(levels.get('prior_week_low'))}."
    )

