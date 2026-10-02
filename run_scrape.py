#!/usr/bin/env python
"""CLI: python run_scrape.py [--source startupjobs --source jobscz] [--query django]"""
import argparse
import logging

from jobhunter import db, runner
from jobhunter.matcher import analyze
from jobhunter.scrapers import SCRAPERS


def main() -> None:
    p = argparse.ArgumentParser(description="Stáhne nabídky práce z českých portálů.")
    p.add_argument("--source", action="append", choices=list(SCRAPERS), help="zdroj (lze opakovat)")
    p.add_argument("--query", action="append", help="hledaný výraz (výchozí z config.py)")
    p.add_argument("--rescore", action="store_true", help="jen přepočítat skóre z DB (po změně config.py)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.rescore:
        db.init()
        print(f"Přepočítáno {db.rescore(analyze)} nabídek.")
        return
    results = runner.run(args.source, args.query)
    print("\nHotovo:")
    for name, r in results.items():
        print(f"  {name:12} {r}")


if __name__ == "__main__":
    main()
