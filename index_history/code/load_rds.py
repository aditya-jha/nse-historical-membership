"""Bring one index's rows in the internal `index_membership_history` table in line
with index_membership_history.csv.

The table keeps only some indices, under `nse_indices`' own ids, which differ from
this repo's registry for Microcap 250 (repo 228 is table 230; table 228 is
Smallcap 50). `--index-id` takes the table's id, and RDS_TO_CSV maps it.

The change is a diff keyed on (index_id, symbol, valid_from), the table's unique key:
delete rows the CSV lacks, insert rows the table lacks, update rows whose other
fields differ. It runs in one transaction, and a second run finds nothing to do.
`--dry-run` prints every change and writes nothing. `--emit-sql FILE` also writes the
plan as one guarded SQL transaction, for a numbered migration someone else applies.

`tools.postgres.connection` (internal dev dependency) must be importable, e.g.
    PYTHONPATH=<checkout with tools/postgres> APP_ENV=prod \\
        python -m index_history.code.load_rds --index-id 221 --dry-run
"""
from __future__ import annotations

import argparse
import csv
import hashlib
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


TABLE = "public.index_membership_history"
# The same text, built in Python and in SQL, so the file can check the table it meets. Each
# field is written as <length>:<value>, so no value can run into its neighbour.
_FIELDS_SQL = ("symbol", "valid_from::text", "coalesce(valid_to::text, '')", "coalesce(weightage::text, '')",
               "coalesce(source, '')", "coalesce(source_url, '')", "coalesce(notes, '')")
CHECKSUM_SQL = (
    "md5(coalesce(string_agg(concat("
    + ", ".join(f"length({f}), ':', {f}" for f in _FIELDS_SQL)
    + "), '' ORDER BY symbol COLLATE \"C\", valid_from), ''))"
)


def checksum(rows: dict[tuple, dict]) -> str:
    """Python twin of CHECKSUM_SQL ('' and NULL read alike, as plan() reads them)."""
    s = lambda v: "" if v is None else str(v)  # noqa: E731
    text = "".join(f"{len(v)}:{v}"
                   for (sym, vf), r in sorted(rows.items(), key=lambda kv: (kv[0][0].encode(), kv[0][1]))
                   for v in (sym, vf.isoformat(), s(r["valid_to"]), s(r["weightage"]), s(r["source"]),
                             s(r["source_url"]), s(r["notes"])))
    return hashlib.md5(text.encode()).hexdigest()


def _lit(v, cast: str) -> str:
    if v is None:
        return f"NULL::{cast}"
    return "'" + str(v).replace("'", "''") + f"'::{cast}"


def _row_sql(key, row) -> str:
    return (f"({_lit(key[0], 'varchar')}, {_lit(key[1], 'date')}, {_lit(row['valid_to'], 'date')}, "
            f"{_lit(row['weightage'], 'numeric')}, {_lit(row['source'], 'varchar')}, "
            f"{_lit(row['source_url'], 'text')}, {_lit(row['notes'], 'text')})")


def emit_sql(index_id: int, have: dict, want: dict, deletes, inserts, updates, header: str) -> str:
    """One transaction that applies the plan only to the table it was built from.

    Table already at the CSV: does nothing. Table as planned from: applies the plan and
    checks the result equals the CSV. Anything else: raises, so nothing changes.
    """
    pre_n, pre_h, post_n, post_h = len(have), checksum(have), len(want), checksum(want)
    cols = "(symbol, valid_from, valid_to, weightage, source, source_url, notes)"
    state = f"SELECT count(*), {CHECKSUM_SQL} INTO n, h FROM {TABLE} WHERE index_id = {index_id};"
    out = [header.rstrip("\n"), "", "BEGIN;", "",
           "-- No other writer may change the table between the check below and the commit.",
           f"LOCK TABLE {TABLE} IN SHARE ROW EXCLUSIVE MODE;", "", "DO $reload$", "DECLARE n bigint; h text; k bigint;",
           "BEGIN", f"    {state}",
           f"    IF n = {post_n} AND h = '{post_h}' THEN",
           f"        RAISE NOTICE 'index {index_id} already holds the CSV ({post_n} rows); nothing to do';",
           "        RETURN;", "    END IF;",
           f"    IF n <> {pre_n} OR h <> '{pre_h}' THEN",
           f"        RAISE EXCEPTION 'index {index_id} holds % rows (checksum %), not the {pre_n} rows "
           f"({pre_h}) this plan was built from; regenerate it', n, h;",
           "    END IF;", ""]
    if deletes:
        out += [f"    DELETE FROM {TABLE} t USING (VALUES",
                ",\n".join(f"        ({_lit(k[0], 'varchar')}, {_lit(k[1], 'date')})" for k, _ in deletes),
                "    ) AS d(symbol, valid_from)",
                f"    WHERE t.index_id = {index_id} AND t.symbol = d.symbol AND t.valid_from = d.valid_from;",
                "    GET DIAGNOSTICS k = ROW_COUNT;",
                f"    IF k <> {len(deletes)} THEN RAISE EXCEPTION 'deleted % rows, planned {len(deletes)}', k; END IF;",
                ""]
    if inserts:
        out += [f"    INSERT INTO {TABLE} (index_id, symbol, valid_from, valid_to, weightage, source, source_url, notes)",
                f"    SELECT {index_id}, v.* FROM (VALUES",
                ",\n".join(f"        {_row_sql(k, r)}" for k, r in inserts),
                f"    ) AS v{cols};",
                "    GET DIAGNOSTICS k = ROW_COUNT;",
                f"    IF k <> {len(inserts)} THEN RAISE EXCEPTION 'inserted % rows, planned {len(inserts)}', k; END IF;",
                ""]
    if updates:
        out += [f"    UPDATE {TABLE} t SET valid_to = u.valid_to, weightage = u.weightage, source = u.source,",
                "           source_url = u.source_url, notes = u.notes",
                "      FROM (VALUES",
                ",\n".join(f"        {_row_sql(k, r)}" for k, r in updates),
                f"    ) AS u{cols}",
                f"    WHERE t.index_id = {index_id} AND t.symbol = u.symbol AND t.valid_from = u.valid_from;",
                "    GET DIAGNOSTICS k = ROW_COUNT;",
                f"    IF k <> {len(updates)} THEN RAISE EXCEPTION 'updated % rows, planned {len(updates)}', k; END IF;",
                ""]
    out += [f"    {state}",
            f"    IF n <> {post_n} OR h <> '{post_h}' THEN",
            f"        RAISE EXCEPTION 'after the plan index {index_id} holds % rows (checksum %), "
            f"not the CSV''s {post_n} ({post_h})', n, h;",
            "    END IF;", "END", "$reload$;", "", "COMMIT;", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index-id", type=int, required=True, choices=sorted(RDS_TO_CSV),
                    help="nse_indices id in the table (221 = Nifty 500)")
    ap.add_argument("--dry-run", action="store_true", help="print the changes, write nothing")
    ap.add_argument("--emit-sql", type=Path, metavar="FILE",
                    help="write the plan as one guarded SQL transaction to FILE; write nothing to the DB")
    args = ap.parse_args()
    args.dry_run = args.dry_run or bool(args.emit_sql)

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

        if args.emit_sql:
            header = (f"-- Generated by: python -m index_history.code.load_rds --index-id {index_id} --emit-sql\n"
                      f"-- From {CSV_PATH.name} (sha256 {hashlib.sha256(CSV_PATH.read_bytes()).hexdigest()[:16]}) "
                      f"and the table as read by {engine.url.username}.\n"
                      f"-- Plan: {len(deletes)} delete, {len(inserts)} insert, {len(updates)} update; "
                      f"{len(have)} rows -> {len(want)} rows.\n")
            args.emit_sql.write_text(emit_sql(index_id, have, want, deletes, inserts, updates, header))
            print(f"\nWrote {args.emit_sql}")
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
