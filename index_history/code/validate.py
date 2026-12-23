"""Validation gates for index_membership_history.csv.

Writes the result to docs/validation_report.md and exits 1 when any gate but G5 fails.
No database: everything reads from the CSV, the registry and committed files.

Gates:
  1. Snapshot match                members per index == current_snapshot CSV, on the day it was fetched.
  2. Internal consistency          Nifty subsumption (Next 50 ⊆ N100, N100 ⊆ N500, ...) and
                                   sector ⊆ Nifty 500. Like gate 4, on every date up to the last
                                   change in the file, announced ones included.
  3. Famous transitions            hand-curated PIT checks across all four families.
  4. Cardinality                   |members(t)| == the registry's size at t, on every date the
                                   membership changes. Sector sizes are dated (`sizes`).
  5. Wayback archive cross-check   network; live diff against archived NSE lists. Reported
                                   only: an archived copy can be stale.
  6. Known tickers                 every symbol was an NSE ticker during its membership.
  7. Guessed dates                 no `inferred-` row after 2018 that is not in
                                   manual_overrides/inferred_dates.json with a reason.
  8. Independent NSE lists         each list in data/independent_lists.csv equals ours on its
                                   date, but for the differences explained there.
  9. Release dates                 every date a release calls effective is on one of its events,
                                   or explained in manual_overrides/reviewed_dates.json.
 10. Listed before joining         no membership starts before the stock traded on NSE.

Run: python -m index_history.code.validate [--skip-wayback]
"""
from __future__ import annotations
import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "index_membership_history.csv"
SNAPSHOT_DIR = ROOT / "data" / "current_snapshot"
RENAMES_PATH = ROOT / "data" / "manual_overrides" / "symbol_renames.json"
INFERRED_PATH = ROOT / "data" / "manual_overrides" / "inferred_dates.json"
REVIEWED_DATES_PATH = ROOT / "data" / "manual_overrides" / "reviewed_dates.json"
PARSED_DIR = ROOT / "data" / "parsed"
EVIDENCE_PATH = ROOT / "data" / "independent_lists.csv"
REPORT_PATH = ROOT / "docs" / "validation_report.md"

sys.path.insert(0, str(ROOT.parent))
from index_history.code import known_symbols, registry as _reg  # noqa: E402


# ---------- canonicalisation ----------

def _load_renames() -> dict[str, str]:
    rd = json.loads(RENAMES_PATH.read_text())
    direct = {r["old"].upper().strip(): r["new"].upper().strip()
              for r in rd.get("renames", [])
              if r.get("old") and r.get("new") and r["old"] != r["new"]}
    out: dict[str, str] = {}
    for old in direct:
        seen = {old}; cur = direct[old]
        while cur in direct and cur not in seen:
            seen.add(cur); cur = direct[cur]
        out[old] = cur
    return out


RENAMES = _load_renames()


def canon(s: str) -> str:
    s = s.upper().strip()
    out = RENAMES.get(s, s)
    return "" if out == "_DUMMY_DROP" else out


# ---------- data loaders ----------

def load_intervals() -> dict[int, list[tuple[date, Optional[date], str]]]:
    iv: dict[int, list] = defaultdict(list)
    with open(CSV_PATH) as f:
        for r in csv.DictReader(f):
            idx = int(r["index_id"])
            vf = date.fromisoformat(r["valid_from"])
            vt = date.fromisoformat(r["valid_to"]) if r["valid_to"] else None
            s = canon(r["symbol"])
            if s:
                iv[idx].append((vf, vt, s))
    return dict(iv)


def load_rows() -> list[dict]:
    with open(CSV_PATH) as f:
        return list(csv.DictReader(f))


def members_at(iv, idx: int, on: date) -> set[str]:
    return {sym for vf, vt, sym in iv.get(idx, []) if vf <= on and (vt is None or vt > on)}


def load_snapshot(slug: str) -> set[str]:
    """Load NSE's published current-membership CSV. Filters out DUMMY*/TEMP*
    placeholders that NSE inserts during demerger / corporate-action transitions
    (e.g. DUMMYVEDL1..4 during the 2024 Vedanta demerger) — these are not real
    members and would produce spurious mismatches in Gate 1."""
    p = SNAPSHOT_DIR / f"{slug}.csv"
    if not p.exists():
        return set()
    out = set()
    with p.open() as f:
        for r in csv.DictReader(f):
            raw = (r.get("symbol", "") or "").upper().strip()
            if not raw or raw.startswith("DUMMY") or raw.startswith("TEMP"):
                continue
            sym = canon(raw)
            if sym:
                out.add(sym)
    return out


def snapshot_date() -> date:
    with (SNAPSHOT_DIR / "_manifest.csv").open() as f:
        return max(date.fromisoformat(r["fetched_on"]) for r in csv.DictReader(f))


def horizon(iv) -> date:
    """Today, or the last change in the file if NSE has announced one for later."""
    return max([date.today()] + [d for rows in iv.values() for vf, vt, _ in rows for d in (vf, vt) if d])


# ---------- Gate 1: snapshot match ----------

def gate_snapshot_match(iv, specs) -> tuple[int, int, list[str]]:
    """A list says who was in on the day it was fetched, so that is the day to compare."""
    today = snapshot_date()
    print(f"=== Gate 1: snapshot match ({today}) ===")
    fail = total = 0
    fail_lines: list[str] = []
    for s in specs:
        snap = load_snapshot(s.snapshot_slug)
        if not snap:
            continue  # missing snapshot — skip silently
        ours = members_at(iv, s.id, today)
        only_ours = ours - snap
        only_snap = snap - ours
        total += 1
        if only_ours or only_snap:
            fail += 1
            line = (f"  FAIL  {s.canonical_name:38s}  "
                    f"+{len(only_ours)} ours / +{len(only_snap)} snap")
            fail_lines.append(line)
            if len(fail_lines) <= 30:
                print(line)
                if only_ours: print(f"        only-ours sample: {sorted(only_ours)[:6]}")
                if only_snap: print(f"        only-snap sample: {sorted(only_snap)[:6]}")
    if fail == 0:
        print(f"  ✓ all {total} indices match their published snapshot")
    print(f"  Result: {fail}/{total} mismatches\n")
    return fail, total, fail_lines


# ---------- Gate 2: internal consistency ----------

# A sector index did not have to stay inside Nifty 500 until the 2020-06-26 review: before it,
# companies had to "rank within top 800". ind_prs18022020 part A changed that to "form part of
# NIFTY 500 ... In case the number of eligible stocks ... falls below 10, then deficit number of
# stocks shall be selected from ... top 800". So outsiders are now allowed only below 10 insiders.
SECTORS_FROM_N500_SINCE = date(2020, 6, 26)
SECTOR_MIN_FROM_N500 = 10
# Every public sector bank traded on NSE is eligible for Nifty PSU Bank, in Nifty 500 or not
# (ind_prs16122019, part B).
PSU_BANK = 1009


def allowed_outside_n500(idx: int, on: date, n_inside: int) -> bool:
    return 1001 <= idx <= 1015 and (
        on < SECTORS_FROM_N500_SINCE or idx == PSU_BANK or n_inside < SECTOR_MIN_FROM_N500)


PARTITIONS = [
    (219, (217, 218), date(2014, 1, 1), "Nifty 100 = Nifty 50 + Next 50"),
    (221, (219, 223, 227), date(2016, 4, 1), "Nifty 500 = Nifty 100 + Midcap 150 + Smallcap 250"),
]


def gate_internal_consistency(iv, today: Optional[date] = None) -> tuple[int, int, list[str]]:
    """Assert subsumption on every date either index changes."""
    print("=== Gate 2: internal consistency ===")
    invariants = [
        # (subset_idx, superset_idx, name)
        (217, 219, "Nifty 50 ⊆ Nifty 100"),
        (218, 219, "Nifty Next 50 ⊆ Nifty 100"),
        (219, 221, "Nifty 100 ⊆ Nifty 500"),
        (223, 221, "Nifty Midcap 150 ⊆ Nifty 500"),
        (227, 221, "Nifty Smallcap 250 ⊆ Nifty 500"),
        # Sectors, within allowed_outside_n500.
        (1001, 221, "Nifty Bank ⊆ Nifty 500"),
        (1002, 221, "Nifty IT ⊆ Nifty 500"),
        (1003, 221, "Nifty FMCG ⊆ Nifty 500"),
        (1004, 221, "Nifty Pharma ⊆ Nifty 500"),
        (1005, 221, "Nifty Auto ⊆ Nifty 500"),
        (1006, 221, "Nifty Metal ⊆ Nifty 500"),
        (1007, 221, "Nifty Realty ⊆ Nifty 500"),
        (1008, 221, "Nifty Energy ⊆ Nifty 500"),
        (1009, 221, "Nifty PSU Bank ⊆ Nifty 500"),
        (1010, 221, "Nifty Private Bank ⊆ Nifty 500"),
        (1011, 221, "Nifty Healthcare ⊆ Nifty 500"),
        (1012, 221, "Nifty Financial Services ⊆ Nifty 500"),
        (1013, 221, "Nifty Media ⊆ Nifty 500"),
        (1014, 221, "Nifty Consumer Durables ⊆ Nifty 500"),
        (1015, 221, "Nifty Oil & Gas ⊆ Nifty 500"),
    ]
    today = today or horizon(iv)
    fail = total = 0
    fail_lines: list[str] = []
    for sub_idx, sup_idx, name in invariants:
        samples = sorted({d for i in (sub_idx, sup_idx) for vf, vt, _ in iv.get(i, [])
                          for d in (vf, vt) if d and d <= today})
        violations = 0
        worst_d, worst_n = None, 0
        for d in samples:
            sub = members_at(iv, sub_idx, d)
            sup = members_at(iv, sup_idx, d)
            if not sub or not sup:
                continue
            extra = sub - sup
            if extra and not allowed_outside_n500(sub_idx, d, len(sub & sup)):
                violations += 1
                if len(extra) > worst_n:
                    worst_n, worst_d = len(extra), d
        total += 1
        if violations:
            fail += 1
            line = (f"  FAIL  {name:42s}  "
                    f"violated on {violations}/{len(samples)} dates  "
                    f"(worst: {worst_n} extra symbols on {worst_d})")
            fail_lines.append(line)
            print(line)
    # NSE builds these indices as exact sums, and each has its own table in every release.
    for whole, parts, since, name in PARTITIONS:
        total += 1
        days = sorted({d for i in (whole, *parts) for vf, vt, _ in iv.get(i, [])
                       for d in (vf, vt) if d and since <= d <= today})
        broken = [d for d in days
                  if sorted(x for i in parts for x in members_at(iv, i, d)) != sorted(members_at(iv, whole, d))]
        if broken:
            fail += 1
            line = f"  FAIL  {name:42s}  broken on {len(broken)}/{len(days)} dates (first: {broken[0]})"
            fail_lines.append(line)
            print(line)
    if fail == 0:
        print(f"  ✓ all {total} subsumption invariants hold on every date a membership changes")
    print(f"  Result: {fail}/{total} invariants failed\n")
    return fail, total, fail_lines


# ---------- Gate 3: famous transitions ----------

FAMOUS = [
    # Nifty 50 / Nifty 500 — broad
    ("HDFC absent post-merger",                            217, "HDFC",       date(2023, 7, 14), False),
    ("HDFCBANK still in Nifty 50 on merger day",           217, "HDFCBANK",   date(2023, 7, 14), True),
    ("SHRIRAMFIN added 2024-03-28",                        217, "SHRIRAMFIN", date(2024, 3, 28), True),
    ("UPL excluded 2024-03-28",                            217, "UPL",        date(2024, 3, 28), False),
    ("BPCL was member on 2022-01-01",                      217, "BPCL",       date(2022, 1, 1),  True),
    ("ETERNAL (was ZOMATO) joined Nifty 50 in Mar 2025",   217, "ETERNAL",    date(2025, 4, 1),  True),
    ("ETERNAL NOT in Nifty 50 pre-Mar 2025",               217, "ETERNAL",    date(2024, 12, 31),False),
    ("INDIGO joined Nifty 50 on 2025-09-30",               217, "INDIGO",     date(2025, 10, 1), True),
    ("MAXHEALTH joined Nifty 50 on 2025-09-30",            217, "MAXHEALTH",  date(2025, 10, 1), True),
    ("HEROMOTOCO excluded from Nifty 50 on 2025-09-30",    217, "HEROMOTOCO", date(2025, 10, 1), False),
    ("INDUSINDBK excluded from Nifty 50 on 2025-09-30",    217, "INDUSINDBK", date(2025, 10, 1), False),
    ("ATGL (was ADANIGAS) member of Nifty 500 in 2021",    221, "ATGL",       date(2021, 6, 1),  True),
    ("LTM (was LTI→LTIM) member of Nifty 500 in 2022",     221, "LTM",        date(2022, 12, 31),True),
    ("MINDTREE a member of its own until absorbed",        221, "MINDTREE",   date(2022, 9, 29), True),
    ("MINDTREE gone from 2022-09-30",                      221, "MINDTREE",   date(2022, 9, 30), False),
    ("LTM (was LTI) still in Nifty IT when MINDTREE leaves", 1002, "LTM",     date(2022, 9, 30), True),
    ("ICICILIFE (was ICICIPRULI) member of Nifty 500 in 2018", 221, "ICICILIFE", date(2018, 6, 1), True),
    ("HEGAM (was HEG) member of Nifty 500 in 2019",        221, "HEGAM",      date(2019, 6, 1),  True),
    ("HEGAM still in Nifty 500 the day before the 2026-12-31 review", 221, "HEGAM", date(2026, 12, 30), True),
    ("HEGAM out of Nifty 500 from 2026-12-31",             221, "HEGAM",      date(2026, 12, 31), False),
    ("DHOOTTRANS not in Nifty 500 before 2026-12-31",      221, "DHOOTTRANS", date(2026, 12, 30), False),
    ("DHOOTTRANS in Nifty 500 from 2026-12-31",            221, "DHOOTTRANS", date(2026, 12, 31), True),

    # Sector — Nifty Bank
    ("HDFC merged into HDFCBANK — HDFC absent from Nifty Bank post-2023-07-13",
                                                            1001, "HDFC",       date(2023, 7, 14), False),
    ("HDFCBANK is in Nifty Bank today",                     1001, "HDFCBANK",   date.today(),       True),
    ("ICICIBANK is in Nifty Bank today",                    1001, "ICICIBANK",  date.today(),       True),

    # Sector — Nifty IT
    ("TCS is in Nifty IT today",                            1002, "TCS",        date.today(),       True),
    ("INFY is in Nifty IT today",                           1002, "INFY",       date.today(),       True),
    ("LTM (was LTIM) is in Nifty IT today",                 1002, "LTM",        date.today(),       True),

    # Sector — Nifty FMCG
    ("HINDUNILVR is in Nifty FMCG today",                   1003, "HINDUNILVR", date.today(),       True),
    ("ITC is in Nifty FMCG today",                          1003, "ITC",        date.today(),       True),

    # Sector — Nifty Pharma
    ("SUNPHARMA is in Nifty Pharma today",                  1004, "SUNPHARMA",  date.today(),       True),
    ("CIPLA is in Nifty Pharma today",                      1004, "CIPLA",      date.today(),       True),

    # Sector — Nifty Auto
    ("MARUTI is in Nifty Auto today",                       1005, "MARUTI",     date.today(),       True),
    ("M&M is in Nifty Auto today",                          1005, "M&M",        date.today(),       True),

    # Strategy — Nifty Alpha 50 — symbols cycle quickly so today-only checks
    # would be fragile; check the snapshot match instead (already in Gate 1).

    # Thematic — Nifty CPSE
    ("ONGC is in Nifty CPSE today",                         3003, "ONGC",       date.today(),       True),
    ("GAIL leaves Nifty CPSE 2018-10-26 (a scanned release)", 3003, "GAIL",    date(2018, 10, 25), True),
    ("NTPC joins Nifty CPSE 2018-10-26",                    3003, "NTPC",       date(2018, 10, 25), False),
    ("NTPC in Nifty CPSE from 2018-10-26",                  3003, "NTPC",       date(2018, 10, 26), True),
    ("GAYAPROJ still in Nifty 500: March 2020 was deferred", 221, "GAYAPROJ",   date(2020, 6, 25), True),
    ("FLUOROCHEM in Nifty Smallcap 250 only from June 2020", 227, "FLUOROCHEM", date(2020, 6, 25), False),
    ("FLUOROCHEM in Nifty Smallcap 250 from 2020-06-26",    227, "FLUOROCHEM", date(2020, 6, 26), True),
    ("TATASTEEL in Nifty Alpha 50 from 2016-10-24, not 11-15", 2001, "TATASTEEL", date(2016, 10, 24), True),
    ("COALINDIA is in Nifty CPSE today",                    3003, "COALINDIA",  date.today(),       True),

    # Thematic — Nifty MNC
    ("HINDUNILVR is in Nifty MNC today",                    3005, "HINDUNILVR", date.today(),       True),

    # Thematic — Nifty Services Sector
    ("HDFCBANK is in Nifty Services today",                 3007, "HDFCBANK",   date.today(),       True),
]


def gate_famous(iv) -> tuple[int, int, list[str]]:
    print("=== Gate 3: famous transitions ===")
    fail = 0
    fail_lines: list[str] = []
    for desc, idx, sym, on, expected in FAMOUS:
        actual = canon(sym) in members_at(iv, idx, on)
        status = "PASS" if actual == expected else "FAIL"
        if actual != expected:
            fail += 1
            fail_lines.append(f"  [FAIL] {desc} — {sym}@{on}: expected={expected} got={actual}")
        print(f"  [{status}] {desc} — {sym} on {on}: expected={expected} got={actual}")
    print(f"  Result: {fail}/{len(FAMOUS)} failures\n")
    return fail, len(FAMOUS), fail_lines


# ---------- Gate 4: cardinality ----------

def gate_cardinality(iv, specs, today: Optional[date] = None) -> tuple[int, int, list[str]]:
    """The member count can only change where an interval opens or closes, so checking
    those dates checks every day."""
    print("=== Gate 4: daily cardinality ===")
    today = today or horizon(iv)
    fail_lines: list[str] = []
    total = 0
    unsized = []
    by_basis = Counter()
    for s in specs:
        if s.target_size is None and not s.sizes:
            unsized.append(s.canonical_name)
            continue
        changes = {d for vf, vt, _ in iv.get(s.id, []) for d in (vf, vt) if d and d <= today}
        for d in sorted(changes | {f for f, _ in s.sizes if s.launch_date <= f <= today}):
            if d < s.launch_date:
                continue
            total += 1
            by_basis[s.basis_on(d)] += 1
            n, want = len(members_at(iv, s.id, d)), s.size_on(d)
            if n != want:
                fail_lines.append(f"  FAIL  {d}  {s.canonical_name:32s}  {n} (expected {want})")
    for line in fail_lines[:60]: print(line)
    if len(fail_lines) > 60:
        print(f"  ... ({len(fail_lines) - 60} more)")
    print(f"  Not checked, NSE sets no size: {', '.join(unsized) or 'none'}")
    print(f"  Where the expected size comes from: {by_basis['stated']} dates from an NSE document or the index's "
          f"definition; {by_basis['list']} from an NSE list gate 8 also uses; {by_basis['derived']} worked out "
          f"from the releases that build the history (a consistency check, not independent)")
    print(f"  Result: {len(fail_lines)}/{total} cardinality failures\n")
    return len(fail_lines), total, fail_lines


# ---------- Gate 6: known tickers ----------

def gate_known_symbols(rows: list[dict]) -> tuple[int, int, list[str]]:
    """A word from the release's prose ("NIFTY", "NSE") or OCR damage ("SHTV") is not a
    ticker. A stock is stored under its latest symbol, so any ticker in its rename chain
    may cover the date."""
    print("=== Gate 6: known tickers ===")
    chain: dict[str, set[str]] = defaultdict(set)
    for old, new in RENAMES.items():
        chain[new].add(old)
    fail_lines = []
    for r in rows:
        names = {r["symbol"]} | chain[r["symbol"]]
        last_day = r["valid_to"] or None
        reasons = [known_symbols.problem(n, last_day) for n in sorted(names)]
        if all(reasons):
            fail_lines.append(f"  FAIL  {r['index_name']}: {r['symbol']} "
                              f"{r['valid_from']}..{r['valid_to'] or 'now'}: {reasons[0]}")
    for line in fail_lines: print(line)
    print(f"  Result: {len(fail_lines)}/{len(rows)} rows with a symbol that is not a ticker\n")
    return len(fail_lines), len(rows), fail_lines


# ---------- Gate 7: guessed dates ----------

GUESS_FREE_FROM = date(2018, 1, 1)


def load_allowed_guesses(path: Path = INFERRED_PATH) -> dict[tuple[int, str, str], str]:
    """{(index_id, symbol, "include" | "exclude"): reason}"""
    return {(r["index_id"], canon(r["symbol"]), r["kind"]): r.get("reason", "").strip()
            for r in json.loads(path.read_text())["rows"]}


def gate_guessed_dates(rows: list[dict], allowed: dict[tuple[int, str, str], str]) -> tuple[int, int, list[str]]:
    print("=== Gate 7: guessed dates ===")
    fail_lines, total = [], 0
    for r in rows:
        for kind, day in (("include", r["valid_from"]), ("exclude", r["valid_to"])):
            if f"inferred-{kind}" not in (r["notes"] or ""):
                continue
            total += 1
            if (date.fromisoformat(day) >= GUESS_FREE_FROM
                    and not allowed.get((int(r["index_id"]), r["symbol"], kind))):
                fail_lines.append(f"  FAIL  {r['index_name']}: {r['symbol']} {kind} on {day} is a guess: "
                                  f"find the release, or list it in inferred_dates.json with a reason")
    for line in fail_lines: print(line)
    print(f"  Result: {len(fail_lines)} not allowed, of {total} guessed dates\n")
    return len(fail_lines), total, fail_lines


# ---------- Gate 8: independent NSE lists ----------

LIST_KINDS = {
    "archived": "constituent lists NSE published at the time, as archived",
    "monthly": "NSE's month-end constituent files for Nifty 50 and Next 50",
    "seed": "today's lists. NOT independent: the build starts from them",
}


def gate_independent_lists(iv, path: Path = EVIDENCE_PATH) -> tuple[int, int, list[str]]:
    """Lists NSE published on a date, kept as facts. `only_ours` / `only_nse` name the
    differences `explanation` accounts for; anything else fails."""
    print("=== Gate 8: independent NSE lists ===")
    fail_lines, exact, kinds = [], Counter(), Counter()
    with path.open() as f:
        for r in csv.DictReader(f):
            kinds[r["kind"]] += 1
            day = date.fromisoformat(r["date"])
            # A share class we leave out on purpose (canon gives "") still shows as a difference.
            nse = {canon(s) or s for s in r["symbols"].split()}
            ours = members_at(iv, int(r["index_id"]), day)
            got = (" ".join(sorted(ours - nse)), " ".join(sorted(nse - ours)))
            exact[r["kind"]] += got == ("", "")
            if got != (r["only_ours"], r["only_nse"]) or (any(got) and not r["explanation"]):
                fail_lines.append(f"  FAIL  {r['index_name']} {day}: only ours [{got[0]}], only NSE [{got[1]}]")
    for line in fail_lines: print(line)
    total = sum(kinds.values())
    for kind, what in LIST_KINDS.items():
        print(f"  {exact[kind]} of {kinds[kind]} equal ours exactly: {what}")
    print(f"  Result: {len(fail_lines)}/{total} unexplained\n")
    return len(fail_lines), total, fail_lines


# ---------- Gate 9: release dates ----------

def load_reviewed_dates(path: Path = REVIEWED_DATES_PATH) -> dict[str, set[str]]:
    """{release: dates in its text that belong to nothing we track}"""
    rows = json.loads(path.read_text())["releases"]
    assert all(r["reason"].strip() for r in rows), "every reviewed date needs a reason"
    return {r["release"]: set(r["not_ours"]) for r in rows}


def gate_release_dates(parsed: dict[str, dict], reviewed: dict[str, set[str]]) -> tuple[int, int, list[str]]:
    """The parser gives every table a release's first date. A release with a date per part
    (ind_prs17102016) needs the date on its events."""
    print("=== Gate 9: release dates ===")
    fail_lines, total = [], 0
    for stem, d in sorted(parsed.items()):
        if not d["events"] or not d.get("dates_in_text"):
            continue
        total += 1
        ours = {ev.get("effective_date") or d["effective_date"] for ev in d["events"]}
        left = set(d["dates_in_text"]) - ours
        if left != reviewed.get(stem, set()):
            fail_lines.append(f"  FAIL  {stem}: its text also calls {sorted(left)} effective, our events only "
                              f"{sorted(ours)}: date the events, or explain it in reviewed_dates.json")
    for stem in sorted(set(reviewed) - {s for s, d in parsed.items() if d.get("dates_in_text")}):
        fail_lines.append(f"  FAIL  {stem}: listed in reviewed_dates.json but has no such date")
    for line in fail_lines: print(line)
    print(f"  Result: {len(fail_lines)}/{total} releases with more than one date and a wrong or unread one\n")
    return len(fail_lines), total, fail_lines


def load_parsed() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in PARSED_DIR.glob("*.json")}


# ---------- Gate 10: listed before joining ----------

# known_symbols samples one day a month before 2020.
LISTING_SLACK = timedelta(days=35)
# Microcap 250 starts at its launch with the names of its first review, so until the first NSE list
# it holds stocks not yet on NSE. COVERAGE.md and the README tell consumers not to use it before.
MICROCAP, MICROCAP_USABLE_FROM = 228, date(2021, 6, 12)


def gate_listed_before_joining(rows: list[dict]) -> tuple[int, int, list[str]]:
    print("=== Gate 10: listed before joining ===")
    chain: dict[str, set[str]] = defaultdict(set)
    for old, new in RENAMES.items():
        chain[new].add(old)
    seen = known_symbols.load()
    fail_lines, known = [], 0
    for r in rows:
        first = min((seen[n][0] for n in {r["symbol"]} | chain[r["symbol"]] if n in seen), default=None)
        start = date.fromisoformat(r["valid_from"])
        if first is None or start >= first - LISTING_SLACK:  # an unknown symbol is gate 6's
            continue
        if int(r["index_id"]) == MICROCAP and start < MICROCAP_USABLE_FROM:
            known += 1
            continue
        fail_lines.append(f"  FAIL  {r['index_name']}: {r['symbol']} from {start}, but first traded {first}")
    for line in fail_lines: print(line)
    print(f"  Known: {known} Nifty Microcap 250 rows start before the stock traded on NSE "
          f"(do not use that index before {MICROCAP_USABLE_FROM})")
    print(f"  Result: {len(fail_lines)}/{len(rows)} rows start before the stock traded\n")
    return len(fail_lines), len(rows), fail_lines


# ---------- Gate 5: Wayback cross-check ----------

# Wayback's coverage of archives.nseindia.com CSVs is sparse and concentrated
# in 2021+. Rather than fix a list of target dates and hope a Wayback snapshot
# exists nearby, the gate iterates every snapshot CDX returns and checks our
# reconstruction at the snapshot's exact timestamp. Cap at MAX_WB_PER_INDEX to
# keep runtime bounded.
MAX_WB_PER_INDEX = 8


_CDX_CACHE: dict[str, list[tuple[str, str]]] = {}


def _wayback_cdx(url: str) -> list[tuple[str, str]]:
    """Return [(timestamp, original_url)] for every 200-status snapshot of `url`.
    Cached so we don't refetch per target date.
    """
    if url in _CDX_CACHE:
        return _CDX_CACHE[url]
    import requests  # only gate 5 needs the network
    try:
        r = requests.get(
            "https://web.archive.org/cdx/search/cdx",
            params={"url": url, "output": "json",
                    "filter": "statuscode:200", "fl": "timestamp,original"},
            timeout=60,
        )
        if r.status_code != 200:
            _CDX_CACHE[url] = []
            return []
        rows = r.json()
        _CDX_CACHE[url] = [(t, u) for t, u in rows[1:]]  # drop header row
    except (requests.RequestException, ValueError):
        _CDX_CACHE[url] = []
    return _CDX_CACHE[url]


def _fetch_wayback_at(ts: str, original: str) -> Optional[tuple[set[str], str]]:
    """Fetch a specific Wayback snapshot. Returns (symbols, ISO date)."""
    import requests
    wb = f"https://web.archive.org/web/{ts}id_/{original}"
    try:
        r = requests.get(wb, timeout=60)
    except requests.RequestException:
        return None
    if r.status_code != 200 or "html" in r.headers.get("Content-Type", "").lower():
        return None
    try:
        rows = list(csv.DictReader(io.StringIO(r.text)))
    except Exception:
        return None
    syms = set()
    for row in rows:
        raw = (row.get("Symbol", "") or "").upper().strip()
        if not raw or raw.startswith("DUMMY") or raw.startswith("TEMP"):
            continue
        c = canon(raw)
        if c: syms.add(c)
    if not syms:
        return None
    snap_d = datetime.strptime(ts[:8], "%Y%m%d").date()
    return (syms, snap_d.isoformat())


def _spread_snapshots(
    snaps: list[tuple[str, str]], k: int
) -> list[tuple[str, str]]:
    """Pick up to k snapshots evenly spread across time, deduped by month."""
    by_month: dict[str, tuple[str, str]] = {}
    for ts, orig in snaps:
        by_month.setdefault(ts[:6], (ts, orig))
    monthly = sorted(by_month.values())
    if len(monthly) <= k:
        return monthly
    step = len(monthly) / k
    return [monthly[int(i * step)] for i in range(k)]


def gate_wayback(iv, specs, max_indices: Optional[int] = None) -> tuple[int, int, list[str]]:
    """For each archive-mirrored index, query Wayback CDX for every snapshot
    of its CSV, sample up to MAX_WB_PER_INDEX evenly across time, and compare
    each against our reconstruction at that snapshot's exact date."""
    print("=== Gate 5: Wayback archive cross-check ===")
    targets = [s for s in specs if not s.snapshot_url.startswith("nseapi:")]
    if max_indices:
        targets = targets[:max_indices]
    print(f"    {len(targets)} archive-mirrored indices "
          f"(up to {MAX_WB_PER_INDEX} samples each)")

    fail = total = no_snap = 0
    fail_lines: list[str] = []
    drift_by_index: dict[int, list[int]] = defaultdict(list)
    for s in targets:
        snaps = _wayback_cdx(s.snapshot_url)
        if not snaps:
            no_snap += 1
            continue
        sampled = _spread_snapshots(snaps, MAX_WB_PER_INDEX)
        for ts, original in sampled:
            result = _fetch_wayback_at(ts, original)
            if result is None:
                continue
            wb, snap_date = result
            cmp_d = date.fromisoformat(snap_date)
            if cmp_d < s.launch_date:
                continue
            ours = members_at(iv, s.id, cmp_d)
            extra_ours = ours - wb
            extra_wb = wb - ours
            total += 1
            drift = len(extra_ours) + len(extra_wb)
            drift_by_index[s.id].append(drift)
            if drift > 0:
                fail += 1
                if len(fail_lines) < 40:
                    fail_lines.append(
                        f"  DRIFT  {snap_date}  {s.canonical_name:32s}  "
                        f"+{len(extra_ours)} ours / +{len(extra_wb)} wb"
                    )
    for line in fail_lines: print(line)
    if fail > 40:
        print(f"  ... ({fail - 40} more)")
    print(f"  (indices with no Wayback CDX coverage: {no_snap})")
    print(f"  Result: {fail}/{total} cross-checks with non-zero drift\n")
    if drift_by_index:
        print("  Mean drift per index (lower = better; n = #snapshots checked):")
        rows = [(specs_by_id[idx].canonical_name, sum(d) / len(d), len(d))
                for idx, d in drift_by_index.items() if d]
        for name, mean, n in sorted(rows, key=lambda x: x[1]):
            print(f"    {name:32s}  mean={mean:5.1f}  (n={n})")
        print()
    return fail, total, fail_lines


# ---------- main ----------

specs_by_id: dict[int, _reg.IndexSpec] = {}


def main() -> int:
    global specs_by_id
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-wayback", action="store_true",
                    help="Skip Gate 5 (network-bound, slow).")
    ap.add_argument("--wayback-max-indices", type=int, default=None,
                    help="Limit Gate 5 to the first N indices (faster smoke test).")
    args = ap.parse_args()

    iv = load_intervals()
    specs = list(_reg.load())
    specs_by_id = {s.id: s for s in specs}

    import io as _io, contextlib
    buf = _io.StringIO()

    class Tee:
        def __init__(self, *streams): self.streams = streams
        def write(self, s):
            for st in self.streams: st.write(s)
        def flush(self):
            for st in self.streams: st.flush()

    with contextlib.redirect_stdout(Tee(sys.stdout, buf)):
        print(f"# Validation Report — {datetime.now().isoformat(timespec='seconds')}")
        print()
        print(f"Indices: {len(specs)} ({sum(1 for s in specs if s.family=='broad')} broad, "
              f"{sum(1 for s in specs if s.family=='sector')} sector, "
              f"{sum(1 for s in specs if s.family=='strategy')} strategy, "
              f"{sum(1 for s in specs if s.family=='thematic')} thematic).")
        print(f"Source: {CSV_PATH.relative_to(ROOT.parent)}")
        print()

        rows = load_rows()
        gates = {
            "Gate 1 snapshot match": gate_snapshot_match(iv, specs),
            "Gate 2 internal consistency": gate_internal_consistency(iv),
            "Gate 3 famous transitions": gate_famous(iv),
            "Gate 4 daily cardinality": gate_cardinality(iv, specs),
            "Gate 6 known tickers": gate_known_symbols(rows),
            "Gate 7 guessed dates": gate_guessed_dates(rows, load_allowed_guesses()),
            "Gate 8 independent NSE lists": gate_independent_lists(iv),
            "Gate 9 release dates": gate_release_dates(load_parsed(), load_reviewed_dates()),
            "Gate 10 listed before joining": gate_listed_before_joining(rows),
        }
        failed = sum(g[0] for g in gates.values())
        if args.skip_wayback:
            print("=== Gate 5: SKIPPED ===\n")
        else:
            gates["Gate 5 Wayback (reported only)"] = gate_wayback(iv, specs, max_indices=args.wayback_max_indices)

        print("=== Summary ===")
        for name, (bad, total, _) in gates.items():
            print(f"  {name:32s}: {bad} / {total} failed")
        print(f"  {'FAIL' if failed else 'PASS'}")

    REPORT_PATH.write_text(buf.getvalue())
    print(f"\nWrote {REPORT_PATH}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
