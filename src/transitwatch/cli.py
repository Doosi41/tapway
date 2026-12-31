import argparse
import json
from datetime import date

from .analysis import analyze
from .briefing import briefing, render
from .config import Settings
from .domain import Service
from .sources import sync
from .storage import database


def main():
    parser = argparse.ArgumentParser(prog="transitwatch")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("server")
    sub.add_parser("briefing")
    fetch = sub.add_parser("sync")
    fetch.add_argument("--days", type=int, default=90)
    scan = sub.add_parser("analyze")
    scan.add_argument("--service", type=Service)
    scan.add_argument("--start", type=date.fromisoformat)
    scan.add_argument("--end", type=date.fromisoformat)
    settings = Settings()
    args = parser.parse_args()
    if args.command == "server":
        from .server import create_server

        create_server(settings).run(transport="stdio")
        return
    with database(settings) as db:
        if args.command == "sync":
            status = sync(db, settings, days=args.days)
            print(json.dumps(status, indent=2))
            if status["status"] == "failed":
                raise SystemExit(1)
        else:
            if args.command == "analyze":
                analyze(db, settings, args.service, args.start, args.end)
            print(render(briefing(db)))
