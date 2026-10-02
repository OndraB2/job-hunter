from jobhunter.matcher import analyze, classify_role
from jobhunter.models import Job


def job(title, description="", skills=None):
    return analyze(Job(source="t", external_id="1", title=title, url="u",
                       description=description, skills=skills or []))


def test_python_in_title():
    j = job("Senior Python Developer", "We use Django REST framework, PostgreSQL and Celery.")
    assert j.tags[:2] == ["python", "django"]
    assert {"postgres", "celery"} <= set(j.tags)
    assert j.role == "backend"
    assert j.score >= 20


def test_fullstack_nuxt():
    j = job("Full-stack vývojář", "Frontend v Nuxt.js 3 a Vue, backend ve FastAPI.")
    assert {"nuxt", "fastapi", "vue"} <= set(j.tags)
    assert j.role == "fullstack"


def test_irrelevant_job():
    j = job("Účetní", "Práce v Excelu, SAP.")
    assert j.tags == [] and j.score == 0


def test_word_boundaries():
    # "Flasky" ani "pythonic.io" nejsou technologie
    assert job("Barman", "Flasky na pití a web pythonic.io").tags == []


def test_skills_are_used():
    assert "django" in job("Backend Engineer", skills=["Django", "Docker"]).tags


def test_weak_match_scores_low():
    import config
    j = job("Datový analytik", "Znalost Pythonu výhodou. Python, SQL.")
    assert j.score < config.MIN_SCORE


def test_classify_role():
    assert classify_role("Backend Developer (Go)") == "backend"
    assert classify_role("Frontend Engineer") == "frontend"
    assert classify_role("QA Tester") == "qa"
    assert classify_role("Recepční") == "other"


def test_czech_declension():
    assert job("Vývojář", "Znalost Pythonu a frameworku Djanga.").tags == ["python", "django"]
