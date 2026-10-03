import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import config
from . import ai, db, workmode
from .http import Http
from .matcher import analyze
from .models import Job
from .scrapers import SCRAPERS

log = logging.getLogger(__name__)

_lock = threading.Lock()
MIN_DESCRIPTION = 200  # kratší uložený popis = detail se dřív nepodařilo stáhnout
state = {"running": False, "message": ""}


def _scrape_source(name: str, queries: list[str], report: Callable[[str], None]) -> dict:
    scraper = SCRAPERS[name](Http())
    found: dict[str, Job] = {}
    for q in queries:
        try:
            for job in scraper.search(q):
                found.setdefault(job.external_id, job)
        except Exception as e:  # jeden rozbitý dotaz nesmí shodit celý běh
            log.warning("%s: dotaz %r selhal: %s", name, q, e)
        report(f"{scraper.label}: '{q}' → celkem {len(found)} nabídek")

    known = db.known_descriptions(name)
    new_jobs = [j for jid, j in found.items() if jid not in known]
    # detail stahujeme u nových nabídek a u známých, kterým se popis dřív nepodařilo získat
    to_fetch = new_jobs + [j for jid, j in found.items()
                           if jid in known and len(known[jid]) < MIN_DESCRIPTION]
    for jid in found.keys() & known.keys():  # ostatní známé: přepočet z uloženého popisu
        if len(known[jid]) >= MIN_DESCRIPTION:
            job = found[jid]
            job.description = known[jid]
            db.upsert(analyze(job, scraper.onsite_default))

    def detail(job: Job) -> Job:
        if config.FETCH_DETAILS:
            try:
                scraper.fetch_detail(job)
            except Exception as e:
                log.info("%s: detail %s selhal: %s", name, job.url, e)
        return analyze(job, scraper.onsite_default)

    report(f"{scraper.label}: stahuji detail {len(to_fetch)} nabídek ({len(new_jobs)} nových)…")
    with ThreadPoolExecutor(config.DETAIL_WORKERS) as pool:
        analyzed = list(pool.map(detail, to_fetch))
    relevant = 0
    for job in analyzed:
        if db.upsert(job):
            relevant += job.score > 0
    return {"found": len(found), "new": len(new_jobs), "new_relevant": relevant}


def refetch_details(sources: list[str] | None = None, report: Callable[[str], None] = print) -> dict:
    """Znovu stáhne detail aktivních nabídek (např. po opravě scraperu). Změněné popisy
    se přepočítají a AI je při dalším hodnocení ohodnotí znovu."""
    db.init()
    results = {}
    for name in sources or list(SCRAPERS):
        scraper = SCRAPERS[name](Http())
        jobs = [Job(source=name, external_id=r["external_id"], title=r["title"], url=r["url"],
                    company=r["company"], location=r["location"], salary=r["salary"],
                    work_mode=workmode.from_db(r["work_mode"])) for r in db.active_jobs(name)]
        report(f"{scraper.label}: znovu stahuji detail {len(jobs)} nabídek…")

        def detail(job: Job) -> Job | None:
            try:
                scraper.fetch_detail(job)
            except Exception as e:
                log.info("%s: detail %s selhal: %s", name, job.url, e)
                return None
            return analyze(job, scraper.onsite_default)

        with ThreadPoolExecutor(config.DETAIL_WORKERS) as pool:
            done = [j for j in pool.map(detail, jobs) if j and j.description]
        for job in done:
            db.upsert(job)
        results[name] = {"refetched": len(done), "failed": len(jobs) - len(done)}
        report(f"{scraper.label}: {results[name]}")
    return results


def run(sources: list[str] | None = None, queries: list[str] | None = None,
        report: Callable[[str], None] = print) -> dict:
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Scraping už běží")
    try:
        state["running"] = True
        db.init()
        run_id = db.start_run()
        results = {}

        def rep(msg):
            state["message"] = msg
            report(msg)

        for name in sources or list(SCRAPERS):
            try:
                results[name] = _scrape_source(name, queries or config.SEARCH_QUERIES, rep)
            except Exception as e:
                log.exception("Zdroj %s selhal", name)
                results[name] = {"error": str(e)}
            rep(f"{name}: {results[name]}")
        summary = "; ".join(
            f"{k}: {v['new_relevant']} nových relevantních / {v['found']} nalezeno" if "error" not in v
            else f"{k}: CHYBA {v['error']}" for k, v in results.items())
        if ai.enabled():
            try:
                stats = ai.assess_pending(report=rep)
                results["ai"] = stats
                summary += f"; AI ohodnoceno {stats['assessed']}"
            except Exception as e:
                log.exception("AI hodnocení selhalo")
                results["ai"] = {"error": str(e)}
                summary += f"; AI CHYBA {e}"
        db.finish_run(run_id, summary)
        state["message"] = summary
        return results
    finally:
        state["running"] = False
        _lock.release()


def run_in_background() -> bool:
    if state["running"]:
        return False
    threading.Thread(target=run, kwargs={"report": lambda m: log.info(m)}, daemon=True).start()
    return True
