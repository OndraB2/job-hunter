import pytest

import config
from jobhunter import db, pipeline
from jobhunter.models import Job


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    db.init()
    return db


def job(tmp_db, title="Python Developer", company="Acme") -> int:
    tmp_db.upsert(Job(source="startupjobs", external_id=title, title=title, url="https://x",
                      company=company, score=20))
    rows = tmp_db.query(min_score=1)
    return rows[0]["id"]


def test_reached_rank_ignores_outcome():
    """Zamítnutí po pohovoru nesmí pohovor smazat z trychtýře."""
    assert pipeline.reached_rank("rejected", ["applied", "replied", "interview"]) == pipeline.RANK["interview"]
    assert pipeline.reached_rank("applied", []) == pipeline.RANK["applied"]
    # skok rovnou na pohovor se počítá i jako odpověď
    assert pipeline.reached_rank("interview", []) >= pipeline.REPLIED_RANK


def test_funnel_counts_cumulatively():
    apps = [{"reached": pipeline.RANK["applied"]}, {"reached": pipeline.RANK["interview"]},
            {"reached": pipeline.RANK["offer"]}]
    f = {row["key"]: row["count"] for row in pipeline.funnel(apps)}
    assert f["applied"] == 3
    assert f["replied"] == 2  # oba, co se dostali dál, odpověděli
    assert f["call"] == 2     # pohovor zahrnuje i přeskočený screening
    assert f["interview"] == 2
    assert f["offer"] == 1
    assert f["accepted"] == 0


def test_create_from_job_copies_fields(tmp_db):
    job_id = job(tmp_db)
    app_id = tmp_db.create_application(job_id=job_id, channel="portal")
    a = tmp_db.application(app_id)
    assert a["company"] == "Acme"
    assert a["title"] == "Python Developer"
    assert a["source"] == "startupjobs"
    assert a["stage"] == "applied"
    assert a["replied_at"] is None
    # druhé kliknutí na ✉ nesmí založit duplicitu
    assert tmp_db.create_application(job_id=job_id) == app_id


def test_manual_entry_without_job(tmp_db):
    app_id = tmp_db.create_application(company="Beta", title="Backend", channel="linkedin")
    a = tmp_db.application(app_id)
    assert a["job_id"] is None
    assert a["source"] == "manual"
    # ruční záznamů může být víc – UNIQUE na job_id nesmí vadit
    assert tmp_db.create_application(company="Gama") != app_id


def test_stage_change_dates_first_reply(tmp_db):
    app_id = tmp_db.create_application(company="Acme", contacted_at="2026-12-01")
    tmp_db.set_stage(app_id, "replied", at="2026-12-04", note="ozvala se HR")
    a = tmp_db.application(app_id)
    assert a["stage"] == "replied"
    assert a["replied_at"] == "2026-12-04"
    # pozdější posun datum první odpovědi nepřepisuje
    tmp_db.set_stage(app_id, "interview", at="2026-12-10")
    assert tmp_db.application(app_id)["replied_at"] == "2026-12-04"
    assert [e["stage"] for e in tmp_db.application_events(app_id)] == ["applied", "replied", "interview"]


def test_summary_over_db(tmp_db):
    a1 = tmp_db.create_application(company="A", contacted_at="2026-12-01")
    a2 = tmp_db.create_application(company="B", contacted_at="2026-12-01")
    tmp_db.create_application(company="C", contacted_at="2026-12-01")
    tmp_db.set_stage(a1, "replied", at="2026-12-03")
    tmp_db.set_stage(a1, "interview", at="2026-12-08")
    tmp_db.set_stage(a1, "rejected", at="2026-12-12")
    tmp_db.set_stage(a2, "call", at="2026-12-05")
    s = tmp_db.pipeline_summary()
    assert s["total"] == 3
    assert s["replied"] == 2 and s["reply_rate"] == 67
    assert {f["key"]: f["count"] for f in s["funnel"]}["interview"] == 1
    assert s["open"] == 2       # a1 je zamítnutá
    assert s["waiting"] == 1    # jen C čeká na odpověď
    assert s["avg_reply_days"] == 3.0


def test_job_query_exposes_stage(tmp_db):
    job_id = job(tmp_db)
    assert tmp_db.query(min_score=1)[0]["app_stage"] is None
    app_id = tmp_db.create_application(job_id=job_id)
    tmp_db.set_stage(app_id, "call")
    assert tmp_db.query(min_score=1)[0]["app_stage"] == "call"
    assert tmp_db.query(min_score=1, contact="none") == []
    assert len(tmp_db.query(min_score=1, contact="open")) == 1
    assert tmp_db.query(min_score=1, contact="rejected") == []


def test_delete_removes_history(tmp_db):
    app_id = tmp_db.create_application(company="A")
    tmp_db.add_event(app_id, "poslal jsem follow-up")
    tmp_db.delete_application(app_id)
    assert tmp_db.application(app_id) is None
    assert tmp_db.application_events(app_id) == []


def test_cover_letter_roundtrip(tmp_db):
    app_id = tmp_db.create_application(company="Acme")
    assert tmp_db.application(app_id)["cover_letter"] == ""
    letter = "Dobrý den,\n\nreaguji na vaši nabídku…\n\nS pozdravem"
    tmp_db.update_application(app_id, cover_letter=letter)
    assert tmp_db.application(app_id)["cover_letter"] == letter
    # uložení dopisu nesmí přepsat ostatní pole
    tmp_db.update_application(app_id, notes="poznámka")
    assert tmp_db.application(app_id)["cover_letter"] == letter


def test_migration_adds_column_to_existing_db(tmp_path, monkeypatch):
    """DB založená před motivačními dopisy se musí doplnit, ne spadnout."""
    import sqlite3
    import config
    from jobhunter import db

    path = tmp_path / "stara.sqlite3"
    monkeypatch.setattr(config, "DB_PATH", path)
    db.init()
    with sqlite3.connect(path) as c:  # simuluj starší schéma bez sloupce
        c.execute("ALTER TABLE applications DROP COLUMN cover_letter")
        assert "cover_letter" not in {r[1] for r in c.execute("PRAGMA table_info(applications)")}
    db.init()
    app_id = db.create_application(company="Acme")
    db.update_application(app_id, cover_letter="text")
    assert db.application(app_id)["cover_letter"] == "text"


def test_envelope_is_not_caught_by_status_handler(tmp_db):
    """✉ musí vést rovnou na detail – globální handler pro ★/✕ ho nesmí přebít reloadem."""
    import re

    from app import app

    job(tmp_db)
    html = app.test_client().get("/?weak=1").text
    # handler je zúžený na tlačítka, která status opravdu mají
    assert "querySelectorAll('.act[data-status]')" in html
    acts = re.findall(r'<(?:button|a)([^>]*class="act[^"]*"[^>]*)>', html)
    envelopes = [a for a in acts if "data-status" not in a]
    assert envelopes, "✉ v seznamu chybí"
    assert all("✉" not in a or "data-status" not in a for a in acts)


def test_track_button_redirects_to_detail(tmp_db):
    from app import app

    job_id = job(tmp_db)
    r = app.test_client().post(f"/jobs/{job_id}/track")
    assert r.status_code == 302
    assert r.headers["Location"] == f"/tracker/{tmp_db.application_for_job(job_id)['id']}"
