import re
from typing import Iterable

from bs4 import BeautifulSoup

from ..http import Http
from ..models import Job


class BaseScraper:
    name = ""   # klíč v DB
    label = ""  # zobrazovaný název
    # True = portál má strukturované pole pro práci z domova, takže když chybí a popis nic
    # nezmiňuje, jde nejspíš o práci v kanceláři
    onsite_default = False
    # CSS selektory hlavního obsahu detailu (první, který obsahuje text, vyhrává)
    detail_selectors: tuple[str, ...] = ("main", "article", "body")

    def __init__(self, http: Http):
        self.http = http

    def search(self, query: str) -> Iterable[Job]:
        """Vrací nabídky z výsledků vyhledávání (bez popisu)."""
        raise NotImplementedError

    def fetch_detail(self, job: Job) -> Job:
        """Doplní popis nabídky. Výchozí: text hlavního obsahu stránky."""
        from . import careersite  # careersite importuje html_to_text odsud

        resp = self.http.get(job.url)
        # kariérní weby firem (firma.jobs.cz) renderují obsah JavaScriptem – v HTML je jen patička
        if careersite.is_career_site(str(resp.url)):
            job.description = careersite.fetch_description(self.http, str(resp.url), resp.text)
            if job.description:
                return job
        job.description = html_to_text(resp.text, self.detail_selectors)
        return job


_WS = re.compile(r"\s+")


def clean(text: str | None) -> str:
    return _WS.sub(" ", text or "").replace("‍", "").strip()


def html_to_text(html: str, selectors: tuple[str, ...] = ("main", "article", "body")) -> str:
    soup = BeautifulSoup(html, "lxml")
    meta = soup.select_one('meta[name="description"], meta[property="og:description"]')
    prefix = clean(meta.get("content")) + " " if meta else ""
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        tag.decompose()
    for tag in soup.select('[role="dialog"], [class*="modal" i], [class*="Modal"], [class*="cookie" i]'):
        tag.decompose()
    for sel in selectors:
        node = soup.select_one(sel)
        if node and len(node.get_text(strip=True)) > 200:
            return (prefix + clean(node.get_text(" ")))[:20000]
    return (prefix + clean(soup.get_text(" ")))[:20000]

