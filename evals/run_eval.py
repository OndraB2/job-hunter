#!/usr/bin/env python3
"""Změří, jak dobře AI hodnocení sedí na ručně označené nabídky.

    python evals/run_eval.py --baseline          # zdarma, hodnocení uložené v DB
    python evals/run_eval.py                     # znovu zavolá model (stojí tokeny)
    python evals/run_eval.py --model gpt-5.4 --label "vetsi-model"
    python evals/run_eval.py --compare evals/results/2026-12-10T18-00-baseline.json

Vzorek je stratifikovaný, takže holá přesnost přes všechny řádky nic neříká —
proto se počítá i populační přesnost, kde má každý řádek váhu svého stratu.
"""
import argparse
import collections
import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import config  # noqa: E402
from jobhunter import ai  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
DATASET = EVAL_DIR / "dataset.jsonl"
LABELS = EVAL_DIR / "labels.jsonl"
RESULTS = EVAL_DIR / "results"
VERDICTS = ["match", "maybe", "no"]
BOLD, DIM, RESET, GREEN, RED = "\033[1m", "\033[2m", "\033[0m", "\033[32m", "\033[31m"


def prf(gold: list, pred: list, labels: list) -> dict:
    """Precision / recall / F1 pro každou třídu."""
    out = {}
    for lab in labels:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold, pred) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold, pred) if g == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[lab] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    return out


def confusion(gold: list, pred: list, labels: list) -> str:
    cell = max(max(len(l) for l in labels), 5) + 2
    head = " " * (cell + 8) + "".join(f"{l:>{cell}}" for l in labels) + f"{DIM}   ← model{RESET}"
    lines = [head]
    for g in labels:
        row = f"  ty: {g:<{cell}}" + "".join(
            f"{sum(1 for a, b in zip(gold, pred) if a == g and b == p):>{cell}}" for p in labels)
        lines.append(row)
    return "\n".join(lines)


def evaluate(recs: list[dict], preds: list[dict]) -> dict:
    res: dict = {"n": len(recs), "fields": {}}
    for field, labels in [("verdict", VERDICTS),
                          ("python_requirement", ["required", "nice_to_have", "marginal", "none"]),
                          ("role_type", ["backend", "fullstack", "frontend", "data", "devops", "qa", "other"]),
                          ("seniority", ["junior", "medior", "senior", "lead", "unknown"])]:
        pairs = [(r["gold"].get(field), p.get(field), r["weight"])
                 for r, p in zip(recs, preds) if r["gold"].get(field)]
        if not pairs:
            continue
        g, p, w = [x[0] for x in pairs], [x[1] for x in pairs], [x[2] for x in pairs]
        hit = sum(1 for a, b in zip(g, p) if a == b)
        whit = sum(wi for a, b, wi in zip(g, p, w) if a == b)
        res["fields"][field] = {
            "n": len(pairs),
            "accuracy": hit / len(pairs),
            "population_accuracy": whit / sum(w),
            "per_class": prf(g, p, labels),
            "_gold": g, "_pred": p,
        }

    res["missed"] = [  # nabídka, kterou chceš, ale model ji schoval
        {"title": r["title"], "company": r["company"], "url": r["url"],
         "gold": r["gold"]["verdict"], "pred": p.get("verdict"), "relevance": p.get("relevance")}
        for r, p in zip(recs, preds)
        if r["gold"].get("verdict") == "match" and p.get("verdict") == "no"]
    res["false_alarms"] = [
        {"title": r["title"], "company": r["company"], "url": r["url"],
         "gold": r["gold"]["verdict"], "pred": p.get("verdict"), "relevance": p.get("relevance")}
        for r, p in zip(recs, preds)
        if r["gold"].get("verdict") == "no" and p.get("verdict") == "match"]
    res["relevance_by_gold"] = {
        v: round(sum(p.get("relevance", 0) for r, p in zip(recs, preds)
                     if r["gold"].get("verdict") == v) / max(1, sum(
                         1 for r in recs if r["gold"].get("verdict") == v)), 1)
        for v in VERDICTS}
    return res


def report(res: dict, title: str) -> None:
    print(f"\n{BOLD}{title}{RESET}   ({res['n']} označených nabídek)")
    for field, m in res["fields"].items():
        print(f"\n{BOLD}{field}{RESET}  n={m['n']}  přesnost {m['accuracy']:.0%}"
              f"  {DIM}(populačně vážená {m['population_accuracy']:.0%}){RESET}")
        if field == "verdict":
            print(confusion(m["_gold"], m["_pred"], VERDICTS))
        for lab, s in m["per_class"].items():
            if s["support"]:
                print(f"    {lab:<14} přesnost {s['precision']:5.0%}  záchyt {s['recall']:5.0%}"
                      f"  F1 {s['f1']:5.2f}  {DIM}(tvých {s['support']}){RESET}")

    print(f"\n{BOLD}průměrné skóre modelu podle tvého verdiktu{RESET}  "
          + "  ".join(f"{k}={v}" for k, v in res["relevance_by_gold"].items())
          + f"   {DIM}(mělo by klesat zleva doprava){RESET}")

    if res["missed"]:
        print(f"\n{RED}PROPÁSNUTÉ{RESET} — tyhle chceš, ale model je schoval ({len(res['missed'])}):")
        for m in res["missed"]:
            print(f"    {m['relevance']:>3}/100  {m['title'][:60]}  {DIM}{m['company'][:30]}{RESET}")
    else:
        print(f"\n{GREEN}Žádná propásnutá nabídka.{RESET}")
    if res["false_alarms"]:
        print(f"\nPLANÝ POPLACH — model je doporučil, ty ne ({len(res['false_alarms'])}):")
        for m in res["false_alarms"]:
            print(f"    {m['relevance']:>3}/100  {m['title'][:60]}  {DIM}{m['company'][:30]}{RESET}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default=str(DATASET))
    ap.add_argument("--labels", default=str(LABELS))
    ap.add_argument("--baseline", action="store_true",
                    help="nevolat model, použít hodnocení uložené v datasetu (zdarma)")
    ap.add_argument("--model", default=config.AI_MODEL)
    ap.add_argument("--effort", default=config.AI_REASONING_EFFORT)
    ap.add_argument("--limit", type=int, help="jen prvních N (levný zkušební běh)")
    ap.add_argument("--label", default="", help="název běhu do souboru s výsledky")
    ap.add_argument("--compare", help="porovnat s dřívějším výsledkem (JSON)")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    path = Path(args.dataset)
    if not path.exists():
        print(f"{path} neexistuje — spusť evals/build_dataset.py", file=sys.stderr)
        return 1
    recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    labels_path = Path(args.labels)
    if not labels_path.exists():
        print(f"{labels_path} neexistuje — nejdřív spusť evals/label.py", file=sys.stderr)
        return 1
    labels = {json.loads(l)["key"]: json.loads(l)["gold"]
              for l in labels_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    for r in recs:
        r["gold"] = labels.get(r["key"], {})
    recs = [r for r in recs if r["gold"].get("verdict")]
    if not recs:
        print("Žádné zlaté štítky — nejdřív spusť evals/label.py", file=sys.stderr)
        return 1
    if args.limit:
        recs = recs[:args.limit]

    if args.baseline:
        preds = [r.get("baseline") or {} for r in recs]
        title = f"BASELINE (hodnocení uložené v DB, model {preds[0].get('model') or '?'})"
        usage = {}
    else:
        if not ai.enabled():
            print("Chybí OPENAI_API_KEY — použij --baseline.", file=sys.stderr)
            return 1
        config.AI_MODEL, config.AI_REASONING_EFFORT = args.model, args.effort
        assessor = ai.Assessor()
        print(f"Hodnotím {len(recs)} nabídek modelem {args.model}"
              f"{f' (effort={args.effort})' if args.effort else ''}…")

        def work(rec):
            try:
                return assessor.assess(rec).model_dump()
            except Exception as e:
                print(f"  chyba u {rec['title'][:40]}: {e}", file=sys.stderr)
                return {}

        with ThreadPoolExecutor(config.AI_WORKERS) as pool:
            preds = list(pool.map(work, recs))
        usage = {"input_tokens": assessor.input_tokens, "output_tokens": assessor.output_tokens}
        title = f"MODEL {args.model}" + (f" effort={args.effort}" if args.effort else "")
        failed = sum(1 for p in preds if not p)
        if failed:
            print(f"{RED}{failed} nabídek selhalo{RESET}", file=sys.stderr)

    res = evaluate(recs, preds)
    report(res, title)
    if usage:
        print(f"\n{DIM}tokeny: {usage['input_tokens']} in / {usage['output_tokens']} out"
              f"  →  na 1365 nabídek zhruba "
              f"{usage['input_tokens'] * 1365 // max(len(recs), 1):,} in{RESET}")

    if args.compare:
        old = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        print(f"\n{BOLD}ZMĚNA proti {Path(args.compare).name}{RESET}")
        for field in res["fields"]:
            if field in old.get("result", {}).get("fields", {}):
                a = old["result"]["fields"][field]["accuracy"]
                b = res["fields"][field]["accuracy"]
                arrow = GREEN + "▲" if b > a else (RED + "▼" if b < a else DIM + "=")
                print(f"  {field:<20} {a:.0%} → {b:.0%}  {arrow}{RESET}")
        print(f"  {'propásnuté':<20} {len(old['result'].get('missed', []))} → {len(res['missed'])}")

    if not args.no_save:
        RESULTS.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%dT%H-%M")
        name = f"{stamp}-{args.label or ('baseline' if args.baseline else args.model)}.json"
        for m in res["fields"].values():
            m.pop("_gold", None)
            m.pop("_pred", None)
        out = {"when": stamp, "title": title, "dataset": str(path),
               "model": None if args.baseline else args.model,
               "effort": None if args.baseline else args.effort,
               "usage": usage, "result": res}
        (RESULTS / name).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n{DIM}výsledek uložen: evals/results/{name}{RESET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
