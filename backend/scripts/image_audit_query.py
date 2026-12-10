#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CLI for querying the image audit trail for specific scholarships.

Usage:
    SCHOLARZONE_DATABASE_URL=... python -m backend.scripts.image_audit_query --ids 14,130,554
    SCHOLARZONE_DATABASE_URL=... python -m backend.scripts.image_audit_query --ids 14 --since-id 0
    SCHOLARZONE_DATABASE_URL=... python -m backend.scripts.image_audit_query --all --limit 50
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine, text


COLUMNS = (
    "id", "scholarship_id", "changed_at_utc", "changed_fields",
    "writer_context", "application_name", "client_addr", "transaction_id"
)


def parse_ids(raw: str) -> list[int]:
    out: list[int] = []
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            out.append(int(chunk))
        except ValueError:
            sys.exit(f"ERROR: {chunk!r} is not an integer id")
    if not out:
        sys.exit("ERROR: no ids given")
    return out


def shorten(value, limit: int = 96) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def main() -> int:
    ap = argparse.ArgumentParser(description="Query image audit trail")
    ap.add_argument("--ids", help="comma-separated scholarship ids")
    ap.add_argument("--all", action="store_true", help="show all audit entries (recent first)")
    ap.add_argument("--since-id", type=int, default=0, help="only rows with id greater than this")
    ap.add_argument("--limit", type=int, default=100, help="max rows to return (default 100)")
    ap.add_argument("--json", action="store_true", help="output as JSON")
    args = ap.parse_args()

    if not args.ids and not args.all:
        ap.error("Either --ids or --all is required")

    DATABASE_URL = os.environ.get("SCHOLARZONE_DATABASE_URL", "")
    if not DATABASE_URL:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set", file=sys.stderr)
        return 1
    if DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as c:
            total = c.execute(text("SELECT count(*) FROM scholarship_image_audit")).scalar()
            high = c.execute(text("SELECT coalesce(max(id), 0) FROM scholarship_image_audit")).scalar()
            
            if args.json:
                output = {
                    "total_rows": total,
                    "highest_id": high,
                    "entries": []
                }
            else:
                print("=" * 78)
                print("IMAGE AUDIT QUERY (read-only)")
                print("=" * 78)
                print(f"  audit rows in table : {total}")
                print(f"  highest audit id    : {high}")
                if args.ids:
                    ids = parse_ids(args.ids)
                    print(f"  ids requested       : {ids}")
                else:
                    print(f"  mode                : all (recent first, limit={args.limit})")
                print(f"  since_id            : {args.since_id}")
                print()

            if args.ids:
                ids = parse_ids(args.ids)
                placeholders = ",".join([":id" + str(i) for i in range(len(ids))])
                params = {f"id{i}": id_val for i, id_val in enumerate(ids)}
                params["since"] = args.since_id
                
                rows = c.execute(text(f"""
                    SELECT id, scholarship_id, changed_at_utc, changed_fields,
                           writer_context, application_name, client_addr, transaction_id
                    FROM scholarship_image_audit
                    WHERE scholarship_id IN ({placeholders})
                    AND id > :since
                    ORDER BY id
                """), params).all()
            else:
                rows = c.execute(text("""
                    SELECT id, scholarship_id, changed_at_utc, changed_fields,
                           writer_context, application_name, client_addr, transaction_id
                    FROM scholarship_image_audit
                    WHERE id > :since
                    ORDER BY id DESC
                    LIMIT :limit
                """), {"since": args.since_id, "limit": args.limit}).all()

            if not rows:
                msg = "NO audit rows found"
                if args.ids:
                    msg += " for these ids" + (" above the requested id" if args.since_id else "")
                else:
                    msg += f" above id {args.since_id}"
                if args.json:
                    print(json.dumps(output, indent=2))
                else:
                    print(f"  {msg}")
                return 0

            if args.ids:
                by_id: dict[int, list] = {}
                for r in rows:
                    by_id.setdefault(r[1], []).append(r)
                
                for sid in ids:
                    mine = by_id.get(sid, [])
                    if args.json:
                        for r in mine:
                            d = dict(zip(COLUMNS, r))
                            output["entries"].append(d)
                    else:
                        print(f"  --- id {sid}: {len(mine)} audit row(s) ---")
                        for r in mine:
                            d = dict(zip(COLUMNS, r))
                            print(f"    audit_id={d['id']}  at={d['changed_at_utc']}  txn={d['transaction_id']}")
                            print(f"      changed_fields : {shorten(d['changed_fields'], 160)}")
                            print(f"      writer_context : {d['writer_context']!r}")
                            print(f"      application    : {shorten(d['application_name'], 48)!r}"
                                  f"  client_addr={shorten(d['client_addr'], 40)!r}")
                        print()
                
                if not args.json:
                    contexts: dict[str, int] = {}
                    for r in rows:
                        key = r[4] if r[4] else "unknown"
                        contexts[str(key)] = contexts.get(str(key), 0) + 1
                    print(f"  writer_context tally: {contexts}")
            else:
                if args.json:
                    for r in rows:
                        d = dict(zip(COLUMNS, r))
                        output["entries"].append(d)
                else:
                    for r in rows:
                        d = dict(zip(COLUMNS, r))
                        print(f"  audit_id={d['id']}  scholarship_id={d['scholarship_id']}  at={d['changed_at_utc']}  txn={d['transaction_id']}")
                        print(f"    changed_fields : {shorten(d['changed_fields'], 160)}")
                        print(f"    writer_context : {d['writer_context']!r}")
                        print(f"    application    : {shorten(d['application_name'], 48)!r}"
                              f"  client_addr={shorten(d['client_addr'], 40)!r}")
            
            if args.json:
                print(json.dumps(output, indent=2))
            return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
