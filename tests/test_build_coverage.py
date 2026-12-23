"""What COVERAGE.md tells a consumer about trust."""
from scripts import build_coverage as bc


def _list(day, kind="archived", ours="", nse=""):
    r = {"index_id": "221", "date": day, "kind": kind, "only_ours": ours, "only_nse": nse, "source_url": "u"}
    return {**r, "equal": not (ours or nse), "agrees": not ours and set(nse.split()) <= bc.LEFT_OUT}


LISTS = [_list("2015-01-01"), _list("2016-01-01", nse="TATAMTRDVR"), _list("2017-01-01", ours="X", nse="Y"),
         _list("2019-01-01"), _list("2026-12-23", kind="seed")]


def test_todays_lists_do_not_count_as_evidence():
    score = bc._score(LISTS)
    assert "**2 of 4** archived" in score and "(3 if" in score


def test_support_gives_the_longest_time_without_an_agreeing_list():
    s = bc._support(LISTS, "2026-12-23")[221]
    assert (s["agree"], s["lists"], s["from"], s["last"]) == (3, 4, "2015-01-01", "2019-01-01")
    assert s["gap"] == ("2019-01-01", "2026-12-23")


def test_an_announced_change_after_the_snapshot_is_listed():
    newest, pending = bc._pending("2026-12-23")
    assert newest >= "2026-12-22"
    assert any("2026-12-31" in p and "Nifty 500" in p for p in pending)
    assert not bc._pending("9999-12-31")[1]
