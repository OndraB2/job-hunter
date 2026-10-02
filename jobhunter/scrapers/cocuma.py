import re
from typing import Iterable

from bs4 import BeautifulSoup

import config
from .base import BaseScraper, clean
from ..models import Job

ID_RX = re.compile(r"/job/[^/]+/(\d+)/")


class CocumaScraper(BaseScraper):
    name = "cocuma"
    label = "Cocuma"
    base = "https://www.cocuma.cz"

    def search(self, query: str) -> Iterable[Job]:
        for page in range(1, config.MAX_PAGES + 1):
            path = "/jobs/" if page == 1 else f"/jobs/page/{page}/"
            html = self.http.get(self.base + path, params={"q": query}).text
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('a.job-thumbnail[href^="/job/"]')
            for card in cards:
                m = ID_RX.search(card["href"])
                if not m:
                    continue
                text = lambda sel: clean(card.select_one(sel).get_text()) if card.select_one(sel) else ""
                yield Job(
                    source=self.name,
                    external_id=m.group(1),
                    title=text(".job-thumbnail-title") or card.get("title", ""),
                    url=self.base + card["href"],
                    company=text(".job-thumbnail-company"),
                    location=text(".job-thumbnail-city"),
                )
            if not cards or not soup.select_one(f'a[href*="/jobs/page/{page + 1}/"]'):
                break
