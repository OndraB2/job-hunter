from jobhunter.matcher import analyze
from jobhunter.models import Job
from jobhunter.workmode import detect, merge


def test_detect_czech():
    assert detect("Práce převážně z domova") == ["remote"]
    assert detect("Možnost občasné práce z domova") == ["hybrid"]
    assert detect("home office 2x týdně, stravenky") == ["hybrid"]
    assert detect("Brno | Hybridní režim práce") == ["hybrid"]
    assert detect("Plně remote, osobní setkání 1x čtvrtletí") == ["remote"]


def test_detect_english():
    assert detect("This is a fully remote position") == ["remote"]
    assert detect("hybrid 3 days on-site") == ["hybrid", "onsite"]
    assert detect("possibility to work remotely") == ["hybrid"]
    assert detect("Free on-site parking") == []
    assert detect("Účetní, práce v Excelu") == []


def test_merge_keeps_order():
    assert merge(["onsite"], ["remote", "onsite"]) == ["remote", "onsite"]


def test_structured_mode_kept_and_onsite_default():
    j = analyze(Job(source="t", external_id="1", title="Python Developer", url="u",
                    work_mode=["hybrid"]))
    assert j.work_mode == ["hybrid"]
    long_desc = "Python Developer. " + "Náplň práce: vývoj backendu. " * 20
    j = analyze(Job(source="t", external_id="1", title="Python Developer", url="u",
                    description=long_desc), onsite_default=True)
    assert j.work_mode == ["onsite"]
    j = analyze(Job(source="t", external_id="1", title="Python Developer", url="u",
                    description=long_desc))
    assert j.work_mode == []


def test_remote_needs_work_context():
    assert detect("enabling seamless, remote connectivity; manage remote workforces") == []
    assert detect("Place of work: Kosice or remote") == ["remote"]
    assert detect("Senior vývojář – PHP | remote | 130 000 Kč") == ["remote"]
    assert detect("Remote práce nebo on-site v Praze 7") == ["remote", "onsite"]
