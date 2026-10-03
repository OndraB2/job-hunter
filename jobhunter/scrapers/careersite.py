"""Kariérní weby firem na platformě Alma Career (firma.jobs.cz).

Inzeráty z Jobs.cz/Prace.cz často vedou na kariérní web firmy, který obsah dotahuje až
v prohlížeči (JavaScript) z GraphQL API. Stejně jako prohlížeč si z veřejného JS webu
vezmeme konfiguraci widgetu (id + veřejný apiKey) a popis načteme přímo z API.
"""
import logging
import re
import threading
from urllib.parse import parse_qs, urlparse

from ..http import Http
from .base import html_to_text

log = logging.getLogger(__name__)

API = "https://api.capybara.lmc.cz/api/graphql/widget"
DETAIL_QUERY = """query Detail($widgetId: ID!, $jobAdId: ID!, $host: String) {
  widget(id: $widgetId, host: $host) {
    jobAd(id: $jobAdId) { id title headerText content { htmlContent sections { title text } } }
  }
}"""

_SCRIPT_RX = re.compile(r'<script[^>]+src="([^"]*/assets/js/script\.min\.js[^"]*)"')
_REDIRECT_RX = re.compile(r"url='([^']+)'")
# nová verze webů: konfigurace v JS bundlu; starší: window.__LMC_CAREER_WIDGET__ přímo v HTML
_WIDGET_RX = re.compile(r'"id":"([0-9a-f-]{36})","apiKey":"([0-9a-f]{20,})"')
_INLINE_WIDGET_RX = re.compile(r'"apiKey":"([0-9a-f]{20,})","widgetId":"([0-9a-f-]{36})"')
_ID_RX = re.compile(r"/pd/(\d+)")

_widgets: dict[str, tuple[str, str] | None] = {}  # host -> (widget_id, api_key)
_lock = threading.Lock()


def is_career_site(url: str) -> bool:
    host = urlparse(url).netloc
    return host.endswith(".jobs.cz") and host != "www.jobs.cz"


def _job_ad_id(url: str) -> str | None:
    parsed = urlparse(url)
    if m := _ID_RX.search(parsed.path):
        return m.group(1)
    return (parse_qs(parsed.query).get("id") or [None])[0]


def _widget(http: Http, host: str, page_html: str) -> tuple[str, str] | None:
    with _lock:
        if host in _widgets:
            return _widgets[host]
    found = None
    if m := _INLINE_WIDGET_RX.search(page_html):
        found = (m.group(2), m.group(1))
    elif m := _SCRIPT_RX.search(page_html):
        src = m.group(1)
        src = src if src.startswith("http") else f"https://{host}{src}"
        js = http.get(src).text
        if (r := _REDIRECT_RX.search(js)) and len(js) < 5000:  # stránka s meta refresh na CDN
            js = http.get(r.group(1)).text
        if w := _WIDGET_RX.search(js):
            found = (w.group(1), w.group(2))
    with _lock:
        _widgets[host] = found
    return found


def fetch_description(http: Http, final_url: str, page_html: str) -> str:
    """Popis nabídky z kariérního webu; prázdný řetězec, když se nepodaří."""
    host = urlparse(final_url).netloc
    ad_id = _job_ad_id(final_url)
    try:
        widget = _widget(http, host, page_html) if ad_id else None
        if not widget:
            log.info("Kariérní web %s: nenašel jsem konfiguraci widgetu", final_url)
            return ""
        widget_id, api_key = widget
        data = http.post(API, headers={"X-API-KEY": api_key}, json={
            "query": DETAIL_QUERY,
            "variables": {"widgetId": widget_id, "jobAdId": ad_id, "host": host},
        }).json()
    except Exception as e:  # nevyšlo → volající použije text z HTML
        log.info("Kariérní web %s: %s", final_url, e)
        return ""
    ad = (((data.get("data") or {}).get("widget") or {}).get("jobAd")) or {}
    content = ad.get("content") or {}
    sections = " ".join(f"<h3>{s.get('title') or ''}</h3>{s.get('text') or ''}"
                        for s in content.get("sections") or [])
    # headerText = představení firmy; dáváme ho až za samotnou náplň práce
    html = f"<body>{content.get('htmlContent') or ''}{sections}<p>{ad.get('headerText') or ''}</p></body>"
    return html_to_text(html, ("body",))
