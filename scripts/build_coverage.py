"""Generate COVERAGE.md from committed data — single source of truth for
what's in the repo and how fresh it is. No hand-typed numbers.

Run: python -m scripts.build_coverage
Emits: COVERAGE.md at repo root and index_history/docs/INDEPENDENT_LISTS.md.

All figures are re-derived from the committed CSVs + registry on every run,
so the doc can't drift from the data the way hand-maintained prose does.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "index_history" / "data" / "index_registry.json"
INDEX_CSV = ROOT / "index_history" / "data" / "index_membership_history.csv"
FNO_CSV = ROOT / "fno_history" / "data" / "fno_membership_history.csv"
SHP_FLAT = ROOT / "shareholding_history" / "data" / "parsed" / "_flat.csv"
LISTS_CSV = ROOT / "index_history" / "data" / "independent_lists.csv"
LISTS_MD = ROOT / "index_history" / "docs" / "INDEPENDENT_LISTS.md"
VAL_REPORT = ROOT / "index_history" / "docs" / "validation_report.md"
MANIFEST = ROOT / "index_history" / "data" / "current_snapshot" / "_manifest.csv"
PARSED = ROOT / "index_history" / "data" / "parsed"
OUT = ROOT / "COVERAGE.md"
README = ROOT / "README.md"


def _index_stats(today: str) -> tuple[dict, str]:
    """Per-index: member count on `today` + (first, last) valid_from. Returns
    ({index_name: {...}}, data_through) where data_through = max valid_from."""
    stats: dict[str, dict] = {}
    data_through = ""
    with INDEX_CSV.open() as f:
        for r in csv.DictReader(f):
            name = r["index_name"]
            vf = r.get("valid_from") or ""
            d = stats.setdefault(name, {"current": 0, "first": vf, "last": vf})
            if vf:
                if not d["first"] or vf < d["first"]:
                    d["first"] = vf
                if vf > d["last"]:
                    d["last"] = vf
                if vf > data_through:
                    data_through = vf
            if vf <= today < (r.get("valid_to") or "9999"):
                d["current"] += 1
    return stats, data_through


def _csv_freshness(path: Path, today: str) -> tuple[int, int, int, str]:
    """(rows, members on `today`, dates still to come, max_valid_from) for an interval CSV."""
    rows = members = later = 0
    mx = ""
    with path.open() as f:
        for r in csv.DictReader(f):
            rows += 1
            vf = r.get("valid_from") or ""
            if vf > mx:
                mx = vf
            vt = r.get("valid_to") or ""
            members += vf <= today < (vt or "9999")
            later += (vf > today) + (vt > today)
    return rows, members, later, mx


def _shp_freshness() -> tuple[int, str]:
    """(distinct tickers, max period) for shareholding _flat.csv."""
    ticks = set()
    mx = ""
    with SHP_FLAT.open() as f:
        for r in csv.DictReader(f):
            ticks.add(r["ticker"])
            p = r.get("period") or ""
            if p > mx:
                mx = p
    return len(ticks), mx


def _last_validation() -> str:
    if not VAL_REPORT.exists():
        return "n/a"
    m = re.search(r"Validation Report\s*[—-]\s*(\S+)", VAL_REPORT.read_text())
    return m.group(1) if m else "n/a"


# Names NSE's lists hold and we leave out on purpose (README, "What the history leaves out").
# A list that differs only by these still confirms every name we do have.
LEFT_OUT = {"TATAMTRDVR", "JIOFIN", "ITCHOTELS", "VAML", "VOGL"}


def _lists() -> list[dict]:
    """The rows of independent_lists.csv, with `equal` and `agrees` added."""
    with LISTS_CSV.open() as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["equal"] = not (r["only_ours"] or r["only_nse"])
        r["agrees"] = not r["only_ours"] and set(r["only_nse"].split()) <= LEFT_OUT
    return rows


def _snapshot_date() -> str:
    with MANIFEST.open() as f:
        return max(r["fetched_on"] for r in csv.DictReader(f))


def _support(lists: list[dict], today: str) -> dict[int, dict]:
    """Per index, from lists the build does not use: the first and last that agree with us,
    how many do, and the longest time without one (up to today, whose list is the seed)."""
    out: dict[int, dict] = {}
    for r in lists:
        if r["kind"] == "seed":
            continue
        d = out.setdefault(int(r["index_id"]), {"lists": 0, "dates": {}})
        d["lists"] += 1
        if r["agrees"]:
            d["dates"][r["date"]] = r["source_url"]
    for d in out.values():
        days = sorted(d["dates"])
        d["agree"] = len(days)
        if days:
            d["from"], d["last"], d["url"] = days[0], days[-1], d["dates"][days[0]]
            d["gap"] = max(zip(days, days[1:] + [today]),
                           key=lambda g: date.fromisoformat(g[1]) - date.fromisoformat(g[0]))
    return out


def _score(lists: list[dict]) -> str:
    n = Counter(r["kind"] for r in lists)
    eq = Counter(r["kind"] for r in lists if r["equal"])
    ok = Counter(r["kind"] for r in lists if r["agrees"])
    return (f"**{eq['archived']} of {n['archived']}** archived NSE constituent lists equal ours exactly "
            f"({ok['archived']} if names we leave out on purpose are ignored), and "
            f"**{eq['monthly']} of {n['monthly']}** of NSE's month-end files for Nifty 50 and Next 50 "
            f"({ok['monthly']}). Today's {n['seed']} lists also match, but they seed the build, so they "
            f"prove nothing about the past and are not counted.")


def _pending(today: str) -> tuple[str, list[str]]:
    """(newest release read, the changes in the file that take effect after the snapshot)."""
    newest, lines = "", []
    for path in PARSED.glob("ind_prs*.json"):
        d = json.loads(path.read_text())
        stem = path.stem[7:15]
        newest = max(newest, f"{stem[4:]}-{stem[2:4]}-{stem[:2]}")
        by_day: dict[str, list[str]] = {}
        for ev in d["events"]:
            by_day.setdefault(ev.get("effective_date") or d["effective_date"] or "", []).append(ev["index_name"])
        lines += [f"- **{day}** ([{path.stem}]({d['source_url']})): {', '.join(names)}"
                  for day, names in by_day.items() if day > today]
    return newest, sorted(lines)


def _list_row(r: dict) -> str:
    n = int(r["n_members"])
    ours = n + len(r["only_ours"].split()) - len(r["only_nse"].split())
    return (f"| {r['index_name']} | [{r['date']}]({r['source_url']}) | {ours} | {n} | "
            f"{r['only_ours'] or '·'} | {r['only_nse'] or '·'} | {r['explanation']} |")


def _write_lists_md(lists: list[dict]) -> None:
    head = ["| index | date | ours | NSE | only in ours | only in NSE's | why |",
            "|---|---|--:|--:|---|---|---|"]
    monthly = [r for r in lists if r["kind"] == "monthly"]
    LISTS_MD.write_text("\n".join([
        "# Our history against NSE's own lists",
        "",
        "> Generated by `python -m scripts.build_coverage` from `data/independent_lists.csv`; do not hand-edit.",
        "",
        _score(lists),
        "",
        "`ours` and `NSE` are member counts. NSE's `DUMMY…` placeholders are not counted.",
        "",
        "## Archived constituent lists",
        "",
        "Lists NSE published at the time, as the Internet Archive captured them. The build does not use them.",
        "",
        *head, *(_list_row(r) for r in lists if r["kind"] == "archived"),
        "",
        "## NSE's month-end files, Nifty 50 and Next 50",
        "",
        f"The build does not use these either. {len(monthly)} files from {monthly[0]['date'][:7]} on, each dated by "
        "the month in its own title, because some are filed under another month's name. Only those that differ:",
        "",
        *head, *(_list_row(r) for r in monthly if not r["equal"]),
        "",
        "## Today's lists",
        "",
        "Not independent: the build starts from them. The rows are in the CSV with `kind = seed`.",
    ]) + "\n")


def main():
    lists, snapshot = _lists(), _snapshot_date()
    _write_lists_md(lists)
    support = _support(lists, snapshot)
    newest, pending = _pending(snapshot)
    reg = {i["canonical_name"]: i for i in json.loads(REGISTRY.read_text())["indices"]}
    stats, idx_through = _index_stats(snapshot)
    fno_rows, fno_in, fno_later, fno_through = _csv_freshness(FNO_CSV, snapshot)
    shp_ticks, shp_through = _shp_freshness()

    fam_order = {"broad": 0, "sector": 1, "strategy": 2, "thematic": 3}
    rows = sorted(
        reg.values(),
        key=lambda i: (fam_order.get(i["family"], 9), i["canonical_name"]),
    )

    lines = []
    lines.append("# Coverage")
    lines.append("")
    lines.append("> Generated by `python -m scripts.build_coverage` — do not hand-edit.")
    lines.append("")
    lines.append("| Dataset | Freshness | Shipped in repo |")
    lines.append("|---|---|---|")
    lines.append(f"| Index membership | data through **{idx_through}** | yes — `index_history/data/index_membership_history.csv` |")
    lines.append(f"| F&O membership | data through **{fno_through}** | yes — `fno_history/data/fno_membership_history.csv` |")
    lines.append(f"| Shareholding (PIT) | data through **{shp_through}** ({shp_ticks} symbols) | yes — `shareholding_history/data/parsed/_flat.csv` |")
    lines.append(f"| EOD daily OHLC | rebuilt locally (2020-01-01 → today) | **no** — run `nse_eod` fetch/build |")
    lines.append("")
    lines.append(f"- Last validation run: **{_last_validation()}** "
                 f"(`index_history/docs/validation_report.md`)")
    lines.append(f"- F&O: {fno_rows} intervals, {fno_in} in the segment on {snapshot}. {fno_later} announced entries "
                 "and exits after that day are in the file on their future dates; NSE can still withdraw them.")
    lines.append("")
    lines.append(f"## Indices ({len(rows)})")
    lines.append("")
    lines.append("`current` = members on the snapshot date. `target` = the registry's size "
                 "(its latest step where the size changed; blank for the few thematic indices NSE sets "
                 "no size for). `first`/`last` = earliest / most recent `valid_from`.")
    lines.append("")
    lines.append("**How far to trust an index.** `lists` = NSE lists the build does not use that agree with "
                 "ours, of all we compared; `from` / `latest` = the first and last of them. Every one is a "
                 "single day. Between two lists the history rests on our reading of NSE's releases and on the "
                 "gates, and an error that starts and ends between them would not show: Nifty 500 had one of "
                 "three months in 2020, found by review. `longest gap` is the longest such stretch (`today` = "
                 "up to the snapshot). As a `reliable_from`, `from` is the earliest date to consider, not a "
                 "guarantee; with a long gap or few lists, check the period you use. The differences are in "
                 "[`INDEPENDENT_LISTS.md`](index_history/docs/INDEPENDENT_LISTS.md).")
    lines.append("")
    lines.append("| id | index | family | target | current | first | last | lists | from | latest | longest gap |")
    lines.append("|---|---|---|--:|--:|---|---|---|---|---|---|")
    for i in rows:
        name = i["canonical_name"]
        s = stats.get(name, {"current": 0, "first": "—", "last": "—"})
        tgt = i["sizes"][-1]["n"] if i.get("sizes") else i.get("target_size")
        sup = support.get(i["id"], {"lists": 0, "agree": 0})
        trust = f"{sup['agree']}/{sup['lists']} | — | — | none"
        if sup["agree"]:
            a, b = sup["gap"]
            months = round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.44)
            trust = (f"{sup['agree']}/{sup['lists']} | [{sup['from']}]({sup['url']}) | {sup['last']} | "
                     f"{months} months, {a[:7]} to {'today' if b == snapshot else b[:7]}")
        tgt_s = str(tgt) if tgt else "—"
        flag = " ⚠️" if tgt and tgt != s["current"] else ""
        lines.append(
            f"| {i['id']} | {name} | {i['family']} | {tgt_s} | "
            f"{s['current']}{flag} | {s['first']} | {s['last']} | {trust} |"
        )
    lines.append("")
    lines.append("⚠️ = current member count differs from registry target. "
                 "See README → Coverage and known gaps.")
    lines.append("")
    lines.append("## Limits to know before use")
    lines.append("")
    lines.append(f"- **Current to {snapshot}**, the date of NSE's own lists. NSE releases are read through {newest}. "
                 "Changes they announce for later are "
                 + ("in the file on their future dates, on NSE's word alone: no NSE list confirms them yet, and "
                    "NSE can still revise them. Until then, take members by date, not by an empty `valid_to`:"
                    if pending else "applied too; none is pending."))
    lines += ["  " + p for p in pending]
    lines.append("- **Microcap 250: do not use before 2021-06-12.** 18 of its rows start before the stock "
                 "traded on NSE (gate 10).")
    lines.append("- **Between lists nothing outside NSE's releases confirms the names.** See `longest gap`.")
    lines.append("- **Counts leave out** `TATAMTRDVR` and demerger placeholders: see README → Coverage and known gaps.")
    lines.append("")

    OUT.write_text("\n".join(lines))
    print(f"→ {OUT}  ({len(rows)} indices, index data through {idx_through})")

    text = README.read_text()
    README.write_text(re.sub(
        r"(<!-- SCORE:START[^\n]*-->).*?(<!-- SCORE:END -->)",
        lambda m: f"{m.group(1)}\n{_score(lists)}\n{m.group(2)}", text, flags=re.DOTALL))

    # Refresh the auto-generated freshness block in README between the markers.
    if README.exists():
        block = (
            f"**Data freshness** (auto-generated → [`COVERAGE.md`](COVERAGE.md)): "
            f"index membership through **{idx_through}** · "
            f"F&O through **{fno_through}** · "
            f"shareholding through **{shp_through}** · "
            f"last validated **{_last_validation()[:10]}**."
        )
        text = README.read_text()
        new = re.sub(
            r"(<!-- COVERAGE:START[^\n]*-->).*?(<!-- COVERAGE:END -->)",
            lambda m: m.group(1) + "\n" + block + "\n" + m.group(2),
            text,
            flags=re.DOTALL,
        )
        if new != text:
            README.write_text(new)
            print(f"→ {README} freshness block updated")


if __name__ == "__main__":
    main()
