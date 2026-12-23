"""validate.py must fail on the faults that once passed: a junk symbol, a sector with the
wrong number of members, a guessed date nobody signed off."""
import json
from datetime import date, timedelta
from pathlib import Path

from index_history.code import build_history, known_symbols, registry, validate


def _row(symbol, start="2022-05-31", end="2022-09-30", notes="", index_id="1006"):
    return dict(index_id=index_id, index_name="Nifty Metal", symbol=symbol,
                valid_from=start, valid_to=end, notes=notes)


def test_junk_symbol_fails():
    rows = [_row("NIFTY"), _row("SHTV"), _row("TATASTEEL"), _row("MOTHERSON", "2014-09-19", "2021-06-30")]
    failed, _, lines = validate.gate_known_symbols(rows)
    assert failed == 2 and "NIFTY" in lines[0] and "SHTV" in lines[1]


def test_sector_count_outside_its_dated_size_fails():
    energy = [s for s in registry.load() if s.canonical_name == "Nifty Energy"]
    assert (energy[0].size_on(date(2024, 12, 30)), energy[0].size_on(date(2024, 12, 31))) == (10, 40)
    start = max(energy[0].launch_date, date(2014, 1, 1))

    def fails(n_before, n_after):
        iv = {1008: [(start, None, f"A{i}") for i in range(n_before)]
              + [(date(2024, 12, 31), None, f"B{i}") for i in range(n_after - n_before)]}
        return validate.gate_cardinality(iv, energy, today=date(2025, 6, 1))[0]

    assert fails(10, 40) == 0
    assert fails(37, 40) > 0  # the old history: today's names carried back to 2014
    assert fails(10, 39) > 0


def test_guessed_date_after_2018_fails_unless_listed_with_a_reason():
    rows = [_row("SAIL", "2026-09-30", "", "inferred-include: no release found"),
            _row("NMDC", "2014-01-01", "2016-09-30", "inferred-exclude: no release found")]
    assert validate.gate_guessed_dates(rows, {})[0] == 1
    assert validate.gate_guessed_dates(rows, {(1006, "SAIL", "include"): ""})[0] == 1
    assert validate.gate_guessed_dates(rows, {(1006, "SAIL", "include"): "seen in NSE's list of ..."})[0] == 0


def test_every_sector_has_a_size():
    missing = [s.canonical_name for s in registry.load()
               if s.family in ("broad", "sector", "strategy") and s.size_on(date.today()) is None]
    assert not missing, missing


def test_sector_may_leave_nifty_500_only_as_nse_allows():
    on = date(2023, 6, 1)
    assert validate.allowed_outside_n500(1013, on, n_inside=7)       # Media: too few in Nifty 500
    assert not validate.allowed_outside_n500(1006, on, n_inside=14)  # Metal: no deficit
    assert validate.allowed_outside_n500(1009, on, n_inside=11)      # PSU Bank: own universe
    assert not validate.allowed_outside_n500(223, on, n_inside=149)  # broad: never


def test_every_parsed_symbol_was_a_ticker_then():
    """The committed parses hold no prose words and no OCR damage."""
    bad = []
    for path in sorted((Path(__file__).parent.parent / "index_history/data/parsed").glob("*.json")):
        d = json.loads(path.read_text())
        for ev in d["events"]:
            on = ev.get("effective_date") or d["effective_date"]
            if on and on >= "2014-01-01":
                bad += [(path.name, s, why) for s in ev["excluded"] + ev["included"]
                        if (why := known_symbols.problem(s, on))]
    assert not bad, bad


def test_committed_history_passes_every_offline_gate():
    iv, specs, rows = validate.load_intervals(), registry.load(), validate.load_rows()
    failures = (validate.gate_snapshot_match(iv, specs)[2]
                + validate.gate_internal_consistency(iv)[2]
                + validate.gate_famous(iv)[2]
                + validate.gate_cardinality(iv, specs)[2]
                + validate.gate_known_symbols(rows)[2]
                + validate.gate_guessed_dates(rows, validate.load_allowed_guesses())[2]
                + validate.gate_independent_lists(iv)[2]
                + validate.gate_release_dates(validate.load_parsed(), validate.load_reviewed_dates())[2]
                + validate.gate_listed_before_joining(rows)[2])
    assert not failures, "\n".join(failures)


def test_committed_history_is_what_the_committed_inputs_build(tmp_path, monkeypatch):
    out = tmp_path / "history.csv"
    monkeypatch.setattr("sys.argv", ["build_history", "--csv-out", str(out)])
    build_history.main()
    assert out.read_text() == validate.CSV_PATH.read_text()


def test_a_release_with_two_dates_needs_both_on_its_events():
    def fails(events, reviewed=None):
        parsed = {"r": {"effective_date": "2016-11-15", "dates_in_text": ["2016-11-15", "2016-10-24"], "events": events}}
        return validate.gate_release_dates(parsed, reviewed or {})[0]

    one_date = [{"index_id": 2001}, {"index_id": 2005}]
    assert fails(one_date) == 1
    assert fails([{"index_id": 2001, "effective_date": "2016-10-24"}, {"index_id": 2005}]) == 0
    assert fails(one_date, {"r": {"2016-10-24"}}) == 0
    assert fails(one_date, {"r": {"2016-10-24"}, "gone": {"2020-01-01"}}) == 1  # a stale entry


def test_a_stock_cannot_join_before_it_traded():
    # EQUITASBNK first traded on 2020-11-02.
    assert validate.gate_listed_before_joining([_row("EQUITASBNK", "2020-06-26", "", index_id="221")])[0] == 1
    assert validate.gate_listed_before_joining([_row("EQUITASBNK", "2020-11-10", "", index_id="221")])[0] == 0
    # Known and documented for Microcap 250, but only before its first NSE list.
    assert validate.gate_listed_before_joining([_row("EQUITASBNK", "2019-04-01", "", index_id="228")])[0] == 0
    assert validate.gate_listed_before_joining([_row("DHOOTTRANS", "2025-04-01", "", index_id="228")])[0] == 1


def test_nothing_changed_on_the_deferred_march_2020_date():
    """ind_prs25032020 deferred the last change left for 2020-03-27; the rest had been already."""
    left = [r for r in validate.load_rows() if "2020-03-27" in (r["valid_from"], r["valid_to"])]
    assert not left, left


def test_hand_corrected_parses_say_who_and_where():
    noted = {stem: d["hand_corrected"] for stem, d in validate.load_parsed().items() if "hand_corrected" in d}
    assert {"ind_prs23082021", "ind_prs10092018", "ind_prs24092018", "ind_prs17102016"} <= set(noted)
    lacking = [stem for stem, h in noted.items() if not all(h.get(k) for k in ("on", "by", "pages", "why"))]
    assert not lacking, lacking
    assert "DISHTV" not in noted["ind_prs10092018"]["why"]  # not in that release


def test_a_size_worked_out_from_our_own_input_is_reported_as_such(capsys):
    specs = registry.load()
    assert all(len(s.size_basis) == len(s.sizes) and set(s.size_basis) <= {"stated", "list", "derived"} for s in specs)
    metal = [s for s in specs if s.canonical_name == "Nifty Metal"]
    assert metal[0].basis_on(date(2015, 6, 1)) == "derived" and metal[0].basis_on(date(2018, 1, 1)) == "stated"
    validate.gate_cardinality({1006: [(date(2015, 3, 27), None, f"A{i}") for i in range(14)]}, metal, today=date(2015, 6, 1))
    assert "1 worked out from the releases" in capsys.readouterr().out


def test_count_and_sums_are_checked_through_announced_changes():
    """A review of next week with one name too few must fail today."""
    nifty50 = [s for s in registry.load() if s.canonical_name == "Nifty 50"]
    later = date.today() + timedelta(days=8)
    iv = {217: [(date(2014, 1, 1), None, f"A{i}") for i in range(49)] + [(date(2014, 1, 1), later, "OUT")],
          219: [(date(2014, 1, 1), None, f"A{i}") for i in range(49)] + [(date(2014, 1, 1), None, "OUT")]}
    assert validate.gate_cardinality(iv, nifty50)[0] == 1
    assert validate.gate_cardinality(iv, nifty50, today=date.today())[0] == 0
    iv[219] = [(vf, later if s == "A0" else vt, s) for vf, vt, s in iv[219]]
    assert any("Nifty 50 ⊆ Nifty 100" in line for line in validate.gate_internal_consistency(iv)[2])


def test_the_snapshot_is_compared_on_the_day_it_was_fetched(tmp_path, monkeypatch):
    """A list says who was in that day, so a change after it is no mismatch, before or after it happens."""
    nifty50 = [s for s in registry.load() if s.canonical_name == "Nifty 50"]
    (tmp_path / "_manifest.csv").write_text("index_id,fetched_on\n217,2020-01-10\n")
    (tmp_path / "nifty_50.csv").write_text("symbol\nTCS\nOUT\n")
    monkeypatch.setattr(validate, "SNAPSHOT_DIR", tmp_path)
    start = date(2014, 1, 1)
    iv = {217: [(start, None, "TCS"), (start, date(2020, 1, 17), "OUT"), (date(2020, 1, 17), None, "NEW")]}
    assert validate.gate_snapshot_match(iv, nifty50)[0] == 0
    iv[217][1] = (start, date(2020, 1, 9), "OUT")
    assert validate.gate_snapshot_match(iv, nifty50)[0] == 1
