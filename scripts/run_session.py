from __future__ import annotations

import argparse
from pathlib import Path
from datetime import timedelta

from fxr.builder import build_pair_report, build_session_inputs
from fxr.config import load_settings
from fxr.db import connect, init_db, list_active_customers, list_active_subscriptions
from fxr.econ import FinnhubCalendarClient, FmpCalendarClient
from fxr.fx import TwelveDataClient
from fxr.news import FmpForexNewsClient, FinnhubNewsClient, fetch_rss, dedupe_news
from fxr.openai_client import OpenAiClient
from fxr.pairs import get_pair
from fxr.pdf import render_pair_report_pdf
from fxr.timeutil import utc_now
from fxr.writer import write_report


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate PDFs for all active customers/subscriptions (POC).")
    ap.add_argument("--db", default="./data/app.sqlite", help="SQLite path")
    ap.add_argument("--session", required=True, help="asia|london|new_york")
    ap.add_argument("--out-dir", default="./out", help="Output directory root")
    args = ap.parse_args()

    session = args.session.strip().lower()
    if session not in {"asia", "london", "new_york"}:
        raise ValueError("session must be asia|london|new_york")

    settings = load_settings()
    if not settings.twelvedata_api_key:
        raise RuntimeError("Missing TWELVEDATA_API_KEY")
    if not settings.fmp_api_key:
        raise RuntimeError("Missing FMP_API_KEY")
    if not settings.finnhub_api_key:
        raise RuntimeError("Missing FINNHUB_API_KEY")

    conn = connect(Path(args.db))
    init_db(conn)
    customers = list_active_customers(conn)

    twelvedata = TwelveDataClient(settings.twelvedata_api_key)
    fmp = FmpCalendarClient(settings.fmp_api_key)
    finnhub = FinnhubCalendarClient(settings.finnhub_api_key)

    openai = OpenAiClient(settings.openai_api_key) if settings.openai_api_key else None

    data_cutoff_utc = utc_now()
    generated_utc = utc_now()
    out_root = Path(args.out_dir)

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
                start_utc=news_start, end_utc=news_end, limit=200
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

    for customer in customers:
        pairs = list_active_subscriptions(conn, customer_id=customer.customer_id)
        if not pairs:
            continue
        for pair_code in pairs:
            pair = get_pair(pair_code)
            try:
                inputs = build_session_inputs(
                    pair=pair,
                    session=session,
                    data_cutoff_utc=data_cutoff_utc,
                    twelvedata=twelvedata,
                    fmp=fmp,
                    finnhub=finnhub,
                    news_items=news_items,
                )
                writer = write_report(
                    openai=openai,
                    model_primary=settings.openai_model_primary,
                    model_escalate=settings.openai_model_escalate,
                    inputs=inputs,
                )
                report = build_pair_report(
                    pair=pair,
                    session=session,
                    data_cutoff_utc=data_cutoff_utc,
                    generated_utc=generated_utc,
                    customer_id=customer.customer_id,
                    writer_json=writer.report_json,
                    evidence=list(inputs.get("evidence") or []),
                    debug=writer.debug,
                )
                out_path = (
                    out_root
                    / customer.customer_id
                    / f"{pair.code}_{session}_{generated_utc.strftime('%Y%m%dT%H%M%SZ')}.pdf"
                )
                render_pair_report_pdf(report, out_path=out_path)
                print(f"Wrote {out_path}")
            except Exception as e:
                print(f"ERROR {customer.customer_id} {pair_code}: {e}")


if __name__ == "__main__":
    main()
