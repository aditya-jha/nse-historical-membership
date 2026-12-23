"""F&O build rules — each test pins a bug found in the 2026-10-09 reconciliation of the
published CSV against NSE's live F&O list (fo_mktlots.csv)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from fno_history.code import build_history
from fno_history.code.build_history import build_intervals, canon
from fno_history.code.fetch_circulars import is_relevant
from fno_history.code.parse_circulars import SYMBOL_ROW_PATTERNS, WITHDRAWN_REF

FNO_CSV = Path(__file__).resolve().parent.parent / "fno_history" / "data" / "fno_membership_history.csv"


def _ev(kind, eff, *syms, circ=None):
    return {"kind": kind, "effective_date": eff, "symbols": list(syms), "circular_no": circ}


def _member(intervals, sym, d):
    d = date.fromisoformat(d)
    return any(r["symbol"] == sym and r["valid_from"] <= d and (r["valid_to"] is None or r["valid_to"] > d)
               for r in intervals)


def test_withdrawal_cancels_announced_introduction():
    # GLAND / CASTROLIND: introduced for 2025-01-31, withdrawn before it took effect
    iv = build_intervals([_ev("introduction", "2025-01-31", "GLAND", "CASTROLIND"),
                          _ev("withdrawal", "2025-01-31", "GLAND", "CASTROLIND")])
    assert iv == []


def test_withdrawal_before_its_introduction_suppresses_it():
    iv = build_intervals([_ev("withdrawal", "2025-05-30", "FSL"),
                          _ev("introduction", "2025-05-30", "FSL")])
    assert iv == []


def test_same_date_reannouncement_is_not_a_zero_length_interval():
    iv = build_intervals([_ev("introduction", "2021-01-01", "AARTIIND"),
                          _ev("introduction", "2021-01-01", "AARTIIND", "ALKEM")])
    assert [r["symbol"] for r in iv if r["symbol"] == "AARTIIND"] == ["AARTIIND"]
    assert all(r["valid_to"] is None or r["valid_to"] > r["valid_from"] for r in iv)


def test_exclusion_under_new_name_closes_old_name_interval():
    # PVR (2017) was renamed PVRINOX; the 2025 exclusion names PVRINOX
    assert canon("PVR") == "PVRINOX" and canon("LTI") == "LTM"
    iv = build_intervals([_ev("introduction", "2017-03-31", "PVR"),
                          _ev("exclusion", "2025-02-28", "PVRINOX")])
    assert len(iv) == 1 and iv[0]["symbol"] == "PVR" and iv[0]["valid_to"] == date(2025, 2, 28)


def test_repeat_exclusion_keeps_last_date_and_one_interval():
    iv = build_intervals([_ev("exclusion", "2025-05-27", "MRF"),
                          _ev("exclusion", "2025-05-30", "MRF")])
    assert len(iv) == 1 and iv[0]["valid_to"] == date(2025, 5, 30)


def test_published_csv_has_unique_symbol_valid_from(fno):
    assert not fno.duplicated(["symbol", "valid_from"]).any()


def test_symbol_may_start_with_a_digit_but_lot_sizes_never_match():
    line = "1 360 ONE WAM LIMITED 360ONE 500"
    hits = [h for p in SYMBOL_ROW_PATTERNS for h in p.findall(line)]
    assert "360ONE" in hits and "500" not in hits


@pytest.fixture(scope="module")
def fno():
    return pd.read_csv(FNO_CSV, parse_dates=["valid_from", "valid_to"])


@pytest.mark.parametrize("sym,on,expected", [
    ("CASTROLIND", "2025-06-30", False),   # withdrawn introduction (FAOP/66262)
    ("GLAND", "2025-06-30", False),
    ("ARE&M", "2025-06-30", False),        # withdrawn (FAOP/66760)
    ("FSL", "2025-09-30", False),          # withdrawn (FAOP/68129)
    ("SUPREMEIND", "2022-06-30", False),   # withdrawn (FAOP/50812)
    ("CONCOR", "2024-06-28", True),        # its 2023 exclusion was itself withdrawn (FAOP/57624)
    ("GSPL", "2023-06-30", False),         # excluded 2022-11-25 (FAOP/53878)
    ("CAPF", "2019-06-28", False),         # discontinued 2018-12-28 (FAOP/39715)
    ("HCC", "2019-06-28", False),          # last F&O contracts 2018-11-29 (bhavcopy; manual event)
    ("KPIT", "2020-06-30", False),         # renamed BSOFT, excluded 2019-09-27
    ("PVR", "2025-06-30", False),          # renamed PVRINOX, excluded 2025-02-28
    ("360ONE", "2025-09-30", True),        # introduced 2025-06-27 (FAOP/68764)
    ("ATHERENERG", "2026-07-31", False),   # introduced 2026-08-26 (FAOP/75371)
    ("ATHERENERG", "2026-09-30", True),
    ("MAHABANK", "2026-05-29", False),
    ("MAHABANK", "2026-09-30", True),
    ("POLYCAB", "2026-12-30", True),       # its exclusion (FAOP/76865) was withdrawn (FAOP/77218)
    ("POLYCAB", "2027-02-23", True),
    ("ZEEL", "2023-06-30", True),          # its 2023 exclusion was withdrawn (FAOP/55787)
    ("INOXWIND", "2026-12-29", True),      # excluded from 2026-12-30 (FAOP/77091)
    ("INOXWIND", "2026-12-30", False),
    ("CUPID", "2026-12-29", False),        # introduced 2026-12-30 (FAOP/77862)
    ("CUPID", "2026-12-30", True),
    ("WOCKPHARMA", "2024-06-28", False),   # was in F&O 2014-2019, comes back 2026-12-30
    ("WOCKPHARMA", "2026-12-30", True),
    ("GODFRYPHLP", "2027-01-27", False),   # FAOP/77541
    ("NBCC", "2027-02-23", True),          # excluded from 2027-02-24 (FAOP/78126)
    ("NBCC", "2027-02-24", False),
])
def test_published_csv_transitions(fno, sym, on, expected):
    d = pd.Timestamp(on)
    rows = fno[fno.symbol == sym]
    member = bool(((rows.valid_from <= d) & (rows.valid_to.isna() | (rows.valid_to > d))).any())
    assert member is expected


def _title(sub, dept="FAOP"):
    return is_relevant({"sub": sub, "fileDept": dept})


@pytest.mark.parametrize("sub", [
    "Update on Futures and Options contract on Polycab India Limited (POLYCAB)",
    "Update on Futures and Options contract on Zee Entertainment Enterprises Limited (ZEEL)",
    "Suspension of Futures & Options contracts in the security EXAMPLE",  # a wording not seen yet
])
def test_a_notice_about_a_stocks_contracts_is_fetched_whatever_it_is_called(sub):
    assert _title(sub) == "other"


@pytest.mark.parametrize("sub", [
    "DIVIDEND: Adjustment of Futures and Options contracts in the security GAIL",
    "Scheme of Arrangement: Adjustment of Futures and Options contracts of ITC Limited (ITC)",
    "Revision in Market Lot of Derivative Contracts on Individual Stocks",
    "Quantity Freeze Limits for Indices",
])
def test_routine_notices_are_not_fetched(sub):
    assert _title(sub) is None


def test_known_titles_keep_their_kind():
    assert _title("Introduction of Futures & Options Contracts on Seven Individual Securities") == "introduction"
    assert _title("Exclusion of Futures and Options contracts on NBCC") == "exclusion"


def test_the_withdrawal_names_the_circular_it_withdraws():
    """FAOP/77218 names the circular twice; only the second sentence withdraws it."""
    text = ("This is in continuation to Exchange circular no NSE/FAOP/76865 dated October 12, 2026 regarding "
            "exclusion\nof Futures and Options contract on POLYCAB.\nIn view of the above, and pursuant to "
            "NSE/SURV/77201, members are requested to note that circular\nNSE/FAOP/76865 dated October 12, 2026 "
            "regarding exclusion of Futures and Options contract on POLYCAB\nstands withdrawn.")
    assert WITHDRAWN_REF.findall(text) == ["NSE/FAOP/76865"]


def _load(tmp_path, monkeypatch, *circulars):
    for i, c in enumerate(circulars):
        (tmp_path / f"{i}.json").write_text(json.dumps(c))
    monkeypatch.setattr(build_history, "PARSED_DIR", tmp_path)
    monkeypatch.setattr(build_history, "MANUAL_EVENTS", tmp_path / "none")
    return build_intervals(build_history.load_events())


def test_a_withdrawn_exclusion_leaves_the_membership_open(tmp_path, monkeypatch):
    iv = _load(tmp_path, monkeypatch,
               _ev("introduction", "2021-08-27", "POLYCAB", circ="NSE/FAOP/49224"),
               _ev("exclusion", "2026-12-30", "POLYCAB", circ="NSE/FAOP/76865"),
               {"kind": "cancels_circular", "circular_no": "NSE/FAOP/77218", "cancels": "NSE/FAOP/76865"})
    assert [(r["symbol"], r["valid_from"], r["valid_to"]) for r in iv] == [("POLYCAB", date(2021, 8, 27), None)]


def test_a_withdrawal_of_a_circular_we_do_not_have_stops_the_build(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="NSE/FAOP/76865"):
        _load(tmp_path, monkeypatch,
              {"kind": "cancels_circular", "circular_no": "NSE/FAOP/77218", "cancels": "NSE/FAOP/76865"})


def test_published_csv_is_what_the_committed_circulars_build(tmp_path):
    out = tmp_path / "fno.csv"
    build_history.write_csv(build_intervals(build_history.load_events()), out)
    assert out.read_text() == FNO_CSV.read_text()
