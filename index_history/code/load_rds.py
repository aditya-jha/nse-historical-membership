"""Bring one index's rows in the internal `index_membership_history` table in line
with index_membership_history.csv.

The table keeps only some indices, under `nse_indices`' own ids, which differ from
this repo's registry for Microcap 250 (repo 228 is table 230; table 228 is
Smallcap 50). `--index-id` takes the table's id, and RDS_TO_CSV maps it.

The change is a diff keyed on (index_id, symbol, valid_from), the table's unique key:
delete rows the CSV lacks, insert rows the table lacks, update rows whose other
fields differ. It runs in one transaction, and a second run finds nothing to do.
`--dry-run` prints every change and writes nothing.

`tools.postgres.connection` (internal dev dependency) must be importable, e.g.
    PYTHONPATH=<checkout with tools/postgres> APP_ENV=prod \\
        python -m index_history.code.load_rds --index-id 221 --dry-run
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "index_membership_history.csv"

# table (nse_indices) id -> this repo's registry id, for the indices the table holds
RDS_TO_CSV = {217: 217, 218: 218, 219: 219, 221: 221, 223: 223, 227: 227, 230: 228}

FIELDS = ("valid_to", "weightage", "source", "source_url", "notes")


def _none(v):
    return None if v in ("", None) else v


def csv_rows(csv_index_id: int, path: Path = CSV_PATH) -> dict[tuple, dict]:
    """{(symbol, valid_from): row} for one repo index id, typed like the table."""
    out: dict[tuple, dict] = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            if int(r["index_id"]) != csv_index_id:
                continue
            key = (r["symbol"], date.fromisoformat(r["valid_from"]))
            if key in out:
                raise ValueError(f"duplicate (symbol, valid_from) in CSV: {key}")
            out[key] = {
                "valid_to": date.fromisoformat(r["valid_to"]) if r["valid_to"] else None,
                "weightage": Decimal(r["weightage"]) if r["weightage"] else None,
                "source": _none(r["source"]),
                "source_url": _none(r["source_url"]),
                "notes": _none(r["notes"]),
            }
    return out


def plan(want: dict[tuple, dict], have: dict[tuple, dict]):
    """Return (deletes, inserts, updates) as sorted lists of (key, row)."""
    deletes = sorted((k, have[k]) for k in have.keys() - want.keys())
    inserts = sorted((k, want[k]) for k in want.keys() - have.keys())
    updates = sorted(
        (k, want[k]) for k in want.keys() & have.keys()
        if any(want[k][f] != have[k][f] for f in FIELDS)
    )
    return deletes, inserts, updates


def _params(index_id, key, row):
    return {"i": index_id, "s": key[0], "vf": key[1], "vt": row["valid_to"],
            "w": row["weightage"], "src": row["source"], "url": row["source_url"],
            "n": row["notes"]}


DELETE_SQL = ("DELETE FROM index_membership_history "
              "WHERE index_id=:i AND symbol=:s AND valid_from=:vf")
INSERT_SQL = ("INSERT INTO index_membership_history "
              "(index_id, symbol, valid_from, valid_to, weightage, source, source_url, notes) "
              "VALUES (:i, :s, :vf, :vt, :w, :src, :url, :n)")
UPDATE_SQL = ("UPDATE index_membership_history SET valid_to=:vt, weightage=:w, source=:src, "
              "source_url=:url, notes=:n WHERE index_id=:i AND symbol=:s AND valid_from=:vf")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index-id", type=int, required=True, choices=sorted(RDS_TO_CSV),
                    help="nse_indices id in the table (221 = Nifty 500)")
    ap.add_argument("--dry-run", action="store_true", help="print the changes, write nothing")
    args = ap.parse_args()

    from sqlalchemy import text
    from tools.postgres.connection import engine  # internal dev dependency

    index_id = args.index_id
    want = csv_rows(RDS_TO_CSV[index_id])
    print(f"DB {engine.url.host} as {engine.url.username}; index_id={index_id}; "
          f"{len(want)} CSV rows from {CSV_PATH.name}")

    with engine.begin() as c:
        name = c.execute(text("SELECT name FROM nse_indices WHERE id=:i"), {"i": index_id}).scalar()
        with CSV_PATH.open() as f:
            csv_name = next(r["index_name"] for r in csv.DictReader(f)
                            if int(r["index_id"]) == RDS_TO_CSV[index_id])
        if (name or "").lower() != csv_name.lower():
            raise SystemExit(f"Refusing: nse_indices id={index_id} is {name!r}, CSV has {csv_name!r}")

        have = {
            (r.symbol, r.valid_from): {f: _none(getattr(r, f)) for f in FIELDS}
            for r in c.execute(text(
                "SELECT symbol, valid_from, valid_to, weightage, source, source_url, notes "
                "FROM index_membership_history WHERE index_id=:i"), {"i": index_id})
        }
        deletes, inserts, updates = plan(want, have)
        print(f"{len(have)} table rows -> {len(deletes)} delete, {len(inserts)} insert, "
              f"{len(updates)} update")
        for sql, ops in ((DELETE_SQL, deletes), (INSERT_SQL, inserts), (UPDATE_SQL, updates)):
            if ops:
                print(f"\n{sql}")
            for key, row in ops:
                print(f"  {_params(index_id, key, row)}")
                if not args.dry_run:
                    c.execute(text(sql), _params(index_id, key, row))

        if args.dry_run:
            print("\nDry run: nothing written.")
            return
        n = c.execute(text("SELECT COUNT(*) FROM index_membership_history WHERE index_id=:i"),
                      {"i": index_id}).scalar()
        if n != len(want):
            raise SystemExit(f"Rolled back: table would hold {n} rows, CSV has {len(want)}")
    print(f"Committed: index_id={index_id} now holds {len(want)} rows.")


if __name__ == "__main__":
    main()
