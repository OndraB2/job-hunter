from typing import Iterable

import config
from .base import BaseScraper, html_to_text
from ..models import Job

API = "https://back.startupjobs.cz"
HEADERS = {"Accept": "application/ld+json", "Content-Type": "application/ld+json"}


def _cs(value) -> str:
    if isinstance(value, dict):
        return value.get("cs") or value.get("en") or next(iter(value.values()), "")
    return value or ""


def _salary(s: dict | None) -> str:
    if not s:
        return ""
    # API vrací částky v haléřích
    lo, hi = (s.get("min") or 0) // 100, (s.get("max") or 0) // 100
    rng = f"{lo:,} – {hi:,}" if lo and hi and lo != hi else f"{lo or hi:,}"
    period = {"month": "měs.", "hour": "hod.", "year": "rok", "day": "den"}.get(s.get("period"), s.get("period", ""))
    return f"{rng} {s.get('currency', '')}/{period}".replace(",", " ")


class StartupJobsScraper(BaseScraper):
    name = "startupjobs"
    label = "StartupJobs.cz"

    def search(self, query: str) -> Iterable[Job]:
        for page in range(1, config.MAX_PAGES + 1):
            data = self.http.post(f"{API}/api/search-offers?page={page}", json={"query": query},
                                  headers=HEADERS).json()
            for o in data.get("member", []):
                slug = _cs(o.get("slug"))
                locations = ", ".join(dict.fromkeys(_cs(l.get("place")) or _cs(l.get("name"))
                                                    for l in o.get("locations") or []))
                prefs = o.get("locationPreferences") or []
                yield Job(
                    source=self.name,
                    external_id=str(o["id"]),
                    title=_cs(o.get("name")),
                    url=f"https://www.startupjobs.cz/nabidka/{o['id']}/{slug}",
                    company=(o.get("company") or {}).get("name", ""),
                    location=locations or ("Remote" if "remote" in prefs else ""),
                    salary=_salary(o.get("salary")),
                    work_mode=[m for m in ("remote", "hybrid", "onsite") if m in prefs],
                )
            if not (data.get("view") or {}).get("next"):
                break

    def fetch_detail(self, job: Job) -> Job:
        d = self.http.get(f"{API}/api/offers/{job.external_id}", headers={"Accept": "application/ld+json"}).json()
        job.description = html_to_text(_cs(d.get("description")), ("body",))
        job.skills = [_cs((s.get("skill") or {}).get("name")) for s in d.get("requiredSkills") or []]
        field = _cs((d.get("field") or {}).get("name"))
        if field:
            job.skills.append(field)
        job.description += " | Skills: " + ", ".join(job.skills)  # ať jde přepočítat skóre z DB
        job.posted_at = d.get("publishedAt") or ""
        return job
