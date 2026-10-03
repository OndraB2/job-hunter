#!/usr/bin/env python
"""CLI: python run_scrape.py [--source startupjobs --source jobscz] [--query django]"""
import argparse
import logging

from jobhunter import ai, db, runner
from jobhunter.matcher import analyze
from jobhunter.scrapers import SCRAPERS


def main() -> None:
    p = argparse.ArgumentParser(description="Stáhne nabídky práce z českých portálů.")
    p.add_argument("--source", action="append", choices=list(SCRAPERS), help="zdroj (lze opakovat)")
    p.add_argument("--query", action="append", help="hledaný výraz (výchozí z config.py)")
    p.add_argument("--rescore", action="store_true", help="jen přepočítat skóre z DB (po změně config.py)")
    p.add_argument("--refetch", action="store_true",
                   help="znovu stáhnout detail aktivních nabídek (po opravě scraperu), pak AI")
    p.add_argument("--ai", action="store_true", help="jen AI hodnocení nehodnocených nabídek (bez scrapingu)")
    p.add_argument("--ai-redo", action="store_true", help="znovu AI ohodnotit vše (např. po změně profile.md)")
    p.add_argument("--limit", type=int, default=None, help="max počet nabídek pro --ai/--ai-redo")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.rescore:
        db.init()
        print(f"Přepočítáno {db.rescore(analyze)} nabídek.")
        return
    if args.refetch:
        runner.refetch_details(args.source)
        if ai.enabled():
            ai.assess_pending()
        return
    if args.ai or args.ai_redo:
        if not ai.enabled():
            p.error("chybí OPENAI_API_KEY (dej ho do .env)")
        db.init()
        ai.assess_pending(limit=args.limit or 10_000, redo=args.ai_redo)
        return
    results = runner.run(args.source, args.query)
    print("\nHotovo:")
    for name, r in results.items():
        print(f"  {name:12} {r}")


if __name__ == "__main__":
    main()
