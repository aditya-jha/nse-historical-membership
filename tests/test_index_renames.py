"""symbol_renames.json: a rename maps one company to one ticker; a merger does not."""
from datetime import date

from index_history.code import build_history as bh, known_symbols


def test_no_two_tickers_that_traded_together_share_a_new_one():
    """MINDTREE and LTI both traded for years. Mapping both to LTM let MindTree's exclusion
    from Nifty IT close LTI's membership."""
    known = known_symbols.load()
    seen: dict[str, list[tuple[date, date, str]]] = {}
    for old, new in bh._load_renames().items():
        if new != "_DUMMY_DROP" and old in known:
            seen.setdefault(new, []).append((*known[old], old))
    clashes = []
    for new, spans in seen.items():
        spans.sort()
        clashes += [(a[2], b[2], new) for a, b in zip(spans, spans[1:]) if b[0] < a[1]]
    assert not clashes, clashes


def test_absorbed_company_keeps_its_own_symbol():
    renames = bh._load_renames()
    assert "MINDTREE" not in renames and "MSUMI" not in renames
    assert renames["LTI"] == "LTM"
    assert renames["TIPSINDLTD"] == "TIPSMUSIC" and renames["AEGISCHEM"] == "AEGISLOG"
