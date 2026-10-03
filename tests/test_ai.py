import json
from types import SimpleNamespace

import pytest

import config
from jobhunter import ai, db
from jobhunter.models import Job


class FakeResponses:
    def __init__(self):
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if "Rozbitá" in kwargs["input"]:
            raise RuntimeError("API error")
        relevant = "Python" in kwargs["input"]
        parsed = ai.Assessment(
            relevance=150 if relevant else 10,  # mimo rozsah → musí se oříznout
            verdict="match" if relevant else "no",
            python_requirement="required" if relevant else "marginal",
            role_type="backend" if relevant else "data",
            seniority="senior",
            reason="Hlavní náplň je Python backend." if relevant else "Python jen okrajově.",
        )
        return SimpleNamespace(output_parsed=parsed,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "jobs.sqlite3")
    db.init()
    for i, (title, score) in enumerate([("Senior Python Developer", 20), ("Datový analytik", 4),
                                        ("Účetní", 0), ("Rozbitá nabídka", 10)]):
        db.upsert(Job(source="t", external_id=str(i), title=title, url=f"u{i}",
                      description=f"{title} popis", score=score))
    return tmp_path


def test_assess_pending(tmp_db):
    client = SimpleNamespace(responses=FakeResponses())
    stats = ai.assess_pending(report=lambda m: None, assessor=ai.Assessor(client))

    # Účetní (score 0) se AI vůbec neposílá, rozbitá nabídka selže a zůstane nehodnocená
    assert stats["assessed"] == 2 and stats["errors"] == 1
    assert stats["input_tokens"] == 2000  # selhané volání se nepočítá
    call = client.responses.calls[0]
    assert call["text_format"] is ai.Assessment and call["store"] is False
    assert "<candidate_profile>" in call["instructions"]

    rows = {r["title"]: r for r in db.query(min_score=1, active_days=0)}
    assert rows["Senior Python Developer"]["ai_score"] == 100
    assert rows["Senior Python Developer"]["ai_verdict"] == "match"
    assert json.loads(rows["Datový analytik"]["ai_data"])["python_requirement"] == "marginal"
    assert rows["Rozbitá nabídka"]["ai_score"] is None

    # filtr "vhodné" a druhý běh hodnotí jen to, co ještě hodnocené není
    assert [r["title"] for r in db.query(min_score=1, ai="match", active_days=0)] == ["Senior Python Developer"]
    ai.assess_pending(report=lambda m: None, assessor=ai.Assessor(client))
    assert len(client.responses.calls) == 4  # 3 v prvním běhu + jen rozbitá znovu


def test_long_description_is_truncated(tmp_db, monkeypatch):
    monkeypatch.setattr(config, "AI_MAX_DESCRIPTION_CHARS", 50)
    text = ai._job_text({"title": "X", "company": "Y", "location": "", "work_mode": ",remote,",
                         "salary": "", "description": "a" * 500})
    assert "[…zkráceno]" in text and "Work mode (detected): remote" in text


def test_changed_description_resets_ai(tmp_db):
    client = SimpleNamespace(responses=FakeResponses())
    ai.assess_pending(report=lambda m: None, assessor=ai.Assessor(client))
    title_ai = lambda: {r["title"]: r["ai_score"] for r in db.query(min_score=1, active_days=0)}
    assert title_ai()["Senior Python Developer"] == 100

    same = Job(source="t", external_id="0", title="Senior Python Developer", url="u0",
               description="Senior Python Developer popis", score=20)
    db.upsert(same)  # stejný popis → hodnocení zůstává
    assert [r["id"] for r in db.jobs_for_ai(4, 10)] == [4]  # jen dřív selhaná

    same.description = "Úplně nový delší popis s Pythonem"
    db.upsert(same)  # jiný popis → znovu do AI
    assert {r["title"] for r in db.jobs_for_ai(4, 10)} == {"Senior Python Developer", "Rozbitá nabídka"}
