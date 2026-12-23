"""index_history build rules on synthetic events: no event erases earlier membership."""
from datetime import date

import pytest

from index_history.code.build_history import (
    Event, _load_parsed_events, _load_supersessions, apply_supersessions, build_intervals,
)


def _ev(d, exc=(), inc=(), pdf="x.pdf", pub=None):
    return Event(d, pub, 221, tuple(exc), tuple(inc), "", pdf)


def _rows(events, current=("KEEP", "DEF")):
    out = build_intervals({221: [(s, None) for s in current]}, events, date(2014, 1, 1))
    return sorted((r[1], r[2], r[3]) for r in out)


def test_same_day_reversal_and_duplicate_exclusion_keep_history():
    events = [
        _ev(date(2018, 9, 28), inc=["REV"]),
        _ev(date(2020, 3, 27), exc=["REV"], pdf="feb.pdf"),   # announced...
        _ev(date(2020, 3, 27), inc=["REV"], pdf="mar.pdf"),   # ...and reversed
        _ev(date(2020, 6, 26), exc=["REV"]),
        _ev(date(2021, 9, 30), exc=["DUP"], pdf="a.pdf"),     # same exit in two PRs
        _ev(date(2021, 9, 30), exc=["DUP"], pdf="b.pdf"),
        _ev(date(2019, 3, 29), inc=["KEEP"]),
        _ev(date(2020, 3, 27), inc=["DEF"]),                  # announced inclusion...
        _ev(date(2020, 6, 26), inc=["DEF"]),                  # ...deferred: later date wins
    ]
    assert _rows(events) == [
        ("DEF", date(2020, 6, 26), None),
        ("DUP", date(2014, 1, 1), date(2021, 9, 30)),
        ("KEEP", date(2019, 3, 29), None),
        ("REV", date(2018, 9, 28), date(2020, 6, 26)),
    ]


def test_a_replaced_list_is_not_applied():
    """ind_prs15092021 revoked the REITs that ind_prs23082021 put into Nifty Realty."""
    d = date(2021, 9, 30)
    events = [_ev(d, exc=["SOBHA"], inc=["EMBASSY"], pdf="ind_prs23082021.pdf"),
              _ev(d, exc=["HEMIPROP"], inc=["RUSTOMJEE"], pdf="ind_prs15092021.pdf")]
    entry = {"release": "ind_prs15092021.pdf", "supersedes": "ind_prs23082021.pdf", "index_ids": [221]}
    kept = apply_supersessions(events, [entry])
    assert [(e.excluded, e.included) for e in kept] == [(("HEMIPROP",), ("RUSTOMJEE",))]


def test_a_revoked_symbol_leaves_the_rest_of_the_list():
    events = [_ev(date(2024, 3, 28), exc=["VGUARD", "UPL"], inc=["IREDA"], pdf="a.pdf")]
    entry = {"release": "b.pdf", "supersedes": "a.pdf", "excluded": ["VGUARD"], "included": ["IREDA"]}
    kept = apply_supersessions(events, [entry])
    assert [(e.excluded, e.included) for e in kept] == [(("UPL",), ())]


def test_a_supersession_that_matches_nothing_is_an_error():
    entry = {"release": "b.pdf", "supersedes": "missing.pdf"}
    with pytest.raises(ValueError, match="matches nothing"):
        apply_supersessions([_ev(date(2024, 3, 28), exc=["UPL"])], [entry])


def test_every_committed_supersession_applies():
    apply_supersessions(_load_parsed_events(), _load_supersessions())


def test_an_exclusion_brought_forward_ends_on_the_earlier_date():
    """ind_prs07032017 moved SBBJ's exit from 2017-03-31 to 2017-03-16."""
    events = [_ev(date(2017, 3, 31), exc=["SBBJ"], pdf="feb.pdf", pub=date(2017, 2, 16)),
              _ev(date(2017, 3, 16), exc=["SBBJ"], pdf="mar.pdf", pub=date(2017, 3, 7))]
    assert ("SBBJ", date(2014, 1, 1), date(2017, 3, 16)) in _rows(events)


def test_guessed_dates_do_not_move_with_the_calendar_and_can_be_pinned():
    events = [_ev(date(2020, 3, 27), exc=["KEEP"], pub=date(2020, 2, 18))]  # yet KEEP is listed today

    def start(as_of, inferred=None):
        rows = build_intervals({221: [("KEEP", None)]}, events, date(2014, 1, 1), as_of, inferred)
        return [r[2] for r in rows if r[3] is None]

    assert start(date(2026, 12, 23)) == [date(2026, 9, 30)]
    pin = {(221, "KEEP", "include"): date(2021, 3, 31)}
    assert start(date(2026, 12, 23), pin) == start(date(2027, 6, 1), pin) == [date(2021, 3, 31)]


def _later(events, current=("KEEP", "OUT")):
    out = build_intervals({221: [(s, None) for s in current]}, events, date(2014, 1, 1), as_of=date(2026, 12, 23))
    return sorted((r[1], r[2], r[3]) for r in out)


def test_a_change_announced_for_after_the_snapshot_is_applied_on_its_date():
    """ind_prs11122026, read on 2026-12-23, takes effect on 2026-12-31."""
    before = [("KEEP", date(2014, 1, 1), None), ("OUT", date(2014, 1, 1), None)]
    assert _later([]) == before
    review = _ev(date(2026, 12, 31), exc=["OUT"], inc=["NEW"], pub=date(2026, 12, 11))
    assert _later([review]) == [
        ("KEEP", date(2014, 1, 1), None),
        ("NEW", date(2026, 12, 31), None),
        ("OUT", date(2014, 1, 1), date(2026, 12, 31)),
    ]
    moved = _ev(date(2027, 1, 7), exc=["OUT"], inc=["NEW"], pub=date(2026, 12, 28))  # deferred: later date wins
    assert ("NEW", date(2027, 1, 7), None) in _later([review, moved])
    assert ("OUT", date(2014, 1, 1), date(2027, 1, 7)) in _later([review, moved])


@pytest.mark.parametrize("change", [{"exc": ["STRANGER"]}, {"inc": ["KEEP"]}])
def test_an_announced_change_that_contradicts_nse_s_list_stops_the_build(change):
    with pytest.raises(ValueError, match="a release is missing"):
        _later([_ev(date(2026, 12, 31), **change)])
