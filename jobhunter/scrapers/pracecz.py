from typing import Iterable

from bs4 import BeautifulSoup

import config
from .base import BaseScraper, clean
from ..models import Job


class PraceCzScraper(BaseScraper):
    name = "pracecz"
    label = "Prace.cz"
    base = "https://www.prace.cz"

    def search(self, query: str) -> Iterable[Job]:
        for page in range(1, config.MAX_PAGES + 1):
            html = self.http.get(f"{self.base}/nabidky/", params={"q[]": query, "page": page}).text
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('article[id^="advert-"]')
            for card in cards:
                link = card.select_one('a[data-testid="advert-link"]')
                if not link:
                    continue
                # položky mají skrytý popisek "Lokalita:", "Název firmy:", ...
                fields = {}
                for hidden in card.select(".accessibility-hidden"):
                    raw_label = hidden.get_text(" ")
                    label = clean(raw_label).rstrip(":").strip()
                    value = clean(hidden.parent.get_text(" ").replace(raw_label, "", 1))
                    if label and value:
                        fields[label] = value
                href = link["href"].split("?")[0]
                yield Job(
                    source=self.name,
                    external_id=card["id"].removeprefix("advert-"),
                    title=clean(link.get_text()),
                    url=href if href.startswith("http") else self.base + href,
                    company=fields.get("Název firmy", ""),
                    location=fields.get("Lokalita", ""),
                    salary=next((v for k, v in fields.items() if "Mzda" in k or "Plat" in k), ""),
                )
            if not cards or not soup.select_one(f'a[href*="page={page + 1}"]'):
                break
