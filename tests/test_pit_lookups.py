"""Smoke tests: every famous transition in NSE history must reconcile.

Run from the repo root:

    python -m pytest tests/

These are the same 13 cases the validator's "famous transitions" gate uses.
A failure here means the published CSV no longer reflects ground truth.
"""
from __future__ import annotations
from datetime import date
from pathlib import Path

import json

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
INDEX_CSV = ROOT / "index_history" / "data" / "index_membership_history.csv"
FNO_CSV = ROOT / "fno_history" / "data" / "fno_membership_history.csv"
SNAPSHOT_DIR = ROOT / "index_history" / "data" / "current_snapshot"
RENAMES_JSON = ROOT / "index_history" / "data" / "manual_overrides" / "symbol_renames.json"


@pytest.fixture(scope="module")
def idx() -> pd.DataFrame:
    return pd.read_csv(INDEX_CSV, parse_dates=["valid_from", "valid_to"])


@pytest.fixture(scope="module")
def fno() -> pd.DataFrame:
    return pd.read_csv(FNO_CSV, parse_dates=["valid_from", "valid_to"])


def _is_member(df: pd.DataFrame, index_name: str, symbol: str, on: date) -> bool:
    on_ts = pd.Timestamp(on)
    sub = df[(df.index_name == index_name) & (df.symbol == symbol)]
    return bool(((sub.valid_from <= on_ts) & (sub.valid_to.isna() | (sub.valid_to > on_ts))).any())


# (description, index_name, symbol, on_date, expected_member?)
FAMOUS = [
    ("HDFC absent post-merger",                          "Nifty 50",  "HDFC",       date(2023, 7, 14), False),
    ("HDFCBANK still in Nifty 50 on merger day",         "Nifty 50",  "HDFCBANK",   date(2023, 7, 14), True),
    ("SHRIRAMFIN added 2024-03-28",                      "Nifty 50",  "SHRIRAMFIN", date(2024, 3, 28), True),
    ("UPL excluded 2024-03-28",                          "Nifty 50",  "UPL",        date(2024, 3, 28), False),
    ("BPCL was member on 2022-01-01",                    "Nifty 50",  "BPCL",       date(2022, 1, 1),  True),
    ("ETERNAL (was ZOMATO) joined Nifty 50 in Mar 2025", "Nifty 50",  "ETERNAL",    date(2025, 4, 1),  True),
    ("ETERNAL not in Nifty 50 pre-Mar 2025",             "Nifty 50",  "ETERNAL",    date(2024, 12, 31), False),
    ("INDIGO joined Nifty 50 on 2025-09-30",             "Nifty 50",  "INDIGO",     date(2025, 10, 1), True),
    ("MAXHEALTH joined Nifty 50 on 2025-09-30",          "Nifty 50",  "MAXHEALTH",  date(2025, 10, 1), True),
    ("HEROMOTOCO excluded from Nifty 50 on 2025-09-30",  "Nifty 50",  "HEROMOTOCO", date(2025, 10, 1), False),
    ("INDUSINDBK excluded from Nifty 50 on 2025-09-30",  "Nifty 50",  "INDUSINDBK", date(2025, 10, 1), False),
    ("ATGL (was ADANIGAS) member of Nifty 500 in 2021",  "Nifty 500", "ATGL",       date(2021, 6, 1),  True),
    # Symbols are stored canonically (terminal name in the rename chain): LTI → LTIM (2022)
    # → LTM (2026). MINDTREE was absorbed by LTI: a merger, so it keeps its own symbol.
    ("LTM (was LTI) member of Nifty 500 in 2022",        "Nifty 500", "LTM",        date(2022, 12, 31), True),
    ("LTM (was LTI) stays in Nifty IT when MINDTREE leaves", "Nifty IT", "LTM",     date(2022, 9, 30), True),
    ("MINDTREE in Nifty IT until 2022-09-30",            "Nifty IT",  "MINDTREE",   date(2022, 9, 29), True),
    ("MINDTREE out of Nifty IT from 2022-09-30",         "Nifty IT",  "MINDTREE",   date(2022, 9, 30), False),
    ("ICICILIFE (was ICICIPRULI) member of Nifty 500 in 2018", "Nifty 500", "ICICILIFE", date(2018, 6, 1), True),
    ("HEGAM (was HEG) member of Nifty 500 in 2019",      "Nifty 500", "HEGAM",      date(2019, 6, 1),  True),
    # An exclusion for a delisting/merger/demerger ends the interval on its effective
    # date; it must not erase the membership before it (footnote-marked PR rows).
    ("ADANIPOWER in Nifty 500 until its 2020-09-25 exclusion", "Nifty 500", "ADANIPOWER", date(2020, 9, 24), True),
    ("ADANIPOWER out of Nifty 500 from 2020-09-25",      "Nifty 500", "ADANIPOWER", date(2020, 9, 25), False),
    ("MINDTREE in Nifty 500 before its 2022-09-30 exclusion", "Nifty 500", "MINDTREE", date(2021, 6, 1), True),
    ("HEXAWARE in Nifty 500 before its 2020 delisting exclusion", "Nifty 500", "HEXAWARE", date(2020, 6, 1), True),
    ("SHILPAMED stays in Nifty 500 when NSE reverses its Mar-2020 exclusion", "Nifty 500", "SHILPAMED", date(2020, 4, 15), True),
    # Sector repairs (each was wrong before the 2026-12 rebuild).
    ("OIL not in Nifty Energy before the 10→40 change", "Nifty Energy", "OIL", date(2024, 12, 30), False),
    ("OIL in Nifty Energy from 2024-12-31",              "Nifty Energy", "OIL", date(2024, 12, 31), True),
    ("UNIONBANK in Nifty Bank from 2025-12-31",          "Nifty Bank", "UNIONBANK", date(2025, 12, 31), True),
    ("GAYAPROJ in Nifty 500 until June: the March 2020 change was deferred", "Nifty 500", "GAYAPROJ", date(2020, 6, 25), True),
    ("FLUOROCHEM not in Nifty Smallcap 250 before 2020-06-26", "Nifty Smallcap 250", "FLUOROCHEM", date(2020, 6, 25), False),
    ("GAIL in Nifty CPSE until 2018-10-26 (a scanned release)", "Nifty CPSE", "GAIL", date(2018, 10, 25), True),
    ("NTPC not in Nifty CPSE before 2018-10-26",         "Nifty CPSE", "NTPC", date(2018, 10, 25), False),
    ("NTPC in Nifty CPSE from 2018-10-26",               "Nifty CPSE", "NTPC", date(2018, 10, 26), True),
    ("TATASTEEL in Nifty Alpha 50 from 2016-10-24, not 11-15", "Nifty Alpha 50", "TATASTEEL", date(2016, 10, 24), True),
    ("SOBHA stays in Nifty Realty: its exclusion was revoked", "Nifty Realty", "SOBHA", date(2021, 10, 1), True),
    ("EMBASSY never joined Nifty Realty: revoked",       "Nifty Realty", "EMBASSY", date(2021, 10, 1), False),
    ("CUB in Nifty Private Bank from 2021-09-30",        "Nifty Private Bank", "CUB", date(2021, 9, 30), True),
    ("TIPSMUSIC (was TIPSINDLTD) in Nifty Media in 2024", "Nifty Media", "TIPSMUSIC", date(2024, 6, 1), True),
    ("AEGISLOG (was AEGISCHEM) in Nifty Oil & Gas in 2023", "Nifty Oil & Gas", "AEGISLOG", date(2023, 6, 1), True),
    # The review announced on 2026-12-11.
    ("HEGAM in Nifty 500 until 2026-12-31",              "Nifty 500", "HEGAM", date(2026, 12, 30), True),
    ("HEGAM out of Nifty 500 from 2026-12-31",           "Nifty 500", "HEGAM", date(2026, 12, 31), False),
    ("DHOOTTRANS not in Nifty 500 before 2026-12-31",    "Nifty 500", "DHOOTTRANS", date(2026, 12, 30), False),
    ("DHOOTTRANS in Nifty 500 from 2026-12-31",          "Nifty 500", "DHOOTTRANS", date(2026, 12, 31), True),
    ("FCONSUMER excluded once by two PRs for 2021-09-30", "Nifty 500", "FCONSUMER", date(2021, 6, 1), True),
]


@pytest.mark.parametrize("desc,index_name,symbol,on,expected", FAMOUS)
def test_famous_transition(idx, desc, index_name, symbol, on, expected):
    actual = _is_member(idx, index_name, symbol, on)
    assert actual == expected, f"{desc}: expected={expected}, got={actual}"


def test_nifty50_size_today(idx):
    """Nifty 50 must have exactly 50 currently-open intervals."""
    open_today = idx[(idx.index_name == "Nifty 50") & idx.valid_to.isna()]
    assert len(open_today) == 50, f"Nifty 50 has {len(open_today)} open intervals, expected 50"


def test_fno_known_introductions(fno):
    """F&O introductions that are publicly documented and must reconcile."""
    cases = [
        ("ZOMATO",     date(2024, 11, 29), True),   # NSE/FAOP/65295
        ("JIOFIN",     date(2024, 11, 29), True),
        ("HDIL",       date(2018, 4, 28),  False),  # excluded 2018-04-27
    ]
    for sym, on, expected in cases:
        on_ts = pd.Timestamp(on)
        sub = fno[fno.symbol == sym]
        is_member = bool(((sub.valid_from <= on_ts) & (sub.valid_to.isna() | (sub.valid_to > on_ts))).any())
        assert is_member == expected, f"{sym} F&O on {on}: expected={expected}, got={is_member}"


def test_csv_has_expected_columns(idx, fno):
    assert set(idx.columns) >= {"index_id", "index_name", "symbol", "valid_from", "valid_to"}
    assert set(fno.columns) >= {"symbol", "valid_from", "valid_to"}


def test_members_match_current_snapshot(idx):
    """On the day NSE's current list was fetched, our members must be that list. (Open
    intervals are not the same: the file also holds changes NSE has announced for later.) A symbol missing from the current list is usually a rename
    that symbol_renames.json does not know yet, so the failure names it."""
    manifest = pd.read_csv(SNAPSHOT_DIR / "_manifest.csv")
    day = pd.Timestamp(manifest.fetched_on.max())
    problems = []
    for index_id, slug in zip(manifest.index_id, manifest.slug):
        snap = set(pd.read_csv(SNAPSHOT_DIR / f"{slug}.csv").symbol.str.upper().str.strip())
        snap = {s for s in snap if not s.startswith(("DUMMY", "TEMP"))}
        open_now = set(idx[(idx.index_id == index_id) & (idx.valid_from <= day)
                           & (idx.valid_to.isna() | (idx.valid_to > day))].symbol)
        if open_now - snap:
            problems.append(f"{slug}: ours but not in current list {sorted(open_now - snap)}")
        if snap - open_now:
            problems.append(f"{slug}: in current list but not ours {sorted(snap - open_now)}")
    assert not problems, "\n".join(problems)


def test_no_renamed_away_symbol_in_csv(idx):
    """A symbol renamed in symbol_renames.json must appear only under its new name."""
    renames = json.loads(RENAMES_JSON.read_text())["renames"]
    old = {r["old"].upper() for r in renames if r["old"].upper() != r["new"].upper()}
    stale = sorted(old & set(idx.symbol))
    assert not stale, f"renamed-away symbols still in the CSV: {stale}"
