"""Index press-release parser — section headers seen in 2026 PRs."""
from __future__ import annotations

import os

import pytest

if not os.environ.get("CI"):  # CI must run these tests, so there a missing pdfplumber is an error
    pytest.importorskip("pdfplumber")  # parse_press_release imports it at module level

from index_history.code.parse_press_release import _split_sections  # noqa: E402

# Shape of ind_prs15092026.pdf: a "B. Replacement in <index> index:" sub-heading
# after a numbered thematic section; it used to be swallowed by the section above.
TEXT = """A. Replacement on account of semi-annual review of thematic indices:
1) Nifty India Consumption
The following companies are being included:
1 Fortis Healthcare Ltd. FORTIS
B. Replacement in Nifty50 Value 20 index:
The following company is being excluded on account of exclusion from Nifty 50:
1 Wipro Ltd. WIPRO
C. Replacements on account of quarterly review of strategy and thematic indices:
1) Nifty Alpha 50
"""


def test_replacement_in_index_subheading_is_its_own_section():
    names = [n for n, _ in _split_sections(TEXT)]
    assert names == ["Nifty Consumption", "Nifty50 Value 20", "Nifty Alpha 50"]


def test_symbol_rows_digit_leading_and_footnote_mark():
    from index_history.code.parse_press_release import EXCLUDE_MARKER, _extract_symbols_block
    body = """The following companies are being excluded:
Sr. No. Company Name Symbol
1 3M India Ltd. 3MINDIA
2 Vedanta Ltd.* VEDL
3 Jubilant Life Sciences Ltd.# JUBILANT
*Dummy symbols (DUMMYVEDL1, DUMMYVEDL2) representing the demerged entities shall be retained.
effective from March 31, 2014
"""
    assert _extract_symbols_block(body, EXCLUDE_MARKER) == ["3MINDIA", "VEDL", "JUBILANT"]


# Shape of ind_prs11122024.pdf (Energy 10 -> 40 stocks) and ind_prs01122025.pdf (Bank 12 -> 14).
CRITERIA_TEXT = """A. Replacements on account of quarterly review:
1) Nifty50 Value 20
The following company is being excluded:
1 Wipro Ltd. WIPRO
B. Revision in criteria and replacements in Nifty Energy index:
The index will hold a maximum of 40 stocks of these basic industries:
1. Refineries & Marketing
2. Power Generation
The following companies are being included:
Sr. No. Company Name Symbol
1 Adani Power Ltd. ADANIPOWER
2 Oil India Ltd. OIL
C. Inclusions in Nifty Bank index for adherence to additional eligibility criteria:
The following companies are being included:
1 Union Bank of India UNIONBANK
2 Yes Bank Ltd. YESBANK
About National Stock Exchange of India Limited (NSE):
the flagship index, the NIFTY
India Index Services & Products Ltd. - IISL
"""


def _included(text):
    from index_history.code.parse_press_release import INCLUDE_MARKER, _extract_symbols_block
    return {n: _extract_symbols_block(b, INCLUDE_MARKER) for n, b in _split_sections(text)}


def test_criteria_revision_headings_open_a_section():
    got = _included(CRITERIA_TEXT)
    assert got["Nifty Energy"] == ["ADANIPOWER", "OIL"]
    assert got["Nifty50 Value 20"] == []


def test_table_stops_before_the_boilerplate():
    assert _included(CRITERIA_TEXT)["Nifty Bank"] == ["UNIONBANK", "YESBANK"]


def test_2016_releases_say_scrips():
    text = "1) Nifty Media\nThe following scrips are being included:\n1 Dish TV India Ltd. DISHTV\n"
    assert _included(text) == {"Nifty Media": ["DISHTV"]}


def test_untracked_index_ends_the_section_before_it():
    text = ("5) CNX 500 Index\nThe following company is being included:\n1 KRBL Ltd. KRBL\n"
            "6) LIX15 Index\nThe following company is being included:\n1 HCL Technologies Ltd. HCLTECH\n")
    assert _included(text)["Nifty 500"] == ["KRBL"]


def test_forced_reparse_keeps_a_hand_corrected_file(tmp_path, monkeypatch):
    import json
    from index_history.code import parse_all, parse_press_release as ppr
    monkeypatch.setattr(parse_all, "PARSED_DIR", tmp_path)
    # A fresh parse that would add an event: the case in which the old rule overwrote the file.
    fresh = ppr.ParsedPR("ind_prs23082021.pdf", "", None, "2021-09-30", True,
                         [ppr.IndexEvent("Nifty 500", 221, ["DISHTV"], ["CUB"])])
    monkeypatch.setattr(parse_all, "parse_pdf", lambda *a, **k: fresh)
    out = tmp_path / "ind_prs23082021.json"
    by_hand = {"events": [{"index_id": 221, "excluded": ["DISHTV"], "included": []}]}

    out.write_text(json.dumps({**by_hand, "hand_corrected": {"why": "scan"}}))
    assert parse_all._process_one("ind_prs23082021.pdf", force=True)[1] == "hand_corrected"
    assert json.loads(out.read_text())["events"] == by_hand["events"]

    out.write_text(json.dumps(by_hand))  # without the mark a text PDF's file is replaced
    parse_all._process_one("ind_prs23082021.pdf", force=True)
    assert json.loads(out.read_text())["events"][0]["included"] == ["CUB"]


def test_every_effective_date_in_a_release_is_recorded():
    """ind_prs17102016: part B took effect three weeks before parts A and C."""
    from index_history.code import parse_press_release as ppr
    text = ("A. ... indices as part of the annual review, shall become effective from November 15, 2016 (close\n"
            "of November 11, 2016).\nB. ... quarterly review, shall become effective from October\n24, 2016 "
            "(close of October 21, 2016).\nw.e.f. November 15, 2016\n")
    assert ppr.effective_dates(text) == ["2016-11-15", "2016-10-24"]

    def saved(dates):
        return ppr.parsed_to_dict(ppr.ParsedPR("x.pdf", "", None, "2016-11-15", True,
                                               [ppr.IndexEvent("Nifty 500", 221, ["A"], ["B"])], dates_in_text=dates))
    assert saved(["2016-11-15", "2016-10-24"])["dates_in_text"] == ["2016-11-15", "2016-10-24"]
    assert "dates_in_text" not in saved(["2016-11-15"])
