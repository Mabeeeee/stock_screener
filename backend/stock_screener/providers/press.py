"""`PressSource` : Google Actualités (flux RSS de recherche) et Yahoo (par ticker).

- **Google Actualités** : flux RSS public `news.google.com/rss/search`, sans clé. Titre,
  média, date et lien (redirection Google vers l'article) ; pas le texte de l'article.
  100 articles au plus par requête. Recherche en français (`hl=fr`, `gl=FR`).
- **Yahoo** (`yfinance.Ticker.news`) : une dizaine d'articles récents, surtout en anglais.
  Utile pour les valeurs étrangères.

Le filtre (médias pour investisseurs, nom dans le titre, doublons) est appliqué ensuite par
`domain/announcements.py`. Voir docs/annonces.md.
"""

import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from stock_screener.providers.news import Article, HttpGet, NewsError, http_get

GOOGLE_URL = "https://news.google.com/rss/search"
# 6 mois : la fenêtre des annonces (voir research/announcements.py)
GOOGLE_WINDOW = "when:183d"


def parse_google_rss(xml: bytes) -> list[Article]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise NewsError(f"Flux Google Actualités illisible : {exc}") from exc
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        source = item.find("source")
        publisher = source.text.strip() if source is not None and source.text else None
        # Google ajoute « - Média » à la fin du titre
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3].rstrip()
        date = item.findtext("pubDate")
        link = item.findtext("link")
        guid = item.findtext("guid") or link
        if not title or not date or not guid:
            continue
        try:
            published = parsedate_to_datetime(date).astimezone(UTC)
        except (TypeError, ValueError):
            continue
        out.append(Article(guid, published, title, publisher, link))
    return out


class GoogleNews:
    name = "Google Actualités"

    def __init__(self, get: HttpGet = http_get):
        self._get = get

    def articles(self, query: str, ticker: str | None, since: datetime) -> list[Article]:
        params = {
            "q": f'"{query}" {GOOGLE_WINDOW}',
            "hl": "fr",
            "gl": "FR",
            "ceid": "FR:fr",
        }
        try:
            body = self._get(GOOGLE_URL, params)
        except Exception as exc:
            raise NewsError(f"Google Actualités injoignable : {exc}") from exc
        return [a for a in parse_google_rss(body) if a.published_at >= since]


def _yf_news(ticker: str) -> list[dict]:
    import yfinance as yf  # import tardif : long à charger

    return yf.Ticker(ticker).news or []


def parse_yahoo(items: list[dict]) -> list[Article]:
    out = []
    for raw in items:
        c = raw.get("content", raw)
        title = (c.get("title") or "").strip()
        date = c.get("pubDate") or c.get("displayTime")
        if not title or not date:
            continue
        try:
            published = datetime.fromisoformat(date.replace("Z", "+00:00")).astimezone(UTC)
        except ValueError:
            continue
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get(
            "url"
        )
        publisher = (c.get("provider") or {}).get("displayName")
        out.append(
            Article(str(raw.get("id") or c.get("id") or url), published, title, publisher, url)
        )
    return out


class YahooNews:
    name = "Yahoo"

    def __init__(self, load: Callable[[str], list[dict]] = _yf_news):
        self._load = load

    def articles(self, query: str, ticker: str | None, since: datetime) -> list[Article]:
        if not ticker:
            return []
        try:
            items = self._load(ticker)
        except Exception as exc:
            raise NewsError(f"Yahoo injoignable : {exc}") from exc
        return [a for a in parse_yahoo(items) if a.published_at >= since]
