import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

import config
from .models import Job
from . import pipeline, workmode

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
-- Tracker oslovených nabídek. job_id je NULL u ručně přidaných (LinkedIn, doporučení…);
-- firma/pozice/url se kopírují z jobs při založení, aby záznam dával smysl i sám o sobě.
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    job_id INTEGER UNIQUE,         -- SQLite dovolí víc NULL → ručních záznamů může být kolik chce
    company TEXT DEFAULT '',
    title TEXT DEFAULT '',
    url TEXT DEFAULT '',
    source TEXT DEFAULT '',        -- portál z jobs, nebo 'manual'
    stage TEXT NOT NULL DEFAULT 'applied',
    channel TEXT DEFAULT '',       -- jak jsem oslovil (portal/email/linkedin/referral/other)
    contacted_at TEXT NOT NULL,    -- YYYY-MM-DD
    replied_at TEXT,               -- první odpověď firmy, doplní se při přechodu do fáze
    next_step_at TEXT,             -- domluvený další krok (pohovor, follow-up)
    notes TEXT DEFAULT '',
    cover_letter TEXT DEFAULT '',   -- motivační dopis, který jsem poslal
    -- platové ohodnocení, které jsem firmě řekl; u jediné částky zůstane asked_max NULL
    asked_min INTEGER,
    asked_max INTEGER,
    asked_ico INTEGER DEFAULT 0,   -- řekl jsem to jako sazbu na IČO
    asked_hpp INTEGER DEFAULT 0,   -- …a/nebo jako hrubou mzdu na HPP
    asked_unit TEXT DEFAULT '',    -- za co ta částka je: 'month', 'hour', 'md'
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_events (
    id INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL,
    at TEXT NOT NULL,              -- YYYY-MM-DD, kdy se to stalo
    stage TEXT DEFAULT '',         -- fáze, do které se přešlo ('' = jen poznámka)
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_events ON app_events(application_id);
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


# Sloupce přidané až po prvním vydání. CREATE TABLE je v SCHEMA, tohle dohání existující DB.
MIGRATIONS = {
    "jobs": [("work_mode", "TEXT DEFAULT ''"), ("ai_score", "INTEGER"),
             ("ai_verdict", "TEXT DEFAULT ''"), ("ai_data", "TEXT DEFAULT ''"),
             ("ai_model", "TEXT DEFAULT ''"), ("ai_at", "TEXT")],
    "applications": [("cover_letter", "TEXT DEFAULT ''"), ("asked_min", "INTEGER"),
                     ("asked_max", "INTEGER"), ("asked_ico", "INTEGER DEFAULT 0"),
                     ("asked_hpp", "INTEGER DEFAULT 0"), ("asked_unit", "TEXT DEFAULT ''")],
}


def init() -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        for table, columns in MIGRATIONS.items():
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for name, ddl in columns:
                if name not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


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


def job(job_id: int) -> sqlite3.Row | None:
    """Celá nabídka včetně popisu (seznam popis nenačítá, byl by zbytečně velký)."""
    with connect() as c:
        return c.execute(
            "SELECT j.*, a.id AS app_id, a.stage AS app_stage, a.asked_min, a.asked_max,"
            " a.asked_ico, a.asked_hpp, a.asked_unit FROM jobs j"
            " LEFT JOIN applications a ON a.job_id = j.id WHERE j.id=?", (job_id,)).fetchone()


def same_ad_elsewhere(job_id: int) -> list[sqlite3.Row]:
    """Stejná nabídka (název + firma) na jiných portálech."""
    with connect() as c:
        return c.execute(
            "SELECT source, url FROM jobs WHERE id<>? AND id IN ("
            "  SELECT o.id FROM jobs o, jobs j WHERE j.id=? AND o.id<>j.id"
            "   AND o.title=j.title COLLATE NOCASE AND o.company=j.company COLLATE NOCASE)"
            " ORDER BY source", (job_id, job_id)).fetchall()


def set_status(job_id: int, status: str) -> None:
    with connect() as c:
        c.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))


def query(tech: str = "", source: str = "", role: str = "", q: str = "", days: int = 0,
          mode: str = "", ai: str = "", status: str = "", active_days: int = 14, sort: str = "new",
          contact: str = "", min_score: int = config.MIN_SCORE) -> list[sqlite3.Row]:
    # sloupce se kvalifikují (j./a.): applications mají taky source, title, company, url
    # Regexový práh nesmí přebít AI. Při filtru podle AI rozhoduje AI sama; bez něj se
    # pod práh pustí aspoň nabídky, které AI doporučila. Score 0 (ani zmínka o hlavní
    # technologii) ven nepustíme nikdy – takové nabídky se AI ani neposílají.
    if ai:
        where, args = ["j.score >= 1"], []
    else:
        where, args = ["(j.score >= ? OR j.ai_verdict IN ('match', 'maybe'))"], [max(min_score, 1)]
    if tech:
        where.append("j.tags LIKE ?"); args.append(f"%,{tech},%")
    if source:
        where.append("j.source=?"); args.append(source)
    if role:
        where.append("j.role=?"); args.append(role)
    if q:
        where.append("(j.title LIKE ? OR j.company LIKE ? OR j.location LIKE ? OR j.description LIKE ?)")
        args += [f"%{q}%"] * 4
    if days:
        where.append("j.first_seen >= ?")
        args.append((datetime.now() - timedelta(days=days)).isoformat(timespec="seconds"))
    if active_days:
        where.append("j.last_seen >= ?")
        args.append((datetime.now() - timedelta(days=active_days)).isoformat(timespec="seconds"))
    if mode == "unknown":
        where.append("j.work_mode=''")
    elif mode == "remote_hybrid":
        where.append("(j.work_mode LIKE '%,remote,%' OR j.work_mode LIKE '%,hybrid,%')")
    elif mode in workmode.MODES:
        where.append("j.work_mode LIKE ?"); args.append(f"%,{mode},%")
    if ai == "match":
        where.append("j.ai_verdict='match'")
    elif ai == "maybe":
        where.append("j.ai_verdict IN ('match', 'maybe')")
    elif ai == "no":
        where.append("j.ai_verdict='no'")
    elif ai == "pending":
        where.append("j.ai_at IS NULL")
    if status == "hidden":
        where.append("j.status='hidden'")
    elif status == "starred":
        where.append("j.status='starred'")
    else:
        where.append("j.status<>'hidden'")
    if contact == "none":
        where.append("a.id IS NULL")
    elif contact == "any":
        where.append("a.id IS NOT NULL")
    elif contact == "open":
        where.append(f"a.stage IN ({','.join('?' * len(pipeline.STAGES))})"); args += list(pipeline.STAGES)
    elif contact in pipeline.ALL_STAGES:
        where.append("a.stage=?"); args.append(contact)
    order = {"new": "j.first_seen DESC, j.score DESC", "score": "j.score DESC, j.first_seen DESC",
             "company": "j.company COLLATE NOCASE, j.title",
             "ai": "j.ai_score IS NULL, j.ai_score DESC, j.score DESC"}.get(sort, "j.first_seen DESC")
    sql = (f"SELECT j.id, j.source, j.title, j.url, j.company, j.location, j.salary, j.work_mode,"
           f" j.tags, j.role, j.score, j.ai_score, j.ai_verdict, j.ai_data, j.status,"
           f" j.first_seen, j.last_seen, a.id AS app_id, a.stage AS app_stage,"
           f" a.asked_min, a.asked_max, a.asked_ico, a.asked_hpp, a.asked_unit"
           f" FROM jobs j LEFT JOIN applications a ON a.job_id = j.id"
           f" WHERE {' AND '.join(where)} ORDER BY {order}")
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


# --- tracker oslovených nabídek -------------------------------------------------

APP_FIELDS = ("id", "job_id", "company", "title", "url", "source", "stage", "channel",
              "contacted_at", "replied_at", "next_step_at", "notes", "cover_letter",
              "asked_min", "asked_max", "asked_ico", "asked_hpp", "asked_unit",
              "created_at", "updated_at")
APP_COLS = ", ".join(APP_FIELDS)


def application(app_id: int) -> sqlite3.Row | None:
    with connect() as c:
        return c.execute(f"SELECT {APP_COLS} FROM applications WHERE id=?", (app_id,)).fetchone()


def application_for_job(job_id: int) -> sqlite3.Row | None:
    with connect() as c:
        return c.execute(f"SELECT {APP_COLS} FROM applications WHERE job_id=?", (job_id,)).fetchone()


def applications(stage: str = "", q: str = "") -> list[dict]:
    """Záznamy trackeru i s historií fází (`reached` = nejdál dosažená fáze)."""
    where, args = ["1=1"], []
    if stage == "open":
        where.append(f"a.stage IN ({','.join('?' * len(pipeline.STAGES))})"); args += list(pipeline.STAGES)
    elif stage == "closed":
        where.append(f"a.stage IN ({','.join('?' * len(pipeline.OUTCOMES))})"); args += list(pipeline.OUTCOMES)
    elif stage in pipeline.ALL_STAGES:
        where.append("a.stage=?"); args.append(stage)
    if q:
        where.append("(a.company LIKE ? OR a.title LIKE ? OR a.notes LIKE ?)")
        args += [f"%{q}%"] * 3
    cols = ", ".join(f"a.{f}" for f in APP_FIELDS)
    sql = (f"SELECT {cols},"
           f" (SELECT GROUP_CONCAT(DISTINCT e.stage) FROM app_events e"
           f"  WHERE e.application_id = a.id) AS history,"
           f" j.ai_score, j.ai_verdict, j.location, j.work_mode"
           f" FROM applications a LEFT JOIN jobs j ON j.id = a.job_id"
           f" WHERE {' AND '.join(where)}"
           f" ORDER BY a.next_step_at IS NULL, a.next_step_at, a.contacted_at DESC, a.id DESC")
    with connect() as c:
        rows = c.execute(sql, args).fetchall()
    return [with_progress(r) for r in rows]


def with_progress(row: sqlite3.Row) -> dict:
    """Doplní dict o odvozené údaje: nejdál dosažená fáze, stáří, čekací doba."""
    d = dict(row)
    history = [s for s in (d.pop("history", None) or "").split(",") if s]
    d["reached"] = pipeline.reached_rank(d["stage"], history)
    d["open"] = pipeline.is_open(d["stage"])
    d["days_waiting"] = pipeline.days_since(d["contacted_at"])
    d["reply_days"] = pipeline.days_between(d["contacted_at"], d["replied_at"])
    d["asked"] = pipeline.salary_text(d["asked_min"], d["asked_max"], d["asked_ico"],
                                      d["asked_hpp"], d["asked_unit"])
    return d


def application_events(app_id: int) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT id, at, stage, note, created_at FROM app_events"
                         " WHERE application_id=? ORDER BY at, id", (app_id,)).fetchall()


def create_application(job_id: int | None = None, company: str = "", title: str = "", url: str = "",
                       source: str = "", channel: str = "", contacted_at: str = "",
                       stage: str = "applied", note: str = "") -> int:
    """Založí záznam trackeru. U job_id se firma/pozice/url doplní z nabídky."""
    ts, day = now(), contacted_at or pipeline.today()
    with connect() as c:
        if job_id:
            existing = c.execute("SELECT id FROM applications WHERE job_id=?", (job_id,)).fetchone()
            if existing:
                return existing["id"]
            j = c.execute("SELECT title, company, url, source FROM jobs WHERE id=?", (job_id,)).fetchone()
            if j:
                title, company = title or j["title"], company or j["company"]
                url, source = url or j["url"], source or j["source"]
        app_id = c.execute(
            "INSERT INTO applications (job_id, company, title, url, source, stage, channel,"
            " contacted_at, replied_at, notes, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,'',?,?)",
            (job_id, company, title, url, source or "manual", stage, channel, day,
             day if pipeline.RANK.get(stage, 0) >= pipeline.REPLIED_RANK else None, ts, ts),
        ).lastrowid
        c.execute("INSERT INTO app_events (application_id, at, stage, note, created_at)"
                  " VALUES (?,?,?,?,?)", (app_id, day, stage, note, ts))
    return app_id


def set_stage(app_id: int, stage: str, at: str = "", note: str = "") -> None:
    """Posune záznam do fáze a zapíše to do historie. První odpověď firmy se datuje sama."""
    ts, day = now(), at or pipeline.today()
    with connect() as c:
        row = c.execute("SELECT replied_at FROM applications WHERE id=?", (app_id,)).fetchone()
        if row is None:
            return
        replied = row["replied_at"]
        if not replied and pipeline.RANK.get(stage, 0) >= pipeline.REPLIED_RANK:
            replied = day
        c.execute("UPDATE applications SET stage=?, replied_at=?, updated_at=? WHERE id=?",
                  (stage, replied, ts, app_id))
        c.execute("INSERT INTO app_events (application_id, at, stage, note, created_at)"
                  " VALUES (?,?,?,?,?)", (app_id, day, stage, note, ts))


def add_event(app_id: int, note: str, at: str = "") -> None:
    """Poznámka do historie bez změny fáze."""
    with connect() as c:
        c.execute("INSERT INTO app_events (application_id, at, stage, note, created_at)"
                  " VALUES (?,?,'',?,?)", (app_id, at or pipeline.today(), note, now()))


def update_application(app_id: int, **fields) -> None:
    allowed = {"company", "title", "url", "channel", "contacted_at", "replied_at",
               "next_step_at", "notes", "cover_letter",
               "asked_min", "asked_max", "asked_ico", "asked_hpp", "asked_unit"}
    data = {k: v for k, v in fields.items() if k in allowed}
    if not data:
        return
    sets = ", ".join(f"{k}=?" for k in data)
    with connect() as c:
        c.execute(f"UPDATE applications SET {sets}, updated_at=? WHERE id=?",
                  (*data.values(), now(), app_id))


def delete_application(app_id: int) -> None:
    with connect() as c:
        c.execute("DELETE FROM app_events WHERE application_id=?", (app_id,))
        c.execute("DELETE FROM applications WHERE id=?", (app_id,))


def pipeline_summary(apps: list[dict] | None = None) -> dict:
    """Statistika trychtýře. `apps` lze předat, pokud je pohled už načetl."""
    return pipeline.summarize(applications() if apps is None else apps)
