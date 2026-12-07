"""load_rds: the table diff, and the table-id -> CSV-id mapping (no database needed)."""
from datetime import date

from index_history.code import load_rds


def _row(vt=None, src="press_release"):
    return {"valid_to": vt, "weightage": None, "source": src, "source_url": None, "notes": None}


def test_plan_classifies_and_is_idempotent():
    have = {("OLD", date(2014, 1, 1)): _row(date(2019, 3, 29), "snapshot_floor"),
            ("KEEP", date(2018, 4, 2)): _row(),
            ("MOVE", date(2018, 4, 2)): _row()}
    want = {("KEEP", date(2018, 4, 2)): _row(),
            ("MOVE", date(2018, 4, 2)): _row(date(2020, 6, 26)),
            ("NEW", date(2021, 3, 31)): _row()}
    deletes, inserts, updates = load_rds.plan(want, have)
    assert [k[0] for k, _ in deletes] == ["OLD"]
    assert [k[0] for k, _ in inserts] == ["NEW"]
    assert [(k[0], r["valid_to"]) for k, r in updates] == [("MOVE", date(2020, 6, 26))]
    assert load_rds.plan(want, want) == ([], [], [])


def test_microcap_maps_to_table_id_230_not_228():
    # repo 228 is Microcap 250; table 228 is Smallcap 50, so it must never be written as 228
    assert load_rds.RDS_TO_CSV[230] == 228
    assert 228 not in load_rds.RDS_TO_CSV
    rows = load_rds.csv_rows(load_rds.RDS_TO_CSV[221])
    assert ("ICICILIFE", date(2017, 3, 31)) in rows and len(rows) > 500


def test_emit_sql_guards_on_both_checksums():
    have = {("OLD", date(2014, 1, 1)): _row(date(2019, 3, 29), "snapshot_floor")}
    want = {("NEW", date(2021, 3, 31)): _row()}
    sql = load_rds.emit_sql(221, have, want, *load_rds.plan(want, have), header="-- t")
    assert f"IF n = 1 AND h = '{load_rds.checksum(want)}'" in sql      # already applied: no-op
    assert f"IF n <> 1 OR h <> '{load_rds.checksum(have)}'" in sql     # anything else: refuse
    assert "('OLD'::varchar, '2014-01-01'::date)" in sql
    assert "deleted % rows, planned 1" in sql and "inserted % rows, planned 1" in sql
    # '' and NULL read alike, as plan() reads them
    assert load_rds.checksum({("A", date(2020, 1, 1)): {**_row(), "notes": None}}) == \
        load_rds.checksum({("A", date(2020, 1, 1)): {**_row(), "notes": ""}})


def test_checksum_tells_apart_values_that_share_a_separator():
    a = {("A", date(2020, 1, 1)): {**_row(), "source_url": "a|b", "notes": "c"}}
    b = {("A", date(2020, 1, 1)): {**_row(), "source_url": "a", "notes": "b|c"}}
    assert load_rds.checksum(a) != load_rds.checksum(b)
