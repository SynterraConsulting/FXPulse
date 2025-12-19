from __future__ import annotations

import argparse
from pathlib import Path
from datetime import timedelta

from fxr.builder import build_pair_report, build_session_inputs
from fxr.config import load_settings
from fxr.econ import FinnhubCalendarClient, FmpCalendarClient
from fxr.fx import TwelveDataClient
from fxr.news import FmpForexNewsClient, FinnhubNewsClient, fetch_rss, dedupe_news
from fxr.openai_client import OpenAiClient
from fxr.pairs import get_pair
from fxr.pdf import render_pair_report_pdf
from fxr.timeutil import utc_now
from fxr.writer import write_report


def main() -> None:
    ap = argparse.ArgumentParser(description="FX report POC: generate a per-pair PDF.")
    ap.add_argument("--pair", required=True, help="Pair code: EURUSD|GBPJPY|EURGBP")
    ap.add_argument("--session", required=True, help="Session: asia|london|new_york")
    ap.add_argument("--customer-id", required=True, help="Watermark customer_id, e.g. CUST-...")
    ap.add_argument("--out-dir", default="./out", help="Output directory for PDFs")
    args = ap.parse_args()

    settings = load_settings()
    pair = get_pair(args.pair)
    session = args.session.strip().lower()
    if session not in {"asia", "london", "new_york"}:
        raise ValueError("session must be asia|london|new_york")

    if not settings.twelvedata_api_key:
        raise RuntimeError("Missing TWELVEDATA_API_KEY")
    if not settings.fmp_api_key:
        raise RuntimeError("Missing FMP_API_KEY")
    if not settings.finnhub_api_key:
        raise RuntimeError("Missing FINNHUB_API_KEY")

    data_cutoff_utc = utc_now()

    news_start = data_cutoff_utc - timedelta(hours=settings.news_lookback_hours)
    news_end = data_cutoff_utc
    news_items = []
    try:
        news_items.extend(fetch_rss(settings.fxstreet_rss_news_url, source="FXStreet", timeout_s=20))
    except Exception as e:
        print(f"WARN: FXStreet RSS failed: {e}")
    try:
        news_items.extend(fetch_rss(settings.fed_rss_press_all_url, source="Fed", timeout_s=20))
    except Exception as e:
        print(f"WARN: Fed RSS failed: {e}")
    try:
        news_items.extend(fetch_rss(settings.ecb_rss_press_url, source="ECB", timeout_s=20))
    except Exception as e:
        print(f"WARN: ECB RSS failed: {e}")

    try:
        news_items.extend(
            FmpForexNewsClient(settings.fmp_api_key, base_url=settings.fmp_forex_news_url).fetch(
                start_utc=news_start, end_utc=news_end, limit=100
            )
        )
    except Exception as e:
        print(f"WARN: FMP forex news failed: {e}")
    try:
        news_items.extend(
            FinnhubNewsClient(settings.finnhub_api_key, base_url=settings.finnhub_news_url).fetch_forex(
                start_utc=news_start, end_utc=news_end
            )
        )
    except Exception as e:
        print(f"WARN: Finnhub forex news failed: {e}")

    news_items = [n for n in dedupe_news(news_items) if n.published_utc >= news_start and n.published_utc <= news_end]

    inputs = build_session_inputs(
        pair=pair,
        session=session,
        data_cutoff_utc=data_cutoff_utc,
        twelvedata=TwelveDataClient(settings.twelvedata_api_key),
        fmp=FmpCalendarClient(settings.fmp_api_key),
        finnhub=FinnhubCalendarClient(settings.finnhub_api_key),
        news_items=news_items,
    )

    openai = OpenAiClient(settings.openai_api_key) if settings.openai_api_key else None
    writer = write_report(
        openai=openai,
        model_primary=settings.openai_model_primary,
        model_escalate=settings.openai_model_escalate,
        inputs=inputs,
    )

    generated_utc = utc_now()
    report = build_pair_report(
        pair=pair,
        session=session,
        data_cutoff_utc=data_cutoff_utc,
        generated_utc=generated_utc,
        customer_id=args.customer_id,
        writer_json=writer.report_json,
        evidence=list(inputs.get("evidence") or []),
        debug=writer.debug,
    )

    out_dir = Path(args.out_dir)
    out_path = out_dir / f"{pair.code}_{session}_{generated_utc.strftime('%Y%m%dT%H%M%SZ')}.pdf"
    render_pair_report_pdf(report, out_path=out_path)
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
