#!/usr/bin/env python3
"""Ruční doplnění zlatých štítků k evalové sadě.

Čte nabídky z evals/dataset.jsonl (texty, neverzují se) a zapisuje rozhodnutí
do evals/labels.jsonl (verzuje se — je to odpracovaná práce, ne vygenerovaná data).

Model svou odpověď ukáže teprve po tvém rozhodnutí — jinak se mu jen přikyvuje
a eval sada měří shodu s modelem místo správnosti.

Štítkování se ukládá průběžně, takže se dá kdykoli přerušit (q) a pokračovat.

    python evals/label.py              # jen dosud neoznačené
    python evals/label.py --redo       # projít znovu i označené
    python evals/label.py --only match # jen jedno stratum
"""
import argparse
import json
import shutil
import sys
import textwrap
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
DATASET = EVAL_DIR / "dataset.jsonl"
LABELS = EVAL_DIR / "labels.jsonl"

VERDICT = {"1": "match", "2": "maybe", "3": "no"}
PYREQ = {"r": "required", "n": "nice_to_have", "m": "marginal", "o": "none"}
ROLE = {"b": "backend", "f": "fullstack", "r": "frontend", "d": "data",
        "v": "devops", "q": "qa", "o": "other"}
SENIORITY = {"j": "junior", "m": "medior", "s": "senior", "l": "lead", "u": "unknown"}

BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"
GREEN, YELLOW, RED = "\033[32m", "\033[33m", "\033[31m"
COLOR = {"match": GREEN, "maybe": YELLOW, "no": RED}


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_labels(path: Path, labels: dict[str, dict], recs: list[dict]) -> None:
    """Zapisuje atomicky a v pořadí datasetu, ať jsou gitové diffy čitelné."""
    tmp = path.with_suffix(".jsonl.tmp")
    lines = [json.dumps({"key": r["key"], "title": r["title"], "gold": labels[r["key"]]},
                        ensure_ascii=False) + "\n"
             for r in recs if r["key"] in labels]
    tmp.write_text("".join(lines), encoding="utf-8")
    tmp.replace(path)


def show(rec: dict, n: int, total: int, full: bool) -> None:
    width = min(shutil.get_terminal_size((100, 30)).columns, 100)
    print("\n" + "=" * width)
    print(f"{DIM}[{n}/{total}]  stratum={rec['stratum']}  zdroj={rec['source']}{RESET}")
    print(f"{BOLD}{rec['title']}{RESET}")
    meta = [rec["company"], rec["location"] or "?",
            (rec["work_mode"] or "").strip(",") or "režim neuveden",
            rec["salary"] or "mzda neuvedena"]
    print(DIM + " | ".join(m for m in meta if m) + RESET)
    print("-" * width)
    desc = (rec["description"] or "").strip() or "(bez popisu)"
    if not full and len(desc) > 2000:
        desc = desc[:2000] + f"\n{DIM}… (zkráceno, celé zobrazíš klávesou v){RESET}"
    for para in desc.split("\n"):
        print(textwrap.fill(para, width=width) if para.strip() else "")
    print("=" * width)


def ask(prompt: str, mapping: dict, required: bool) -> str | None:
    opts = "  ".join(f"{BOLD}{k}{RESET}={v}" for k, v in mapping.items())
    while True:
        raw = input(f"{prompt}\n  {opts}{'' if required else '   [Enter=přeskočit]'}\n> ").strip().lower()
        if raw in mapping:
            return mapping[raw]
        if raw == "" and not required:
            return None
        if raw in ("q", "s", "v"):
            return raw
        print(f"  {RED}neznámá volba{RESET}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default=str(DATASET))
    ap.add_argument("--labels", default=str(LABELS))
    ap.add_argument("--redo", action="store_true", help="projít i už označené")
    ap.add_argument("--only", help="jen jedno stratum (match, maybe_high, no_clear…)")
    args = ap.parse_args()

    path = Path(args.dataset)
    if not path.exists():
        print(f"{path} neexistuje — nejdřív spusť evals/build_dataset.py", file=sys.stderr)
        return 1
    recs = load(path)
    labels_path = Path(args.labels)
    labels = {r["key"]: r["gold"] for r in load(labels_path)}

    todo = [i for i, r in enumerate(recs)
            if (args.redo or r["key"] not in labels)
            and (not args.only or r["stratum"] == args.only)]
    done = len(labels)
    if not todo:
        print(f"Hotovo — označeno {done}/{len(recs)}. Spusť: python evals/run_eval.py --baseline")
        return 0

    print(f"{BOLD}Štítkování{RESET}: {len(todo)} nabídek k označení "
          f"(celkem {len(recs)}, už označeno {done})")
    print(f"{DIM}Rozhoduj se podle svého profilu. s = přeskočit, q = uložit a skončit, "
          f"v = zobrazit celý popis.{RESET}")

    for n, idx in enumerate(todo, 1):
        rec = recs[idx]
        full = False
        while True:
            show(rec, n, len(todo), full)
            a = ask("Je tahle nabídka pro tebe?", VERDICT, required=True)
            if a == "v":
                full = True
                continue
            break
        if a == "q":
            break
        if a == "s":
            continue
        gold = {"verdict": a}
        for prompt, mapping, key in [
                ("Jak moc je Python potřeba?", PYREQ, "python_requirement"),
                ("Jaká je to ve skutečnosti role?", ROLE, "role_type"),
                ("Jakou senioritu chtějí?", SENIORITY, "seniority")]:
            v = ask(prompt, mapping, required=False)
            if v == "q":
                gold = None
                break
            if v not in ("s", "v"):
                gold[key] = v
        if gold is None:
            break
        note = input("Poznámka proč (Enter = nic):\n> ").strip()
        if note:
            gold["note"] = note
        labels[rec["key"]] = gold
        save_labels(labels_path, labels, recs)

        b = rec.get("baseline") or {}
        agree = b.get("verdict") == gold["verdict"]
        mark = f"{GREEN}shoda{RESET}" if agree else f"{RED}ROZCHÁZÍ SE{RESET}"
        print(f"\n  tvůj verdikt: {COLOR[gold['verdict']]}{gold['verdict']}{RESET}"
              f"   model: {COLOR.get(b.get('verdict'), '')}{b.get('verdict')}{RESET}"
              f" ({b.get('relevance')}/100)   → {mark}")

    print(f"\nUloženo do {labels_path}. Označeno {len(labels)}/{len(recs)}.")
    done = len(labels)
    if done >= 20:
        print("Spusť vyhodnocení:  python evals/run_eval.py --baseline")
    else:
        print("Pro smysluplné metriky označ aspoň ~20 nabídek.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
