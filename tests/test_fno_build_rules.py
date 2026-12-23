"""F&O build rules — each test pins a bug found in the 2026-10-09 reconciliation of the
published CSV against NSE's live F&O list (fo_mktlots.csv)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from fno_history.code import build_history, check_daily_files, fetch_circulars
from fno_history.code.build_history import build_intervals, canon
from fno_history.code.fetch_circulars import is_relevant
from fno_history.code.parse_circulars import SYMBOL_ROW_PATTERNS, parse_text

FNO_CSV = Path(__file__).resolve().parent.parent / "fno_history" / "data" / "fno_membership_history.csv"


def _ev(kind, eff, *syms, circ=None, told="2014-01-01", **more):
    """An event; `told` is the day NSE announced it."""
    return {"kind": kind, "effective_date": eff, "symbols": list(syms), "circular_no": circ,
            "circular_date": told, **more}


def _spans(intervals):
    return [(r["symbol"], str(r["valid_from"]), str(r["valid_to"] or "")) for r in intervals]


def _member(intervals, sym, d):
    d = date.fromisoformat(d)
    return any(r["symbol"] == sym and r["valid_from"] <= d and (r["valid_to"] is None or r["valid_to"] > d)
               for r in intervals)


def test_withdrawal_cancels_announced_introduction():
    # GLAND / CASTROLIND: introduced for 2025-01-31, withdrawn before it took effect
    iv = build_intervals([_ev("introduction", "2025-01-31", "GLAND", "CASTROLIND", told="2025-01-07"),
                          _ev("withdrawal", "2025-01-31", "GLAND", "CASTROLIND", told="2025-01-23")])
    assert iv == []


def test_the_order_of_the_files_does_not_matter():
    iv = build_intervals([_ev("withdrawal", "2025-05-30", "FSL", told="2025-05-22"),
                          _ev("introduction", "2025-05-30", "FSL", told="2025-05-20")])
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
    iv = build_intervals([_ev("exclusion", "2025-05-27", "MRF", told="2025-03-20"),
                          _ev("exclusion", "2025-05-30", "MRF", told="2025-04-01")])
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
    ("LTI", "2019-06-14", False),          # the 2019 entry was withdrawn (FAOP/41132)
    ("LTI", "2021-02-25", False),
    ("LTI", "2021-02-26", True),           # FAOP/47182
    ("MPHASIS", "2021-02-25", False),
    ("MPHASIS", "2021-02-26", True),       # FAOP/47286
    ("PNBHOUSING", "2025-03-27", False),
    ("PNBHOUSING", "2025-03-28", True),    # FAOP/66981
    ("GRANULES", "2018-11-29", True),      # excluded in a scanned circular (FAOP/38923)
    ("GRANULES", "2018-11-30", False),
    ("PTC", "2019-01-31", True),           # scanned (FAOP/39461)
    ("PTC", "2019-02-01", False),
    ("MCDOWELL-N", "2014-09-18", True),    # FAOP/27399
    ("MCDOWELL-N", "2014-09-19", False),
    ("FRL", "2014-01-30", True),           # last contracts in NSE's daily file
    ("FRL", "2014-01-31", False),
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


@pytest.mark.parametrize("sub", [
    "Withdrawal of circular on additional securities",
    "Postponement of introduction of new securities",
])
def test_a_title_that_changes_a_circular_is_fetched(sub):
    assert _title(sub) == "other"


# --- reading a notice that changes an earlier one ---------------------------------------
def _notice(title, text, no="77218", day="October 30, 2026"):
    return (f"National Stock Exchange of India Limited\nCircular\nDepartment: FUTURES & OPTIONS SEGMENT\n"
            f"Download Ref No: NSE/FAOP/{no} Date: {day}\nCircular Ref. No: 151/2026\nAll Members,\n"
            f"{title}\n{text}\nFor and on behalf of\nNational Stock Exchange of India Limited\n")


def _read(title, text, no="77218", **k):
    return parse_text(_notice(title, text, no, **k), f"FAOP{no}.pdf")


POLYCAB = ("This is in continuation to Exchange circular no NSE/FAOP/76865 dated October 12, 2026 regarding exclusion\n"
           "of Futures and Options contract on POLYCAB.\nIn view of the above, and pursuant to NSE/SURV/77201, members are "
           "requested to note that {what}\nMembers are requested to note that the futures and options contracts with "
           "January 2027 expiry shall be made available for trading with effect from November 02, 2026.")


@pytest.mark.parametrize("what", [
    # FAOP/77218, 55787, 57624, 67381
    "circular\nNSE/FAOP/76865 dated October 12, 2026 regarding exclusion of Futures and Options contract on POLYCAB\nstands withdrawn.",
    # FAOP/57312
    "the circular no. NSE/FAOP/76865 dated October 12, 2026 stands\nwithdrawn.",
    # FAOP/41132
    "the aforesaid circular stands withdrawn.",
    # FAOP/52871
    "the Exchange is\nreviewing the same and accordingly the circular stands withdrawn.",
    # not seen yet
    "circular NSE/FAOP/76865 is hereby withdrawn.",
    "circular NSE/FAOP/76865 stands cancelled.",
    "circular NSE/FAOP/76865 shall stand withdrawn.",
    "circular NSE/FAOP/76865 has been withdrawn.",
    "circular NSE/FAOP/76865 (Ref. No. 139/2026) regarding exclusion stands withdrawn.",
    "the Exchange hereby withdraws circular NSE/FAOP/76865.",
])
@pytest.mark.parametrize("title", [
    "Update on Futures and Options contract on Polycab India Limited (POLYCAB)",
    "Exclusion of Futures and Options contract on POLYCAB - Update",
    "Introduction of Futures & Options Contracts on POLYCAB",
])
def test_every_way_of_withdrawing_a_circular_is_read(title, what):
    rec = _read(title, POLYCAB.format(what=what))
    assert (rec["kind"], rec["cancels"], rec["symbols"]) == ("cancels_circular", "NSE/FAOP/76865", [])


@pytest.mark.parametrize("what", [
    "the exclusion of POLYCAB is hereby withdrawn.",                  # names no circular
    "circular NSE/FAOP/76865 stands withdrawn only for one security.",
    "circulars NSE/FAOP/76865 and NSE/FAOP/76899 stand withdrawn.",
    "circular NSE/FAOP/76865 shall not be withdrawn.",
    "the exclusion is postponed till further notice.",
    "the exclusion is deferred by one month.",
    "circular NSE/FAOP/76865 is kept in abeyance.",
    "this circular supersedes the earlier one.",
])
@pytest.mark.parametrize("title", [
    "Update on Futures and Options contract on Polycab India Limited (POLYCAB)",
    "Exclusion of Futures and Options contract on POLYCAB",
])
def test_a_change_we_cannot_read_stops_the_build(tmp_path, monkeypatch, title, what):
    rec = _read(title, POLYCAB.format(what=what))
    assert rec["kind"] is None and rec["problem"]
    with pytest.raises(ValueError, match="FAOP/77218"):
        _load(tmp_path, monkeypatch, rec)


def test_a_revised_exit_date_is_read_with_the_circular_it_revises():
    rec = _read("Exclusion of Futures and Options contract on BERGEPAINT- Update",      # FAOP/67084
                "In partial modification to circular reference no. NSE/FAOP/66757 dated February 20, 2025, members are "
                "requested to note that\nno contracts of security BERGER PAINTS INDIA LIMITED (symbol: BERGEPAINT) shall be "
                "available for\ntrading w.e.f April 29, 2025.", no="67084", day="March 12, 2025")
    assert (rec["kind"], rec["effective_date"], rec["revises"]) == ("exclusion", "2025-04-29", "NSE/FAOP/66757")
    assert rec["symbols"] == ["BERGEPAINT"] and rec["circular_date"] == "2025-03-12"


def test_the_revised_scheme_of_strikes_is_not_a_change():
    rec = _read("Introduction of Futures & Options Contracts on 2 additional securities",      # FAOP/26146
                "following securities would be available for trading w.e.f. March 13, 2014.\nSr. No Name of the Security Symbol "
                "Lot Size\n1 L&T FINANCE HOLDINGS LIMITED L&TFH 4000\n2 JUST DIAL LIMITED JUSTDIAL 250\nThe above mentioned "
                "securities shall follow the revised scheme of strikes.", no="26146", day="March 12, 2014")
    assert rec["kind"] == "introduction" and rec["symbols"] == ["L&TFH", "JUSTDIAL"] and rec["stated"] == 2


def _stem(c):
    return Path(c.get("source_pdf") or "FAOP" + (c.get("circular_no") or "/0").rsplit("/", 1)[-1]).stem


def _load(tmp_path, monkeypatch, *circulars, manual=(), lost=()):
    """Build from these circulars. `lost` are on NSE's list, but we have no file of them."""
    names = [_stem(c) for c in circulars]
    for i, c in enumerate(circulars):
        names[i] = names[i] if names[i] != "FAOP0" else f"FAOP{i + 1}"
        (tmp_path / f"{names[i]}.json").write_text(json.dumps(c))
    (tmp_path / "list.csv").write_text("circular,date,title,url\n" + "".join(
        f"{n},2026-01-01,a title,x\n" for n in [*names, *lost]))
    if manual:
        (tmp_path / "hand").mkdir(exist_ok=True)
        (tmp_path / "hand" / "m.json").write_text(json.dumps(list(manual)))
    monkeypatch.setattr(build_history, "PARSED_DIR", tmp_path)
    monkeypatch.setattr(build_history, "MANUAL_EVENTS", tmp_path / "hand" / "m.json")
    monkeypatch.setattr(build_history, "CIRCULAR_LIST", tmp_path / "list.csv")
    return build_intervals(build_history.load_events())


POLY_IN = _ev("introduction", "2021-08-27", "POLYCAB", circ="NSE/FAOP/49224", told="2021-08-09")
POLY_OUT = _ev("exclusion", "2026-12-30", "POLYCAB", circ="NSE/FAOP/76865", told="2026-10-12")
TWO_OUT = _ev("exclusion", "2025-12-31", "NCC", "CYIENT", circ="NSE/FAOP/70954", told="2025-10-24")


def _cancel(ref, told="2026-10-30", **more):
    return {"kind": "cancels_circular", "circular_no": "NSE/FAOP/77218", "cancels": ref,
            "circular_date": told, "symbols": [], **more}


def _hand(event, **more):
    """An entry of manual_events.json."""
    return {**event, "notes": "read from the PDF", "source_url": "https://x", **more}


def test_a_withdrawn_exclusion_leaves_the_membership_open(tmp_path, monkeypatch):
    iv = _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, _cancel("NSE/FAOP/76865"))
    assert _spans(iv) == [("POLYCAB", "2021-08-27", "")]


def test_a_withdrawal_of_a_circular_we_do_not_have_stops_the_build(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="NSE/FAOP/76865"):
        _load(tmp_path, monkeypatch, _cancel("NSE/FAOP/76865"))


def test_a_withdrawal_of_several_stocks_needs_a_person(tmp_path, monkeypatch):
    """It may be for one of them only, in words we do not know. (FAOP/41132 was for all three.)"""
    w = _cancel("NSE/FAOP/70954", told="2025-11-01")
    with pytest.raises(ValueError, match="on all of them"):
        _load(tmp_path, monkeypatch, TWO_OUT, w)
    assert _load(tmp_path, monkeypatch, TWO_OUT, w, manual=[_hand(w)]) == []


def test_a_person_can_say_that_a_withdrawal_is_for_one_stock(tmp_path, monkeypatch):
    """The README's recipe: the old circular with what still applies, and the withdrawal as null."""
    w = _cancel("NSE/FAOP/70954", told="2025-11-01")
    still = _hand({**TWO_OUT, "symbols": ["CYIENT"]})
    iv = _load(tmp_path, monkeypatch, TWO_OUT, w, manual=[still, _hand({"kind": None, "circular_no": "NSE/FAOP/77218"})])
    assert _spans(iv) == [("CYIENT", "2000-01-01", "2025-12-31")]


def test_a_withdrawal_after_the_exit_took_effect_stops_the_build(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="after it took effect"):
        _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, _cancel("NSE/FAOP/76865", told="2027-01-05"))


def test_a_listed_circular_without_its_parsed_file_stops_the_build(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="FAOP77218: listed but not in"):
        _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, lost=["FAOP77218"])


@pytest.mark.parametrize("bad", [
    {"source_pdf": "FAOP38923.pdf", "kind": None, "notes": "image-only or empty"},
    {"source_pdf": "FAOP38923.pdf", "kind": None, "notes": "subject not introduction/exclusion"},
    _ev("exclusion", "2014-09-19", circ="NSE/FAOP/38923"),               # no symbols (as FAOP/27399)
    _ev("introduction", None, "LTI", circ="NSE/FAOP/38923"),             # no date
    _ev("introduction", "2017-03-31", "PVR", circ="NSE/FAOP/38923", stated=2),   # a row was lost
])
def test_a_circular_not_read_in_full_stops_the_build(tmp_path, monkeypatch, bad):
    with pytest.raises(ValueError, match="FAOP/?38923"):
        _load(tmp_path, monkeypatch, bad)


def test_a_table_we_cannot_read_is_fine_when_the_other_notice_has_it(tmp_path, monkeypatch):
    iv = _load(tmp_path, monkeypatch, _ev("introduction", "2017-03-31", "PVR", "RDEL", told="2017-03-22", stated=2),
               _ev("introduction", "2017-03-31", told="2017-03-30", stated=2))
    assert len(iv) == 2


PTC = _ev("exclusion", "2019-02-01", "PTC", circ="NSE/FAOP/39461", told="2018-11-21")
SCAN = {"source_pdf": "FAOP39461.pdf", "kind": None, "notes": "image-only or empty"}


def test_a_persons_reading_replaces_the_parsers(tmp_path, monkeypatch):
    assert _spans(_load(tmp_path, monkeypatch, SCAN, manual=[_hand(PTC)])) == [("PTC", "2000-01-01", "2019-02-01")]


@pytest.mark.parametrize("change,why", [
    ({"kind": "exlusion"}, "unknown kind 'exlusion'"),
    ({"symbol": "PTC"}, "unknown fields .'symbol'."),
    ({"circular_no": "NSE/FAOP/88888"}, "88888 is not in"),
    ({"circular_no": "39461"}, "39461 is not in"),
    ({"circular_no": None}, "no_circular"),
    ({"no_circular": True}, "not both"),
    ({"effective_date": "01-02-2019"}, "is not a date"),
    ({"symbols": []}, "has no symbols"),
    ({"notes": ""}, "needs notes"),
])
def test_a_typing_error_in_a_persons_entry_stops_the_build(tmp_path, monkeypatch, change, why):
    with pytest.raises(ValueError, match=why):
        _load(tmp_path, monkeypatch, SCAN, manual=[_hand(PTC, **change)])


def test_an_event_without_a_circular_says_so(tmp_path, monkeypatch):
    frl = {k: v for k, v in _hand(_ev("exclusion", "2014-01-31", "FRL"), no_circular=True).items() if k != "circular_no"}
    assert len(_load(tmp_path, monkeypatch, manual=[frl])) == 1


def test_the_error_ends_with_a_short_list_of_circulars(tmp_path, monkeypatch):
    """The downstream loader shows the last 600 characters."""
    bad = [{**SCAN, "source_pdf": f"FAOP{n}.pdf"} for n in range(50001, 50061)]
    with pytest.raises(ValueError) as e:
        _load(tmp_path, monkeypatch, *bad)
    end = str(e.value)[-600:]
    assert "manual_events.json" in end and "FAOP50001.pdf" in end and end.endswith("and 35 more")


# --- fakes made from FAOP/77218, 77862 and 77091 -----------------------------------------
SEVEN = [("CUPID", "Cupid Limited"), ("GROWW", "Billionbrains Garage Ventures Limited"), ("HBLENGINE", "HBL Engineering Limited"),
         ("LENSKART", "Lenskart Solutions Limited"), ("LLOYDSME", "Lloyds Metals And Energy Limited"),
         ("TDPOWERSYS", "TD Power Systems Limited"), ("WOCKPHARMA", "Wockhardt Limited")]
ENTRY_TITLE = "Introduction of Futures & Options Contracts on {} Individual Securities"
ABOUT = ("In continuation to Exchange circular Ref. No. NSE/FAOP/77862 dated December 09, 2026 regarding Introduction of "
         "Futures & Options Contracts on Seven Individual Securities, ")


def _table(rows):
    return "Sr. No. Symbol Security Name\n" + "".join(f"{i} {s} {n}\n" for i, (s, n) in enumerate(rows, 1))


def _entry(title, rows, day="December 09, 2026", no="77862", head="", date="December 30, 2026"):
    return _read(ENTRY_TITLE.format(title), head + "futures and options contracts on the following securities would be "
                 f"available for trading w.e.f. {date}.\n{_table(rows)}", no=no, day=day)


LOTS = ABOUT + "members are requested to note the market lot. "


def _second(title, rows, head=LOTS):
    return _entry(title, rows, "December 29, 2026", "78200", head)


@pytest.mark.parametrize("what", [
    "is hereby recalled", "shall not take effect", "shall not be given effect to", "is no longer applicable",
    "may please be ignored", "stands nullified", "stands void", "is kept on hold", "should be disregarded",
    "shall not be effective", "stands reversed"])
@pytest.mark.parametrize("title", [
    "Update on Futures and Options contract on Polycab India Limited (POLYCAB)",
    "Exclusion of Futures and Options contract on POLYCAB",
    "Exclusion of Futures and Options contract on POLYCAB - Update"])
def test_an_exit_taken_back_in_other_words_stops_the_build(tmp_path, monkeypatch, title, what):
    rec = _read(title, POLYCAB.format(what=f"circular NSE/FAOP/76865 dated October 12, 2026 {what}."))
    with pytest.raises(ValueError, match="FAOP/77218"):
        _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, rec)


def test_an_exit_notice_about_an_earlier_exit_stops_the_build(tmp_path, monkeypatch):
    """No word we know, but it is about FAOP/76865 and does not say it revises it."""
    rec = _read("Exclusion of Futures and Options contract on POLYCAB", POLYCAB.format(
        what="the stock stays in the segment, and that no contracts of another expiry shall be available."))
    with pytest.raises(ValueError, match="what does it change"):
        _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, rec)


def test_an_exit_taken_back_without_a_circular_number_stops_the_build(tmp_path, monkeypatch):
    rec = _read("Exclusion of Futures and Options contract on POLYCAB - Update", "Members are requested to note that POLYCAB shall "
                "continue in the segment and January 2027 contracts shall be available for trading w.e.f. November 02, 2026.")
    with pytest.raises(ValueError, match="does not say"):
        _load(tmp_path, monkeypatch, POLY_IN, POLY_OUT, rec)


def test_seven_entries_and_their_lot_sizes(tmp_path, monkeypatch):
    iv = _load(tmp_path, monkeypatch, _entry("Seven", SEVEN), _second("Seven", SEVEN))
    assert _spans(iv) == [(s, "2026-12-30", "") for s, _ in SEVEN]


SIX = [r for r in SEVEN if r[0] != "LENSKART"]


@pytest.mark.parametrize("head", [LOTS, ""])        # with and without the first circular's number
@pytest.mark.parametrize("title,rows", [
    ("Six", SIX),
    ("Seven", SIX + [("SWIGGY", "Swiggy Limited")]),
    ("Six", SIX[:5]),                                # and one row we could not read
])
def test_a_second_notice_that_drops_a_stock_stops_the_build(tmp_path, monkeypatch, head, title, rows):
    with pytest.raises(ValueError, match="leaves out .*LENSKART"):
        _load(tmp_path, monkeypatch, _entry("Seven", SEVEN), _second(title, rows, head))


def test_a_second_notice_may_drop_a_stock_whose_entry_was_withdrawn(tmp_path, monkeypatch):
    gone = _ev("withdrawal", "2026-12-30", "LENSKART", circ="NSE/FAOP/78150", told="2026-12-24")
    iv = _load(tmp_path, monkeypatch, _entry("Seven", SEVEN), gone, _second("Six", SIX))
    assert [r["symbol"] for r in iv] == [s for s, _ in SIX]


def test_a_row_we_could_not_read_in_a_first_notice_stops_the_build(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="title says 7"):
        _load(tmp_path, monkeypatch, _entry("Seven", SIX))


@pytest.mark.parametrize("title", [ENTRY_TITLE.format("Seven"), "Introduction of Futures & Options Contracts on CUPID",
                                   "Update on Introduction of Futures & Options Contracts on CUPID"])
@pytest.mark.parametrize("text", [
    ABOUT + "members are requested to note that the aforesaid circular stands withdrawn in respect of Cupid Limited.",
    ABOUT + "members are requested to note that the aforesaid circular stands withdrawn for one security.",
    ABOUT + "CUPID has not fulfilled the eligibility criteria and will not be available for trading w.e.f. December 30, 2026.",
    ABOUT + "contracts shall not be available for trading w.e.f. December 30, 2026. The new date shall be informed separately.",
    ABOUT + "the symbol of Cupid Limited shall be CUPIDLTD w.e.f. December 30, 2026.\n" + _table([("CUPIDLTD", "Cupid Limited")]),
    "CUPID has not fulfilled the eligibility criteria and will not be available for trading w.e.f. December 30, 2026.",
])
def test_an_entry_changed_in_other_words_stops_the_build(tmp_path, monkeypatch, title, text):
    with pytest.raises(ValueError, match="FAOP/78200"):
        _load(tmp_path, monkeypatch, _entry("Seven", SEVEN), _read(title, text, "78200", day="December 28, 2026"))


INOX = _ev("exclusion", "2026-12-30", "INOXWIND", circ="NSE/FAOP/77091", told="2026-10-23")


@pytest.mark.parametrize("till", ["till January 26, 2027", "for one more month"])
def test_a_moved_exit_that_gives_the_old_date_stops_the_build(tmp_path, monkeypatch, till):
    rec = _read("Exclusion of Futures and Options contract on INOXWIND - Update",
                "In partial modification to circular reference no. NSE/FAOP/77091 dated October 23, 2026, which stated that no "
                "contracts shall be available for trading with effect from December 30, 2026, members are requested to note that "
                f"contracts shall be available for trading {till}.", "78200", day="December 28, 2026")
    with pytest.raises(ValueError, match="FAOP/78200"):
        _load(tmp_path, monkeypatch, INOX, rec)


@pytest.mark.parametrize("text", [
    "Circular NSE/FAOP/77091 dated October 23, 2026 stands withdrawn.",
    "Circular NSE/FAOP/70001 dated October 23, 2026 stands withdrawn.",      # one we do not know
    "The exclusion stands withdrawn."])
def test_a_withdrawal_whose_title_mentions_an_index_is_not_skipped(tmp_path, monkeypatch, text):
    rec = _read("Update on contracts in Inox Wind, a constituent of Nifty 500 Index", text, "78200")
    with pytest.raises(ValueError, match="about an index"):
        _load(tmp_path, monkeypatch, INOX, rec)


def test_a_notice_about_index_contracts_is_skipped(tmp_path, monkeypatch):
    first = _read("Discontinuation of Derivatives contracts on S&P500 and DJIA", "No contracts from a date.", "35529")
    then = _read("Revision in Discontinuation of Derivatives contracts on S&P500 and DJIA",
                 "In partial modification to circular download no. NSE/FAOP/35529 the date is revised.", "35577")
    assert _load(tmp_path, monkeypatch, first, then) == []


def test_a_notice_with_entries_and_exits_stops_the_build(tmp_path, monkeypatch):
    rec = _read("Introduction and Exclusion of Futures and Options contracts", "The following security shall be available for "
                "trading w.e.f. January 27, 2027 and another shall be excluded.\n" + _table([("SWIGGY", "Swiggy Limited")]), "78200")
    with pytest.raises(ValueError, match="FAOP/78200"):
        _load(tmp_path, monkeypatch, rec)


# --- a later notice about a date that has not come yet ----------------------------------
@pytest.mark.parametrize("new", ["2027-01-27", "2026-12-24"])
def test_a_moved_entry_keeps_one_row_with_the_new_date(new):
    iv = build_intervals([_ev("introduction", "2026-12-30", "CUPID", told="2026-12-09"),
                          _ev("introduction", new, "CUPID", told="2026-12-20")])
    assert _spans(iv) == [("CUPID", new, "")]


@pytest.mark.parametrize("new", ["2027-01-27", "2026-11-25"])
def test_a_moved_exit_takes_the_new_date_in_both_directions(new):
    iv = build_intervals([POLY_IN, POLY_OUT, _ev("exclusion", new, "POLYCAB", told="2026-11-02")])
    assert _spans(iv) == [("POLYCAB", "2021-08-27", new)] and iv[0]["notes"].endswith("(revised)")


@pytest.mark.parametrize("late", [
    _ev("introduction", "2026-01-30", "POLYCAB", told="2026-01-05"),    # already in: an exit is missing
    _ev("withdrawal", "2021-08-27", "POLYCAB", told="2022-01-05"),      # already trading
])
def test_a_notice_that_does_not_fit_stops_the_build(late):
    with pytest.raises(ValueError, match="POLYCAB"):
        build_intervals([POLY_IN, late])


def test_an_exit_of_a_stock_that_has_left_stops_the_build():
    with pytest.raises(ValueError, match="it left on 2026-12-30"):
        build_intervals([POLY_IN, POLY_OUT, _ev("exclusion", "2027-03-31", "POLYCAB", told="2027-01-05")])


# --- fetching ---------------------------------------------------------------------------
def test_the_circular_list_only_grows(tmp_path):
    path = tmp_path / "list.csv"
    row = {"circFilelink": "https://x/FAOP1.zip", "cirDate": "20261030", "sub": "Update  on\nPOLYCAB"}
    assert fetch_circulars.update_list([row], path) == 1
    assert fetch_circulars.update_list([], path) == 0
    assert "FAOP1,2026-10-30,Update on POLYCAB,https://x/FAOP1.zip" in path.read_text()


def test_a_failed_download_is_an_error(tmp_path, monkeypatch):
    for name in ("CIRC_DIR", "INDEX_FILE", "LIST_FILE"):
        monkeypatch.setattr(fetch_circulars, name, tmp_path / name)
    monkeypatch.setattr(fetch_circulars, "make_session", lambda: None)
    monkeypatch.setattr(fetch_circulars.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch_circulars, "fetch_year_window", lambda *a: [
        {"circNumber": "1", "circFilelink": "https://x/FAOP1.pdf", "cirDate": "20261030", "fileDept": "FAOP",
         "sub": "Exclusion of Futures and Options contracts on X"}])
    monkeypatch.setattr(fetch_circulars, "download_pdf", lambda *a: ("http_503", 0))
    with pytest.raises(SystemExit, match="INCOMPLETE"):
        fetch_circulars.main(date.today().year)


# --- the whole log against NSE's daily files ---------------------------------------------
def test_the_log_agrees_with_nses_daily_files():
    """If this names an entry or exit with no daily file: check_daily_files --fetch."""
    files = check_daily_files.read_daily()
    assert min(files) == date(2014, 1, 1) and len(files) > 380
    assert check_daily_files.compare(check_daily_files.read_log(), files) == []


@pytest.mark.parametrize("rows,found", [
    ([], "B: futures at NSE, not in the log"),                                   # B left, no row
    ([("B", "2000-01-01", "2020-01-31"), ("C", "2020-01-31", "")], "C: in the log, no futures"),
    ([("B", "2000-01-01", "")], "B: in the log, no futures"),
    ([("B", "2000-01-01", "2020-01-31")], None),
])
def test_the_daily_check_finds_each_kind_of_error(rows, found):
    files = {date(2020, 1, 30): {"A", "B"}, date(2020, 1, 31): {"A"}}
    log = [dict(zip(("symbol", "valid_from", "valid_to"), r)) for r in rows]
    out = check_daily_files.compare(log, files)
    assert (not out) if found is None else any(o.startswith(found) for o in out)


def test_published_csv_is_what_the_committed_circulars_build(tmp_path):
    out = tmp_path / "fno.csv"
    build_history.write_csv(build_intervals(build_history.load_events()), out)
    assert out.read_text() == FNO_CSV.read_text()
