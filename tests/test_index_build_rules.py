"""index_history build rules on synthetic events: no event erases earlier membership."""
from datetime import date

from index_history.code.build_history import Event, build_intervals


def _ev(d, exc=(), inc=(), pdf="x.pdf"):
    return Event(d, None, 221, tuple(exc), tuple(inc), "", pdf)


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
