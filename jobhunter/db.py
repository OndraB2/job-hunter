import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

import config
from .models import Job
from . import workmode

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    company TEXT DEFAULT '',
    location TEXT DEFAULT '',
    salary TEXT DEFAULT '',
    work_mode TEXT DEFAULT '',     -- ",remote,hybrid,"
    description TEXT DEFAULT '',
    posted_at TEXT DEFAULT '',
    tags TEXT DEFAULT '',          -- ",python,django,"
    role TEXT DEFAULT '',
    score INTEGER DEFAULT 0,
    status TEXT DEFAULT '',        -- '', 'starred', 'hidden'
    ai_score INTEGER,              -- 0-100, NULL = nehodnoceno
    ai_verdict TEXT DEFAULT '',    -- 'match', 'maybe', 'no'
    ai_data TEXT DEFAULT '',       -- JSON s detailem hodnocení
    ai_model TEXT DEFAULT '',
    ai_at TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT DEFAULT ''
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        # migrace starší DB: doplnit chybějící sloupce
        cols = {r["name"] for r in c.execute("PRAGMA table_info(jobs)")}
        for name, ddl in [("work_mode", "TEXT DEFAULT ''"), ("ai_score", "INTEGER"),
                          ("ai_verdict", "TEXT DEFAULT ''"), ("ai_data", "TEXT DEFAULT ''"),
                          ("ai_model", "TEXT DEFAULT ''"), ("ai_at", "TEXT")]:
            if name not in cols:
                c.execute(f"ALTER TABLE jobs ADD COLUMN {name} {ddl}")


def known_descriptions(source: str) -> dict[str, str]:
    """external_id -> uložený popis pro všechny známé nabídky zdroje."""
    with connect() as c:
        return dict(c.execute("SELECT external_id, description FROM jobs WHERE source=?", (source,)).fetchall())


def upsert(job: Job) -> bool:
    """Uloží nabídku. Vrací True, pokud je nová."""
    ts = now()
    tags = "," + ",".join(job.tags) + "," if job.tags else ""
    modes = workmode.to_db(job.work_mode)
    with connect() as c:
        cur = c.execute(
            "UPDATE jobs SET title=?, url=?, company=?, location=?, work_mode=?, last_seen=?,"
            " description=CASE WHEN ?<>'' THEN ? ELSE description END,"
            " tags=CASE WHEN ?<>'' THEN ? ELSE tags END,"
            " role=CASE WHEN ?<>'' THEN ? ELSE role END, score=?,"
            " salary=CASE WHEN ?<>'' THEN ? ELSE salary END,"
            # změnil se popis → AI hodnocení je zastaralé (SET vidí ještě starou hodnotu description)
            " ai_at=CASE WHEN ?<>'' AND ?<>description THEN NULL ELSE ai_at END"
            " WHERE source=? AND external_id=?",
            (job.title, job.url, job.company, job.location, modes, ts,
             job.description, job.description, tags, tags, job.role, job.role, job.score,
             job.salary, job.salary,
             job.description, job.description,
             job.source, job.external_id),
        )
        if cur.rowcount:
            return False
        c.execute(
            "INSERT INTO jobs (source, external_id, title, url, company, location, salary, work_mode,"
            " description, posted_at, tags, role, score, first_seen, last_seen)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (job.source, job.external_id, job.title, job.url, job.company, job.location, job.salary,
             modes, job.description, job.posted_at, tags, job.role, job.score, ts, ts),
        )
        return True


def rescore(analyze) -> int:
    """Přepočítá tags/role/score všech nabídek z uloženého popisu (po změně configu)."""
    with connect() as c:
        rows = c.execute("SELECT id, source, external_id, title, url, description FROM jobs").fetchall()
        for r in rows:
            job = analyze(Job(source=r["source"], external_id=r["external_id"], title=r["title"],
                              url=r["url"], description=r["description"]))
            tags = "," + ",".join(job.tags) + "," if job.tags else ""
            c.execute("UPDATE jobs SET tags=?, role=?, score=? WHERE id=?", (tags, job.role, job.score, r["id"]))
    return len(rows)


def active_jobs(source: str, days: int = 14) -> list[sqlite3.Row]:
    """Nabídky zdroje viděné v posledních `days` dnech (pro znovustažení detailu)."""
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    with connect() as c:
        return c.execute("SELECT external_id, title, url, company, location, salary, work_mode FROM jobs"
                         " WHERE source=? AND last_seen >= ?", (source, since)).fetchall()


def jobs_for_ai(min_score: int, limit: int, redo: bool = False) -> list[sqlite3.Row]:
    """Nabídky k AI hodnocení – nejrelevantnější (podle regexu) první."""
    where = "score >= ?" + ("" if redo else " AND ai_at IS NULL")
    with connect() as c:
        return c.execute(
            f"SELECT id, title, company, location, salary, work_mode, description FROM jobs"
            f" WHERE {where} ORDER BY score DESC, first_seen DESC LIMIT ?", (min_score, limit)).fetchall()


def save_ai(job_id: int, score: int, verdict: str, data: str, model: str) -> None:
    with connect() as c:
        c.execute("UPDATE jobs SET ai_score=?, ai_verdict=?, ai_data=?, ai_model=?, ai_at=? WHERE id=?",
                  (score, verdict, data, model, now(), job_id))


def set_status(job_id: int, status: str) -> None:
    with connect() as c:
        c.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))


def query(tech: str = "", source: str = "", role: str = "", q: str = "", days: int = 0,
          mode: str = "", ai: str = "", status: str = "", active_days: int = 14, sort: str = "new",
          min_score: int = config.MIN_SCORE) -> list[sqlite3.Row]:
    where, args = ["score >= ?"], [max(min_score, 1)]
    if tech:
        where.append("tags LIKE ?"); args.append(f"%,{tech},%")
    if source:
        where.append("source=?"); args.append(source)
    if role:
        where.append("role=?"); args.append(role)
    if q:
        where.append("(title LIKE ? OR company LIKE ? OR location LIKE ? OR description LIKE ?)")
        args += [f"%{q}%"] * 4
    if days:
        where.append("first_seen >= ?")
        args.append((datetime.now() - timedelta(days=days)).isoformat(timespec="seconds"))
    if active_days:
        where.append("last_seen >= ?")
        args.append((datetime.now() - timedelta(days=active_days)).isoformat(timespec="seconds"))
    if mode == "unknown":
        where.append("work_mode=''")
    elif mode == "remote_hybrid":
        where.append("(work_mode LIKE '%,remote,%' OR work_mode LIKE '%,hybrid,%')")
    elif mode in workmode.MODES:
        where.append("work_mode LIKE ?"); args.append(f"%,{mode},%")
    if ai == "match":
        where.append("ai_verdict='match'")
    elif ai == "maybe":
        where.append("ai_verdict IN ('match', 'maybe')")
    elif ai == "no":
        where.append("ai_verdict='no'")
    elif ai == "pending":
        where.append("ai_at IS NULL")
    if status == "hidden":
        where.append("status='hidden'")
    elif status == "starred":
        where.append("status='starred'")
    else:
        where.append("status<>'hidden'")
    order = {"new": "first_seen DESC, score DESC", "score": "score DESC, first_seen DESC",
             "company": "company COLLATE NOCASE, title",
             "ai": "ai_score IS NULL, ai_score DESC, score DESC"}.get(sort, "first_seen DESC")
    sql = (f"SELECT id, source, title, url, company, location, salary, work_mode, tags, role, score,"
           f" ai_score, ai_verdict, ai_data, status, first_seen, last_seen FROM jobs WHERE {' AND '.join(where)} ORDER BY {order}")
    with connect() as c:
        return c.execute(sql, args).fetchall()


def stats() -> dict:
    with connect() as c:
        by_source = dict(c.execute("SELECT source, COUNT(*) FROM jobs GROUP BY source").fetchall())
        last_run = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    return {"by_source": by_source, "total": sum(by_source.values()), "last_run": last_run}


def start_run() -> int:
    with connect() as c:
        return c.execute("INSERT INTO runs (started_at) VALUES (?)", (now(),)).lastrowid


def finish_run(run_id: int, summary: str) -> None:
    with connect() as c:
        c.execute("UPDATE runs SET finished_at=?, summary=? WHERE id=?", (now(), summary, run_id))
