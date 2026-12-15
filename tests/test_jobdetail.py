import pytest

import config
from jobhunter import db
from jobhunter.models import Job
from jobhunter.scrapers.base import clean, clean_block, html_to_text


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    db.init()
    return db


def make_job(tmp_db, description="Hledáme Python vývojáře.", source="jobscz"):
    tmp_db.upsert(Job(source=source, external_id="1", title="Python Developer", url="https://x",
                      company="Acme", description=description, score=20, tags=["python"]))
    return tmp_db.query(min_score=1)[0]["id"]


def test_description_is_stored_and_read_back(tmp_db):
    text = "Co budeš dělat\nPsát Python\n\nCo nabízíme\n25 dní dovolené"
    job_id = make_job(tmp_db, description=text)
    assert tmp_db.job(job_id)["description"] == text
    # seznam popis nenačítá – byl by zbytečně velký
    assert "description" not in tmp_db.query(min_score=1)[0].keys()


def test_detail_page_shows_text(tmp_db):
    from app import app

    job_id = make_job(tmp_db, description="Co budeš dělat\nPsát Python v Django")
    html = app.test_client().get(f"/jobs/{job_id}").text
    assert "Text inzerátu" in html
    assert "Psát Python v Django" in html
    assert "Acme" in html


def test_detail_page_for_missing_job_redirects(tmp_db):
    from app import app

    assert app.test_client().get("/jobs/999999").status_code == 302


def test_detail_links_to_tracker_record(tmp_db):
    from app import app

    job_id = make_job(tmp_db)
    c = app.test_client()
    assert "Oslovil jsem" in c.get(f"/jobs/{job_id}").text
    app_id = tmp_db.create_application(job_id=job_id)
    assert f"/tracker/{app_id}" in c.get(f"/jobs/{job_id}").text


def test_clean_block_keeps_structure_but_not_inline_breaks():
    """Odrážky a nadpisy zůstanou na svých řádcích, uvnitř věty se neláme."""
    html = ("<html><body><main><h2>Co budeš dělat</h2>"
            "<ul><li>Psát v <b>Pythonu</b></li><li>Pracovat s <a href='#'>databázemi</a></li></ul>"
            "<p>Nabízíme <em>bonusy</em>.</p><p>" + "text " * 60 + "</p></main></body></html>")
    out = html_to_text(html)
    assert "Psát v Pythonu" in out            # <b> větu nerozbil
    assert "Pracovat s databázemi" in out     # <a> taky ne
    assert "Co budeš dělat\nPsát v Pythonu" in out
    assert "bonusy." in out                   # ne "bonusy ."
    assert out.count("\n") >= 3


def test_clean_still_collapses_everything():
    assert clean(" Python\n  vývojář ") == "Python vývojář"
    assert clean_block(" Python \n\n\n\n  vývojář ") == "Python\n\nvývojář"
