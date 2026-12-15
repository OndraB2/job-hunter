#!/usr/bin/env python3
"""Sestaví evaluační vzorek nabídek z databáze.

Vzorek je stratifikovaný, ne náhodný: `match` nabídek je v datech jen pár procent,
takže náhodných 60 řádků by jich obsahovalo jednu. Proto se berou všechny `match`,
k nim vzorek `maybe` a hraniční `no`. Každý záznam si nese váhu stratu, aby se
z metrik dala zpětně dopočítat populační přesnost (viz run_eval.py).

Výstup `dataset.jsonl` obsahuje plné texty inzerátů a do veřejného repa nepatří
(je v .gitignore). Zlaté štítky žijí odděleně v `labels.jsonl` a verzují se —
dataset je kdykoli znovu sestavitelný z databáze, odpracované štítkování ne.

    python evals/build_dataset.py                        # z data/jobs.sqlite3
    python evals/build_dataset.py --db data/jobs-prod-2026-12-10.sqlite3
"""
import argparse
import collections
import json
import random
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import config  # noqa: E402

OUT = Path(__file__).resolve().parent / "dataset.jsonl"
FIELDS = ("id", "source", "external_id", "title", "company", "location",
          "work_mode", "salary", "description", "url")


def stratum_of(rec: dict) -> str:
    """Rozdělení podle toho, co měří: shody, nejistota, hranice a jasné nesmysly."""
    verdict, score = rec["verdict"], rec["relevance"]
    if verdict == "match":
        return "match"
    if verdict == "maybe":
        return "maybe_high" if score >= 55 else "maybe_low"
    return "no_boundary" if score >= 30 else "no_clear"


# kolik vzít z každého stratu; None = všechny
QUOTA = {"match": None, "maybe_high": 12, "maybe_low": 12, "no_boundary": 10, "no_clear": 8}


def spread_by_role(rows: list[dict], k: int, rng: random.Random) -> list[dict]:
    """Vybere k nabídek tak, aby se střídaly typy rolí (ne 12× data analytik)."""
    buckets = collections.defaultdict(list)
    for r in rows:
        buckets[r["role_type"]].append(r)
    for b in buckets.values():
        rng.shuffle(b)
    picked, order = [], sorted(buckets, key=lambda t: -len(buckets[t]))
    while len(picked) < k and any(buckets[t] for t in order):
        for t in order:
            if buckets[t] and len(picked) < k:
                picked.append(buckets[t].pop())
    return picked


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH), help="cesta k sqlite databázi")
    ap.add_argument("--seed", type=int, default=20261210, help="pro reprodukovatelný výběr")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Databáze {db_path} neexistuje.", file=sys.stderr)
        return 1

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = []
    for r in con.execute("select * from jobs where ai_data != '' and ai_score is not null"):
        d = dict(r)
        ai = json.loads(d["ai_data"])
        rec = {k: d[k] for k in FIELDS}
        rec["relevance"] = ai.get("relevance", d["ai_score"])
        rec["verdict"] = ai.get("verdict", d["ai_verdict"])
        rec["role_type"] = ai.get("role_type", "other")
        rec["baseline"] = {k: ai.get(k) for k in
                           ("relevance", "verdict", "python_requirement", "role_type", "seniority")}
        rec["baseline"]["model"] = d["ai_model"]
        rows.append(rec)
    con.close()

    if not rows:
        print("V databázi nejsou žádné AI hodnocené nabídky.", file=sys.stderr)
        return 1

    by_stratum = collections.defaultdict(list)
    for rec in rows:
        by_stratum[stratum_of(rec)].append(rec)

    rng = random.Random(args.seed)
    out = []
    print(f"Zdroj: {db_path}  ({len(rows)} hodnocených nabídek)\n")
    print(f"{'stratum':<14}{'populace':>10}{'vzorek':>9}{'váha':>8}")
    for stratum, quota in QUOTA.items():
        pool = by_stratum.get(stratum, [])
        if not pool:
            continue
        take = len(pool) if quota is None else min(quota, len(pool))
        picked = pool if take == len(pool) else spread_by_role(pool, take, rng)
        weight = len(pool) / take
        for rec in picked:
            rec = dict(rec)
            rec["key"] = f"{rec['source']}:{rec['external_id']}"  # stabilní přes rebuildy
            rec["stratum"] = stratum
            rec["weight"] = round(weight, 4)
            desc = rec["description"] or ""
            if len(desc) > config.AI_MAX_DESCRIPTION_CHARS:
                rec["description"] = desc[:config.AI_MAX_DESCRIPTION_CHARS]
            for k in ("relevance", "verdict", "role_type"):
                rec.pop(k)
            out.append(rec)
        print(f"{stratum:<14}{len(pool):>10}{take:>9}{weight:>8.1f}")

    rng.shuffle(out)  # ať se při štítkování nestřídají bloky stejného typu
    Path(args.out).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    labels = Path(args.out).parent / "labels.jsonl"
    done = 0
    if labels.exists():
        have = {json.loads(l)["key"] for l in labels.read_text(encoding="utf-8").splitlines() if l.strip()}
        done = sum(1 for r in out if r["key"] in have)
    print(f"\nUloženo: {args.out}  ({len(out)} nabídek)")
    print(f"Zlaté štítky: {labels.name}  ({done}/{len(out)} označeno)")
    print("Další krok:  python evals/label.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
