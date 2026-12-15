"""Testy evaluačního harness – aby metriky neměřily samy sebe špatně."""
import importlib.util
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("run_eval", BASE / "evals" / "run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)


def rec(verdict, weight=1.0, **gold):
    return {"title": "t", "company": "c", "url": "u", "weight": weight,
            "gold": {"verdict": verdict, **gold}}


def test_dokonala_shoda():
    recs = [rec("match"), rec("maybe"), rec("no")]
    preds = [{"verdict": v, "relevance": r} for v, r in [("match", 90), ("maybe", 50), ("no", 10)]]
    res = run_eval.evaluate(recs, preds)
    assert res["fields"]["verdict"]["accuracy"] == 1.0
    assert res["missed"] == [] and res["false_alarms"] == []


def test_propasnuta_nabidka_se_vypise():
    recs = [rec("match"), rec("no")]
    preds = [{"verdict": "no", "relevance": 12}, {"verdict": "match", "relevance": 88}]
    res = run_eval.evaluate(recs, preds)
    assert len(res["missed"]) == 1 and res["missed"][0]["relevance"] == 12
    assert len(res["false_alarms"]) == 1
    assert res["fields"]["verdict"]["per_class"]["match"]["recall"] == 0.0


def test_populacni_vaha_meni_presnost():
    # chyba na vzácném stratu (váha 1) váží míň než trefa na častém (váha 50)
    recs = [rec("match", weight=1.0), rec("no", weight=50.0)]
    preds = [{"verdict": "maybe", "relevance": 60}, {"verdict": "no", "relevance": 5}]
    res = run_eval.evaluate(recs, preds)["fields"]["verdict"]
    assert res["accuracy"] == 0.5
    assert res["population_accuracy"] > 0.95


def test_nevyplnene_pole_se_do_metrik_nepocita():
    recs = [rec("match", seniority="senior"), rec("no", seniority=None)]
    preds = [{"verdict": "match", "seniority": "senior", "relevance": 90},
             {"verdict": "no", "seniority": "junior", "relevance": 10}]
    res = run_eval.evaluate(recs, preds)
    assert res["fields"]["seniority"]["n"] == 1
    assert res["fields"]["seniority"]["accuracy"] == 1.0


def test_prumerne_skore_podle_verdiktu():
    recs = [rec("match"), rec("match"), rec("no")]
    preds = [{"verdict": "match", "relevance": 80}, {"verdict": "match", "relevance": 90},
             {"verdict": "no", "relevance": 10}]
    res = run_eval.evaluate(recs, preds)
    assert res["relevance_by_gold"]["match"] == 85.0
    assert res["relevance_by_gold"]["no"] == 10.0
