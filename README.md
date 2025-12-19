# Forex

Agentic FX report system (in progress).

## Coverage (MVP)
Majors:
- EUR/USD
- GBP/USD
- USD/JPY
- USD/CHF
- AUD/USD
- USD/CAD
- NZD/USD

Liquid crosses:
- EUR/JPY
- EUR/GBP
- GBP/JPY
- AUD/JPY
- EUR/CHF
- CAD/JPY

## Report cadence (GMT)
Daily session reports publish “as soon as ready” with a hard minimum lead time of 20 minutes before session open.

Session opens (canonical):
- Asia (Tokyo): 00:00 GMT
- London: 08:00 GMT
- New York: 13:00 GMT

Weekly report:
- Sunday 21:00 GMT (before weekly open at 22:00 GMT)

Weekend rule:
- FX closed Fri 22:00 GMT → Sun 22:00 GMT (no session reports in this window)

## Holiday suppression + notification
If the session’s primary center is on a banking holiday, suppress the session report and send a brief note:
“No <SESSION> report due to <HOLIDAY NAME>.”

Primary holiday calendars:
- Asia: Japan (JPX/BoJ banking holidays)
- London: UK bank holidays (gov.uk)
- New York: US Federal Reserve banking holidays (NYSE as fallback only)

## Data cutoff + generation timestamps (mandatory)
Each run freezes a single data window at agent start:
- Record `data_cutoff_utc` at start and pass to all sub-agents.
- Record `generated_utc` at end.
- Do not change analytical conclusions after cutoff.

## Data sources (failover, no blending)
FX prices:
- Primary: Twelve Data
- Hot standby: Alpha Vantage

Economic calendar:
- Base calendar (system of record): Financial Modeling Prep (UTC timestamps)
- Patch calendar: Finnhub
- Store raw payloads; normalize into a unified schema; dedupe/merge with confidence scores.

## Calendar dedupe tolerances
Default match window is by event type:
- Hard data releases (CPI, NFP, GDP, PMIs, etc.): ±5 min
- Rate decisions + scheduled statements: ±10–15 min
- Press conferences: ±15 min
- Testimony/hearings: ±30 min
- Speeches/panels/remarks: ±60 min, and require matching institution/speaker when available

Also store “scheduled time” and any provider “last updated/revised” timestamp when available.

## News sources (POC)
Tier-1 (official, RSS):
- FXStreet (English news RSS): `https://www.fxstreet.com/rss/news`
- Federal Reserve Board press releases (RSS): `https://www.federalreserve.gov/feeds/press_all.xml`
- ECB press/communications (RSS): `https://www.ecb.europa.eu/rss/press.html`

Tier-2 (aggregated APIs):
- FMP Forex News API: `https://financialmodelingprep.com/api/v4/forex_news`
- Finnhub News (category=forex): `https://finnhub.io/api/v1/news?category=forex`

POC tagging policy:
- Use FXStreet `<fxstnewsns:pair>` when present.
- Fallback to keyword/currency detection from titles when missing.
POC selection preference:
- Fed/ECB RSS items are treated as higher-impact evidence than aggregator headlines (scored higher and surfaced earlier).

## News storage policy (POC)
To minimize licensing/copyright risk and cost:
- Store only: `title`, `published_utc`, `source`, `url`, and a short excerpt (280–500 chars).
- Do not scrape or store full article text in the POC.
- The LLM sees only the excerpt + metadata + computed facts.

## Sources in PDFs
Each pair PDF includes a `Sources (Selected)` section at the end with ~5–12 items (UTC timestamp, source, title, URL).
Internally, maintain an evidence log mapping report claims → evidence IDs.

## Email delivery (MVP)
- Email-only delivery.
- PDFs delivered via unique S3 pre-signed download links per recipient.
- Link expiry: 48 hours.
- Email may contain multiple links (per recipient subscriptions).

Watermarking:
- PDFs are watermarked with `customer_id`.

## Your follow-ups (keys/accounts)
You will provision API keys for:
- Twelve Data
- Alpha Vantage
- Financial Modeling Prep
- Finnhub

## Quick start
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## POC: generate a PDF (single pair)
1) Copy `.env.example` to `.env` and set API keys.
2) Create a test customer (SQLite) and capture the printed `customer_id`:

```bash
python scripts/seed_customer.py --email you@example.com
```

3) Generate a report PDF (writes to `./out`):

```bash
python main.py --pair EURUSD --session london --customer-id CUST-...
```

Notes:
- If `OPENAI_API_KEY` is not set, the system generates a deterministic fallback report body.
- For the POC, supported pairs are `EURUSD`, `GBPJPY`, `EURGBP` and sessions are `asia`, `london`, `new_york`.

## POC: generate PDFs for all subscribers
After seeding one or more customers into SQLite, generate all PDFs for a session:

```bash
python scripts/run_session.py --session london
```
