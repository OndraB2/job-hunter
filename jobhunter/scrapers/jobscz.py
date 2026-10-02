from typing import Iterable

from bs4 import BeautifulSoup

import config
from .base import BaseScraper, clean, html_to_text
from ..models import Job
from ..workmode import detect


class JobsCzScraper(BaseScraper):
    name = "jobscz"
    label = "Jobs.cz"
    base = "https://www.jobs.cz"
    onsite_default = True  # štítek "práce z domova" je strukturované pole inzerátu

    def search(self, query: str) -> Iterable[Job]:
        for page in range(1, config.MAX_PAGES + 1):
            html = self.http.get(f"{self.base}/prace/", params={"q[]": query, "page": page}).text
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select("article.SearchResultCard")
            for card in cards:
                link = card.select_one("a.SearchResultCard__titleLink")
                if not link:
                    continue
                items = [clean(li.get_text(" ")) for li in card.select(".SearchResultCard__footerItem")]
                loc = card.select_one('[data-test="serp-locality"]')
                tags = [clean(t.get_text(" ")) for t in card.select(".Tag")]
                salary = next((t for t in tags if "Kč" in t or "€" in t), "")
                url = link["href"].split("?")[0]
                yield Job(
                    source=self.name,
                    external_id=link.get("data-jobad-id") or url,
                    title=clean(link.get_text()),
                    url=url if url.startswith("http") else self.base + url,
                    company=items[0] if items else "",
                    location=clean(loc.get_text(" ")) if loc else (items[1] if len(items) > 1 else ""),
                    salary=salary,
                    work_mode=detect(" ".join(tags)),  # "Práce převážně z domova", "Možnost občasné…"
                )
            if not cards or not soup.select_one(f'a[href*="page={page + 1}"]'):
                break

    def fetch_detail(self, job: Job) -> Job:
        # detail je buď standardní jobs.cz stránka, nebo vlastní kariérní web firmy (*.jobs.cz)
        html = self.http.get(job.url).text
        job.description = html_to_text(html, ('[data-test="jd-body-richtext"]', "main", "article",
                                              '[class*="content" i]', "body"))
        return job
