"""Command line: python -m autointel <command>"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from . import db, ingest, services


def main(argv=None):
    ap = argparse.ArgumentParser(prog="autointel")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create database")
    sd = sub.add_parser("seed", help="load synthetic demo data")
    sd.add_argument("--listings", type=int, default=600)
    sd.add_argument("--lots", type=int, default=60)
    im = sub.add_parser("import-lots", help="import auction CSV export")
    im.add_argument("file")
    im.add_argument("--source", default="copart")
    sub.add_parser("analyze", help="re-score all upcoming lots")
    sub.add_parser("alerts", help="score lots + evaluate alert rules + notify")
    v = sub.add_parser("vin", help="VIN history report")
    v.add_argument("vin")
    v.add_argument("--online", action="store_true")
    mc = sub.add_parser("crawl-marketcheck", help="pull regional listings from MarketCheck")
    mc.add_argument("--pages", type=int, default=5)
    mc.add_argument("--radius", type=int, default=150)
    mc.add_argument("--mark-removed", action="store_true", help="only after a FULL sweep of the region")
    sv = sub.add_parser("serve", help="run dashboard")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    db.init()

    if a.cmd == "init":
        print("ok")
    elif a.cmd == "seed":
        from . import seed
        with db.session() as s:
            info = seed.run(s, a.listings, a.lots)
            services.analyze_all_lots(s)
            from .alerts import rules
            rules.run(s, deliver=False)
        print(json.dumps(info, indent=2))
    elif a.cmd == "import-lots":
        from .connectors.auctions import CSVAuctionImport
        text = Path(a.file).read_text(encoding="utf-8-sig", errors="replace")
        with db.session() as s:
            n = sum(1 for d in CSVAuctionImport(a.source).lots(text=text) if ingest.upsert_lot(s, d))
            services.analyze_all_lots(s)
        print(f"imported {n} lots")
    elif a.cmd == "analyze":
        with db.session() as s:
            print(f"analyzed {services.analyze_all_lots(s)} lots")
    elif a.cmd == "alerts":
        from .alerts import rules
        with db.session() as s:
            services.analyze_all_lots(s)
            print(f"{len(rules.run(s))} new alerts")
    elif a.cmd == "vin":
        with db.session() as s:
            print(json.dumps(services.vin_report(s, a.vin, online=a.online), indent=2, default=str, ensure_ascii=False))
    elif a.cmd == "crawl-marketcheck":
        from .connectors.marketcheck import MarketCheck
        mc = MarketCheck()
        seen: set[str] = set()
        with db.session() as s:
            for p in range(a.pages):
                for d in mc.search(radius=a.radius, rows=50, start=p * 50):
                    ingest.upsert_listing(s, d)
                    seen.add(str(d["external_id"]))
            # only mark removals after a full sweep of the same query
            removed = ingest.mark_missing_as_removed(s, "marketcheck", seen) if a.mark_removed else 0
            print(f"{len(seen)} listings; marked removed {removed}")
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("autointel.web.app:app", host=a.host, port=a.port)


if __name__ == "__main__":
    main()
