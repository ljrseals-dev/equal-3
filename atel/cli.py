#!/usr/bin/env python3
"""
Minimal CLI for atel telemetry.

  python -m atel.cli init
  python -m atel.cli actions --search solve
  python -m atel.cli timeline
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import init_db, query_events, timeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atel", description="Local agent telemetry")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize the events database")
    p_init.add_argument("--db", type=Path, default=None)

    p_query = sub.add_parser("actions", help="Query events")
    p_query.add_argument("--search", type=str, default=None)
    p_query.add_argument("--action", type=str, default=None)
    p_query.add_argument("--limit", type=int, default=20)
    p_query.add_argument("--db", type=Path, default=None)

    p_tl = sub.add_parser("timeline", help="Show started/finished pairs")
    p_tl.add_argument("--action", type=str, default=None)
    p_tl.add_argument("--limit", type=int, default=10)
    p_tl.add_argument("--db", type=Path, default=None)

    args = parser.parse_args(argv)

    if args.cmd == "init":
        path = init_db(args.db)
        print(f"initialized {path}")
        return 0

    if args.cmd == "actions":
        rows = query_events(
            action=args.action,
            search=args.search,
            limit=args.limit,
            path=args.db,
        )
        for r in rows:
            print(json.dumps(r, default=str))
        return 0

    if args.cmd == "timeline":
        pairs = timeline(action=args.action, limit=args.limit, path=args.db)
        for p in pairs:
            print(json.dumps(p, default=str))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
