"""The point-in-time CLIs answer from the published CSVs (no database)."""
import sys

import pytest

from fno_history.code import pit_cli as fno_cli
from index_history.code import pit_cli as index_cli


def _run(cli, monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["pit_cli", *argv])
    cli.main()
    return capsys.readouterr().out


def test_index_changes_2024_nifty50(monkeypatch, capsys):
    out = _run(index_cli, monkeypatch, capsys, "changes", "--index", "Nifty 50", "--from", "2024-01-01", "--to", "2024-12-31")
    plus = [l.split()[1] for l in out.splitlines() if l.startswith("  + ")]
    minus = [l.split()[1] for l in out.splitlines() if l.startswith("  - ")]
    assert plus == ["SHRIRAMFIN", "BEL", "TRENT"]
    assert minus == ["UPL", "DIVISLAB", "LTM"]   # LTIM is stored under its terminal name LTM


@pytest.mark.parametrize("argv, expected", [
    (("was-member", "--index", "Nifty 50", "--symbol", "HDFC", "--as-of", "2023-07-14"), "NO"),
    (("was-member", "--index-id", "217", "--symbol", "shriramfin", "--as-of", "2024-03-28"), "YES"),
    (("was-member", "--index", "NIFTY 500", "--symbol", "ICICILIFE", "--as-of", "2018-06-01"), "YES"),
])
def test_index_was_member(monkeypatch, capsys, argv, expected):
    assert _run(index_cli, monkeypatch, capsys, *argv).strip().endswith(expected)


def test_index_member_count(monkeypatch, capsys):
    out = _run(index_cli, monkeypatch, capsys, "member", "--index", "Nifty 50", "--as-of", "2022-06-15")
    assert out.startswith("# 50 members of index_id=217 on 2022-06-15")
    assert len([l for l in out.splitlines() if l.startswith("  ")]) == 50


def test_unknown_index_name_exits(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        _run(index_cli, monkeypatch, capsys, "member", "--index", "No Such Index", "--as-of", "2022-06-15")


def test_fno_hdil_excluded_after_2018_04_27(monkeypatch, capsys):
    assert "YES" in _run(fno_cli, monkeypatch, capsys, "was-fno", "--symbol", "HDIL", "--as-of", "2018-04-26")
    assert "NO" in _run(fno_cli, monkeypatch, capsys, "was-fno", "--symbol", "HDIL", "--as-of", "2018-04-28")


def test_fno_changes_and_members(monkeypatch, capsys):
    out = _run(fno_cli, monkeypatch, capsys, "changes", "--from", "2024-11-28", "--to", "2024-11-29")
    assert "  + JIOFIN             2024-11-29  NSE/FAOP/65064" in out   # README spot check
    out = _run(fno_cli, monkeypatch, capsys, "members", "--as-of", "2022-06-15")
    n = int(out.split()[1])
    assert n == len([l for l in out.splitlines() if l.startswith("  ")]) and n > 100
