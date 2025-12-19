from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import os
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    data_dir: Path

    twelvedata_api_key: Optional[str]
    alphavantage_api_key: Optional[str]
    fmp_api_key: Optional[str]
    finnhub_api_key: Optional[str]

    news_lookback_hours: int
    fxstreet_rss_news_url: str
    fed_rss_press_all_url: str
    ecb_rss_press_url: str
    fmp_forex_news_url: str
    finnhub_news_url: str

    openai_api_key: Optional[str]
    openai_model_primary: str
    openai_model_escalate: str


def load_settings(*, env_path: Optional[Path] = None) -> Settings:
    if env_path is not None:
        load_dotenv(env_path)
    else:
        load_dotenv()

    data_dir = Path(os.getenv("DATA_DIR", "./data")).resolve()

    return Settings(
        data_dir=data_dir,
        twelvedata_api_key=os.getenv("TWELVEDATA_API_KEY"),
        alphavantage_api_key=os.getenv("ALPHAVANTAGE_API_KEY"),
        fmp_api_key=os.getenv("FMP_API_KEY"),
        finnhub_api_key=os.getenv("FINNHUB_API_KEY"),
        news_lookback_hours=int(os.getenv("NEWS_LOOKBACK_HOURS", "36")),
        fxstreet_rss_news_url=os.getenv("FXSTREET_RSS_NEWS_URL", "https://www.fxstreet.com/rss/news"),
        fed_rss_press_all_url=os.getenv("FED_RSS_PRESS_ALL_URL", "https://www.federalreserve.gov/feeds/press_all.xml"),
        ecb_rss_press_url=os.getenv("ECB_RSS_PRESS_URL", "https://www.ecb.europa.eu/rss/press.html"),
        fmp_forex_news_url=os.getenv("FMP_FOREX_NEWS_URL", "https://financialmodelingprep.com/api/v4/forex_news"),
        finnhub_news_url=os.getenv("FINNHUB_NEWS_URL", "https://finnhub.io/api/v1/news"),
        openai_api_key=os.getenv("OPENAI_API_KEY"),
        openai_model_primary=os.getenv("OPENAI_MODEL_PRIMARY", "gpt-4o-mini"),
        openai_model_escalate=os.getenv("OPENAI_MODEL_ESCALATE", "gpt-4o"),
    )
