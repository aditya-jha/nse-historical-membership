"""validate.py must fail on the faults that once passed: a junk symbol, a sector with the
wrong number of members, a guessed date nobody signed off."""
import json
from datetime import date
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
                + validate.gate_independent_lists(iv)[2])
    assert not failures, "\n".join(failures)


def test_committed_history_is_what_the_committed_inputs_build(tmp_path, monkeypatch):
    out = tmp_path / "history.csv"
    monkeypatch.setattr("sys.argv", ["build_history", "--csv-out", str(out)])
    build_history.main()
    assert out.read_text() == validate.CSV_PATH.read_text()
