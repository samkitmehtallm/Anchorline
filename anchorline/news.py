"""News and filings sources.

Three sources, chosen deliberately to span different reliability profiles
so source-trust learning (trust.py) has something real to differentiate:

- ``alpaca``: Alpaca's own news endpoint (Benzinga-sourced), fast but noisy.
- ``sec_edgar``: SEC EDGAR real-time filing index — material 8-K filings are
  slower to appear but about as authoritative as a public source gets.
- ``fed``: Federal Reserve press releases — low frequency, high macro impact.

Each returns a list of ``NewsItem`` the caller hasn't seen before (dedup is
the caller's job, via storage's ``news_seen`` collection).
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone

import requests

from anchorline import config
from anchorline.models import NewsItem

log = logging.getLogger(__name__)

_EARNINGS_WORDS = re.compile(r"\b(earnings|eps|revenue|guidance|quarter(ly)?)\b", re.I)
_FILING_WORDS = re.compile(r"\b(8-K|10-Q|10-K|filing|SEC)\b", re.I)
_LEGAL_WORDS = re.compile(r"\b(lawsuit|investigation|settlement|fraud|probe)\b", re.I)
_ANALYST_WORDS = re.compile(r"\b(upgrade|downgrade|price target|initiat(es|ed|ion))\b", re.I)
_MACRO_WORDS = re.compile(r"\b(fed|rate|inflation|fomc|jobs report|CPI)\b", re.I)


def _event_type(headline: str) -> str:
    if _FILING_WORDS.search(headline):
        return "filing"
    if _EARNINGS_WORDS.search(headline):
        return "earnings"
    if _LEGAL_WORDS.search(headline):
        return "legal"
    if _ANALYST_WORDS.search(headline):
        return "analyst"
    if _MACRO_WORDS.search(headline):
        return "macro"
    return "other"


def _news_id(source: str, headline: str, published_at: str) -> str:
    return hashlib.sha256(f"{source}|{headline}|{published_at}".encode()).hexdigest()[:16]


def fetch_alpaca_news(watchlist: list[str], lookback_minutes: int = 180) -> list[NewsItem]:
    if not (config.SETTINGS.alpaca_key and config.SETTINGS.alpaca_secret):
        return []
    since = (datetime.now(timezone.utc) - timedelta(minutes=lookback_minutes)).isoformat()
    try:
        resp = requests.get(
            f"{config.SETTINGS.alpaca_data_url}/v1beta1/news",
            headers={
                "APCA-API-KEY-ID": config.SETTINGS.alpaca_key,
                "APCA-API-SECRET-KEY": config.SETTINGS.alpaca_secret,
            },
            params={"symbols": ",".join(watchlist), "start": since, "limit": 50},
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.warning("alpaca news fetch failed: %s", exc)
        return []

    items = []
    for n in resp.json().get("news", []):
        for symbol in n.get("symbols", []) or [None]:
            if symbol is None or (watchlist and symbol not in watchlist):
                continue
            headline = n.get("headline", "")
            items.append(
                NewsItem(
                    id=_news_id("alpaca", headline, n.get("created_at", "")),
                    symbol=symbol,
                    source="alpaca",
                    headline=headline,
                    url=n.get("url", ""),
                    published_at=n.get("created_at", ""),
                    body=n.get("summary", ""),
                    event_type=_event_type(headline),
                )
            )
    return items


def fetch_sec_edgar_filings(watchlist_ciks: dict[str, str]) -> list[NewsItem]:
    """``watchlist_ciks`` maps ticker -> 10-digit zero-padded CIK."""
    if not watchlist_ciks:
        return []
    items: list[NewsItem] = []
    for ticker, cik in watchlist_ciks.items():
        try:
            resp = requests.get(
                f"https://data.sec.gov/submissions/CIK{cik}.json",
                headers={"User-Agent": "Anchorline Capital pilot research@anchorline.test"},
                timeout=15,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.warning("SEC EDGAR fetch failed for %s: %s", ticker, exc)
            continue
        recent = resp.json().get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accns = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])
        for form, fdate, accn, doc in zip(forms, dates, accns, docs):
            if form not in ("8-K", "10-Q", "10-K"):
                continue
            accn_nodash = accn.replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn_nodash}/{doc}"
            headline = f"{ticker}: {form} filed {fdate}"
            items.append(
                NewsItem(
                    id=_news_id("sec_edgar", headline, fdate),
                    symbol=ticker,
                    source="sec_edgar",
                    headline=headline,
                    url=url,
                    published_at=fdate,
                    event_type="filing",
                )
            )
    return items


def fetch_fed_releases() -> list[NewsItem]:
    """Federal Reserve press releases — macro items, not tied to one symbol."""
    try:
        resp = requests.get(
            "https://www.federalreserve.gov/feeds/press_all.xml", timeout=15
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.warning("Fed RSS fetch failed: %s", exc)
        return []
    items = []
    for m in re.finditer(
        r"<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>.*?<pubDate>(.*?)</pubDate>",
        resp.text,
        re.S,
    ):
        headline, url, pub = m.groups()
        items.append(
            NewsItem(
                id=_news_id("fed", headline, pub),
                symbol="MACRO",
                source="fed",
                headline=headline.strip(),
                url=url.strip(),
                published_at=pub.strip(),
                event_type="macro",
            )
        )
    return items[:10]


def fetch_all(watchlist: list[str], watchlist_ciks: dict[str, str]) -> list[NewsItem]:
    items = []
    items += fetch_alpaca_news(watchlist)
    items += fetch_sec_edgar_filings(watchlist_ciks)
    items += fetch_fed_releases()
    return items
