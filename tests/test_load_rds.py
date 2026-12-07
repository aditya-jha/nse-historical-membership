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
