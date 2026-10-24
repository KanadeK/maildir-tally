"""Compare two quiescent Maildir snapshots without reading email headers."""

import argparse
import json
import sqlite3
from pathlib import Path

from . import __version__
from .core import ScanError, compare


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--scope", choices=["folder", "tree"], default="folder")
    parser.add_argument("--max-samples", type=int, default=20)
    parser.add_argument("--max-messages", type=int, default=1000000, help="per side")
    parser.add_argument("--max-total-bytes", type=int, default=68719476736, help="per side")
    parser.add_argument("--max-message-bytes", type=int, default=268435456)
    parser.add_argument(
        "--max-entries", type=int, default=2000000, help="directory entries per side"
    )
    parser.add_argument("--show-paths", action="store_true", help="include relative private paths")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        report = compare(
            args.left,
            args.right,
            scope=args.scope,
            max_samples=args.max_samples,
            max_messages=args.max_messages,
            max_total_bytes=args.max_total_bytes,
            max_message_bytes=args.max_message_bytes,
            max_entries=args.max_entries,
            show_paths=args.show_paths,
        )
    except (OSError, ScanError, sqlite3.Error) as error:
        code = str(error) if isinstance(error, ScanError) else "filesystem_or_scratch_error"
        report = {"schema_version": 1, "complete": False, "passed": False, "error": code}
        print(json.dumps(report) if args.json else f"Incomplete scan: {code}")
        return 2
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=True))
    else:
        print(f"Left: {report['left']['messages']} messages; right: {report['right']['messages']}")
        print(f"Missing copies: {report['missing_copies']}; extra copies: {report['extra_copies']}")
        print(f"Scope: {report['scope']}; differing groups: {report['differing_groups']}")
        if report["left"]["tmp_entries"] or report["right"]["tmp_entries"]:
            print("Temporary delivery entries were excluded; inspect JSON counts.")
        if args.show_paths:
            print(json.dumps(report["samples"], indent=2, ensure_ascii=True))
    return 0 if report["passed"] else 1
