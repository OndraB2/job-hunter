#!/usr/bin/env python
"""Lokální web: python app.py → http://127.0.0.1:5000"""
import json
import logging
from datetime import date

from flask import Flask, g, jsonify, redirect, render_template, request, url_for

import config
from jobhunter import ai, db, pipeline, runner, workmode
from jobhunter.scrapers import SCRAPERS

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = Flask(__name__)
db.init()

TECHS = list(config.PRIMARY_TECH) + list(config.SECONDARY_TECH)
ROLES = [name for name, _ in config.ROLE_PATTERNS] + ["other"]
SOURCE_LABELS = {k: v.label for k, v in SCRAPERS.items()}


app.jinja_env.filters["dny"] = pipeline.dny


@app.context_processor
def nav_counts():
    """Čísla v navigaci. Pohled si může souhrn spočítat dřív a uložit do `g` (ať se nepočítá dvakrát)."""
    if "tracked" not in g:
        g.tracked = db.pipeline_summary()
    return {"tracked": g.tracked}


def _int(name: str, default: int) -> int:
    try:
        return int(request.args.get(name, default))
    except ValueError:
        return default


def _choice(value: str | None, allowed, default: str = "") -> str:
    """Hodnota z formuláře jen pokud je mezi povolenými (jinak default)."""
    return value if value in allowed else default


def _day(value: str | None, allow_empty: bool = False) -> str:
    """Datum z <input type=date>; prázdné = dnešek (nebo prázdno, pokud se smí mazat)."""
    value = (value or "").strip()
    if not value:
        return "" if allow_empty else pipeline.today()
    try:
        date.fromisoformat(value)
    except ValueError:
        return "" if allow_empty else pipeline.today()
    return value


def _asked(form) -> dict:
    """Platové ohodnocení z formuláře. Prázdné dict, pokud ho formulář vůbec neposlal –
    nezaškrtnutý checkbox se neposílá, takže se formulář hlásí skrytým polem `asked`."""
    if "asked" not in form:
        return {}
    low, high = pipeline.normalize_range(pipeline.parse_amount(form.get("asked_min")),
                                         pipeline.parse_amount(form.get("asked_max")))
    return {"asked_min": low, "asked_max": high,
            "asked_ico": 1 if form.get("asked_ico") else 0,
            "asked_hpp": 1 if form.get("asked_hpp") else 0,
            "asked_unit": _choice(form.get("asked_unit"), pipeline.UNITS)}


def asked_text(row) -> str:
    """Co jsem u nabídky řekl, jednou větou (prázdné, pokud nic nebo není v trackeru)."""
    return pipeline.salary_text(row["asked_min"], row["asked_max"], row["asked_ico"],
                                row["asked_hpp"], row["asked_unit"])


def merge_duplicates(rows) -> list[dict]:
    """Stejná nabídka na více portálech (title+firma) → jeden řádek s odkazy na všechny zdroje."""
    merged: dict[tuple, dict] = {}
    for r in rows:
        key = (r["title"].casefold().strip(), r["company"].casefold().strip())
        if key not in merged:
            merged[key] = {**dict(r), "also": [], "modes": workmode.from_db(r["work_mode"]),
                           "ai": json.loads(r["ai_data"]) if r["ai_data"] else None,
                           "asked": asked_text(r)}
        else:
            merged[key]["also"].append({"source": r["source"], "url": r["url"]})
            merged[key]["modes"] = workmode.merge(merged[key]["modes"], workmode.from_db(r["work_mode"]))
            # tracker visí na konkrétním id; po sloučení ho vezmi z toho řádku, kde je
            if r["app_id"] and not merged[key]["app_id"]:
                merged[key].update(id=r["id"], app_id=r["app_id"], app_stage=r["app_stage"],
                                   asked=asked_text(r))
    return list(merged.values())


@app.get("/")
def index():
    f = {
        "tech": request.args.get("tech", ""),
        "source": request.args.get("source", ""),
        "role": request.args.get("role", ""),
        "q": request.args.get("q", "").strip(),
        "days": _int("days", 0),
        "mode": request.args.get("mode", ""),
        "ai": request.args.get("ai", ""),
        "status": request.args.get("status", ""),
        "contact": request.args.get("contact", ""),
        "sort": request.args.get("sort", "new"),
        "weak": request.args.get("weak") == "1",
    }
    rows = db.query(tech=f["tech"], source=f["source"], role=f["role"], q=f["q"], days=f["days"],
                    mode=f["mode"], ai=f["ai"], status=f["status"], sort=f["sort"],
                    contact=f["contact"],
                    # pod práh pustí db.query i to, co doporučila AI
                    min_score=1 if f["weak"] else config.MIN_SCORE)
    jobs = merge_duplicates(rows)
    return render_template("index.html", jobs=jobs, f=f, techs=TECHS, roles=ROLES,
                           sources=SOURCE_LABELS, stats=db.stats(), state=runner.state,
                           primary=set(config.PRIMARY_TECH), mode_labels=workmode.LABELS,
                           min_score=config.MIN_SCORE,
                           ai_enabled=ai.enabled(), pipe=pipeline)


@app.post("/scrape")
def scrape():
    runner.run_in_background()
    return redirect(request.referrer or url_for("index"))


@app.get("/scrape/status")
def scrape_status():
    return jsonify(runner.state)


@app.post("/jobs/<int:job_id>/status")
def job_status(job_id: int):
    status = request.form.get("status", "")
    if status in ("", "starred", "hidden"):
        db.set_status(job_id, status)
    return ("", 204) if request.headers.get("X-Requested-With") else redirect(request.referrer or "/")


# --- tracker oslovených nabídek -------------------------------------------------

@app.get("/tracker")
def tracker():
    f = {"stage": request.args.get("stage", ""), "q": request.args.get("q", "").strip()}
    all_apps = db.applications()
    g.tracked = db.pipeline_summary(all_apps)  # souhrn i pro odznak v navigaci
    open_apps = [a for a in all_apps if a["open"]]
    return render_template(
        "tracker.html", f=f, pipe=pipeline, sources=SOURCE_LABELS, today=pipeline.today(),
        apps=db.applications(stage=f["stage"], q=f["q"]) if f["stage"] or f["q"] else all_apps,
        # follow-up: řízení běží, firma mlčí déle než FOLLOWUP_DAYS
        followup=[a for a in open_apps if a["reached"] < pipeline.REPLIED_RANK
                  and (a["days_waiting"] or 0) >= pipeline.FOLLOWUP_DAYS],
        upcoming=sorted([a for a in open_apps if a["next_step_at"]], key=lambda a: a["next_step_at"]),
    )


@app.post("/tracker/new")
def tracker_new():
    company = request.form.get("company", "").strip()
    title = request.form.get("title", "").strip()
    if not (company or title):
        return redirect(url_for("tracker"))
    app_id = db.create_application(
        company=company, title=title, url=request.form.get("url", "").strip(),
        channel=_choice(request.form.get("channel"), pipeline.CHANNELS),
        contacted_at=_day(request.form.get("contacted_at")),
        stage=_choice(request.form.get("stage"), pipeline.ALL_STAGES, "applied"),
        note=request.form.get("note", "").strip())
    db.update_application(app_id, **_asked(request.form))
    return redirect(url_for("application_detail", app_id=app_id))


@app.get("/jobs/<int:job_id>")
def job_detail(job_id: int):
    row = db.job(job_id)
    if row is None:
        return redirect(url_for("index"))
    j = dict(row)
    j["modes"] = workmode.from_db(j["work_mode"])
    j["ai"] = json.loads(j["ai_data"]) if j["ai_data"] else None
    j["asked"] = asked_text(j)
    return render_template("job.html", j=j, pipe=pipeline, sources=SOURCE_LABELS,
                           mode_labels=workmode.LABELS, primary=set(config.PRIMARY_TECH),
                           also=db.same_ad_elsewhere(job_id))


@app.post("/jobs/<int:job_id>/track")
def track_job(job_id: int):
    """Tlačítko ✉ u nabídky: označit jako oslovenou."""
    app_id = db.create_application(job_id=job_id, channel="portal")
    if request.headers.get("X-Requested-With"):
        return jsonify({"id": app_id, "url": url_for("application_detail", app_id=app_id)})
    return redirect(url_for("application_detail", app_id=app_id))


@app.get("/tracker/<int:app_id>")
def application_detail(app_id: int):
    row = db.application(app_id)
    if row is None:
        return redirect(url_for("tracker"))
    return render_template("application.html", a=db.with_progress(row), pipe=pipeline,
                           events=db.application_events(app_id), sources=SOURCE_LABELS,
                           today=pipeline.today())


@app.post("/tracker/<int:app_id>/stage")
def application_stage(app_id: int):
    stage = _choice(request.form.get("stage"), pipeline.ALL_STAGES)
    if stage:
        db.set_stage(app_id, stage, at=_day(request.form.get("at")),
                     note=request.form.get("note", "").strip())
    return redirect(request.referrer or url_for("application_detail", app_id=app_id))


@app.post("/tracker/<int:app_id>/note")
def application_note(app_id: int):
    note = request.form.get("note", "").strip()
    if note:
        db.add_event(app_id, note, at=_day(request.form.get("at")))
    return redirect(url_for("application_detail", app_id=app_id))


@app.post("/tracker/<int:app_id>/edit")
def application_edit(app_id: int):
    """Uloží jen pole, která formulář poslal – stránka má víc samostatných formulářů."""
    data = {k: request.form[k].strip() for k in ("company", "title", "url", "notes", "cover_letter")
            if k in request.form}
    if "channel" in request.form:
        data["channel"] = _choice(request.form.get("channel"), pipeline.CHANNELS)
    if "contacted_at" in request.form:
        data["contacted_at"] = _day(request.form.get("contacted_at"))
    if "next_step_at" in request.form:
        data["next_step_at"] = _day(request.form.get("next_step_at"), allow_empty=True)
    data.update(_asked(request.form))
    db.update_application(app_id, **data)
    # po uložení zpět k té sekci, která se ukládala, ne na začátek stránky
    anchor = "#dopis" if "cover_letter" in data else "#plat" if "asked_min" in data else ""
    return redirect(url_for("application_detail", app_id=app_id) + anchor)


@app.post("/tracker/<int:app_id>/delete")
def application_delete(app_id: int):
    db.delete_application(app_id)
    return redirect(url_for("tracker"))


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
