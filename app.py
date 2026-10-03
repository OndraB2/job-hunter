#!/usr/bin/env python
"""Lokální web: python app.py → http://127.0.0.1:5000"""
import json
import logging

from flask import Flask, jsonify, redirect, render_template, request, url_for

import config
from jobhunter import ai, db, runner, workmode
from jobhunter.scrapers import SCRAPERS

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = Flask(__name__)
db.init()

TECHS = list(config.PRIMARY_TECH) + list(config.SECONDARY_TECH)
ROLES = [name for name, _ in config.ROLE_PATTERNS] + ["other"]
SOURCE_LABELS = {k: v.label for k, v in SCRAPERS.items()}


def _int(name: str, default: int) -> int:
    try:
        return int(request.args.get(name, default))
    except ValueError:
        return default


def merge_duplicates(rows) -> list[dict]:
    """Stejná nabídka na více portálech (title+firma) → jeden řádek s odkazy na všechny zdroje."""
    merged: dict[tuple, dict] = {}
    for r in rows:
        key = (r["title"].casefold().strip(), r["company"].casefold().strip())
        if key not in merged:
            merged[key] = {**dict(r), "also": [], "modes": workmode.from_db(r["work_mode"]),
                           "ai": json.loads(r["ai_data"]) if r["ai_data"] else None}
        else:
            merged[key]["also"].append({"source": r["source"], "url": r["url"]})
            merged[key]["modes"] = workmode.merge(merged[key]["modes"], workmode.from_db(r["work_mode"]))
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
        "sort": request.args.get("sort", "new"),
        "weak": request.args.get("weak") == "1",
    }
    rows = db.query(tech=f["tech"], source=f["source"], role=f["role"], q=f["q"], days=f["days"],
                    mode=f["mode"], ai=f["ai"], status=f["status"], sort=f["sort"],
                    # při filtru podle AI rozhoduje AI, ne regexový práh
                    min_score=1 if f["weak"] or f["ai"] in ("match", "maybe") else config.MIN_SCORE)
    jobs = merge_duplicates(rows)
    return render_template("index.html", jobs=jobs, f=f, techs=TECHS, roles=ROLES,
                           sources=SOURCE_LABELS, stats=db.stats(), state=runner.state,
                           primary=set(config.PRIMARY_TECH), mode_labels=workmode.LABELS,
                           ai_enabled=ai.enabled())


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


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
