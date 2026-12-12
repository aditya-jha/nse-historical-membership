"""F&O membership point-in-time CLI, over the published fno_membership_history.csv.

Usage:
  python -m fno_history.code.pit_cli members --as-of 2022-06-15
  python -m fno_history.code.pit_cli was-fno --symbol HDIL --as-of 2018-04-26
  python -m fno_history.code.pit_cli was-fno --symbol HDIL --as-of 2018-04-28
  python -m fno_history.code.pit_cli changes --from 2024-01-01 --to 2024-12-31

`--csv PATH` reads another copy of the CSV (default: the one in this repo).
"""
from __future__ import annotations
import argparse
import csv
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "fno_membership_history.csv"


def _date(v: str) -> date | None:
    return date.fromisoformat(v) if v else None


def load(path: Path = CSV_PATH) -> list[dict]:
    """The CSV's rows with dates parsed (valid_to None = still an F&O member)."""
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["valid_from"], r["valid_to"] = _date(r["valid_from"]), _date(r["valid_to"])
        r["circular_no"] = r["circular_no"] or None
    return rows


def _active(r: dict, on: date) -> bool:
    return r["valid_from"] <= on and (r["valid_to"] is None or r["valid_to"] > on)


def cmd_members(args):
    on = datetime.fromisoformat(args.as_of).date()
    rows = sorted(((r["symbol"], r["valid_from"], r["valid_to"], r["circular_no"])
                   for r in load(args.csv) if _active(r, on)), key=lambda t: t[0])
    print(f"# {len(rows)} F&O members on {on}")
    for s, vf, vt, cn in rows:
        print(f"  {s:18s}  [{vf} → {vt or 'open'}]  {cn or ''}")


def cmd_was(args):
    on = datetime.fromisoformat(args.as_of).date()
    sym = args.symbol.upper()
    mine = [r for r in load(args.csv) if r["symbol"] == sym]
    row = next(((r["valid_from"], r["valid_to"], r["circular_no"]) for r in mine if _active(r, on)), None)
    if row:
        print(f"{args.symbol.upper()} F&O member on {on}: YES "
              f"[interval {row[0]} → {row[1] or 'open'}, {row[2] or ''}]")
    else:
        hist = sorted((r["valid_from"], r["valid_to"]) for r in mine)
        print(f"{args.symbol.upper()} F&O member on {on}: NO")
        if hist:
            print(f"  All known intervals: {hist}")


def cmd_changes(args):
    a = datetime.fromisoformat(args.from_).date()
    b = datetime.fromisoformat(args.to).date()
    data = load(args.csv)
    added = sorted(((r["symbol"], r["valid_from"], r["circular_no"]) for r in data
                    if a < r["valid_from"] <= b), key=lambda t: (t[1], t[0]))
    removed = sorted(((r["symbol"], r["valid_to"], r["circular_no"]) for r in data
                      if r["valid_to"] is not None and a < r["valid_to"] <= b), key=lambda t: (t[1], t[0]))
    print(f"# F&O changes between {a} and {b}")
    print(f"# Introductions ({len(added)}):")
    for s, d, cn in added:
        print(f"  + {s:18s} {d}  {cn or ''}")
    print(f"# Exclusions ({len(removed)}):")
    for s, d, cn in removed:
        print(f"  - {s:18s} {d}  {cn or ''}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, default=CSV_PATH, help="fno_membership_history.csv to read")
    sp = p.add_subparsers(dest="cmd", required=True)

    m = sp.add_parser("members"); m.add_argument("--as-of", required=True); m.set_defaults(func=cmd_members)
    w = sp.add_parser("was-fno"); w.add_argument("--symbol", required=True); w.add_argument("--as-of", required=True); w.set_defaults(func=cmd_was)
    c = sp.add_parser("changes"); c.add_argument("--from", dest="from_", required=True); c.add_argument("--to", required=True); c.set_defaults(func=cmd_changes)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
