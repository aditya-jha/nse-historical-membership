"""Point-in-time index membership CLI, over the published index_membership_history.csv.

Usage:
  python -m index_history.code.pit_cli member --index "Nifty 50" --as-of 2022-06-15
  python -m index_history.code.pit_cli member --index-id 217 --as-of 2022-06-15
  python -m index_history.code.pit_cli changes --index "Nifty 50" --from 2024-01-01 --to 2024-12-31
  python -m index_history.code.pit_cli was-member --index "Nifty 50" --symbol HDFC --as-of 2023-07-14

`--csv PATH` reads another copy of the CSV (default: the one in this repo).
"""
from __future__ import annotations
import argparse
import csv
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "index_membership_history.csv"

NAME_TO_ID = {
    "Nifty 50": 217,
    "Nifty Next 50": 218,
    "Nifty 100": 219,
    "Nifty 500": 221,
    "NIFTY Midcap 150": 223,
    "Nifty Midcap 150": 223,
    "NIFTY Smallcap 250": 227,
    "Nifty Smallcap 250": 227,
}


def _date(v: str) -> date | None:
    return date.fromisoformat(v) if v else None


def load(path: Path = CSV_PATH) -> list[dict]:
    """The CSV's rows with dates parsed (valid_to None = still a member) and weightage a float."""
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["index_id"] = int(r["index_id"])
        r["valid_from"], r["valid_to"] = _date(r["valid_from"]), _date(r["valid_to"])
        r["weightage"] = float(r["weightage"]) if r["weightage"] else None
    return rows


def _resolve_index(args, rows: list[dict]) -> int:
    if args.index_id:
        return args.index_id
    if args.index:
        if args.index in NAME_TO_ID:
            return NAME_TO_ID[args.index]
        for r in rows:
            if r["index_name"].lower() == args.index.lower():
                return r["index_id"]
        sys.exit(f"unknown --index '{args.index}'. Try --index-id directly.")
    sys.exit("specify --index NAME or --index-id N")


def _active(r: dict, on: date) -> bool:
    return r["valid_from"] <= on and (r["valid_to"] is None or r["valid_to"] > on)


def cmd_member(args):
    data = load(args.csv)
    idx = _resolve_index(args, data)
    on = datetime.fromisoformat(args.as_of).date()
    rows = sorted(((r["symbol"], r["valid_from"], r["valid_to"], r["weightage"], r["source"])
                   for r in data if r["index_id"] == idx and _active(r, on)), key=lambda t: t[0])
    print(f"# {len(rows)} members of index_id={idx} on {on}")
    for sym, vf, vt, w, src in rows:
        wstr = f"{float(w):6.3f}" if w is not None else "  -  "
        print(f"  {sym:18s} {wstr}  [{vf} → {vt or 'open'}]  src={src}")


def cmd_changes(args):
    data = load(args.csv)
    idx = _resolve_index(args, data)
    a = datetime.fromisoformat(args.from_).date()
    b = datetime.fromisoformat(args.to).date()
    mine = [r for r in data if r["index_id"] == idx]
    # Inclusions: valid_from in (a, b]
    inc = sorted(((r["symbol"], r["valid_from"], r["source"]) for r in mine
                  if a < r["valid_from"] <= b), key=lambda t: (t[1], t[0]))
    # Exclusions: valid_to in (a, b]
    exc = sorted(((r["symbol"], r["valid_to"], r["source"]) for r in mine
                  if r["valid_to"] is not None and a < r["valid_to"] <= b), key=lambda t: (t[1], t[0]))
    print(f"# index_id={idx} changes between {a} and {b}")
    print(f"# Inclusions ({len(inc)}):")
    for sym, vf, src in inc:
        print(f"  + {sym:18s} {vf}  src={src}")
    print(f"# Exclusions ({len(exc)}):")
    for sym, vt, src in exc:
        print(f"  - {sym:18s} {vt}  src={src}")


def cmd_was_member(args):
    data = load(args.csv)
    idx = _resolve_index(args, data)
    on = datetime.fromisoformat(args.as_of).date()
    row = any(r["index_id"] == idx and r["symbol"] == args.symbol.upper() and _active(r, on) for r in data)
    print(f"{args.symbol.upper()} member of index_id={idx} on {on}: {'YES' if row else 'NO'}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, default=CSV_PATH, help="index_membership_history.csv to read")
    sp = p.add_subparsers(dest="cmd", required=True)

    m = sp.add_parser("member", help="list members of an index on a date")
    m.add_argument("--index", help='e.g. "Nifty 50"')
    m.add_argument("--index-id", type=int)
    m.add_argument("--as-of", required=True)
    m.set_defaults(func=cmd_member)

    c = sp.add_parser("changes", help="inclusions/exclusions in a date range")
    c.add_argument("--index")
    c.add_argument("--index-id", type=int)
    c.add_argument("--from", dest="from_", required=True)
    c.add_argument("--to", required=True)
    c.set_defaults(func=cmd_changes)

    w = sp.add_parser("was-member", help="check if a symbol was in an index on a date")
    w.add_argument("--index")
    w.add_argument("--index-id", type=int)
    w.add_argument("--symbol", required=True)
    w.add_argument("--as-of", required=True)
    w.set_defaults(func=cmd_was_member)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
