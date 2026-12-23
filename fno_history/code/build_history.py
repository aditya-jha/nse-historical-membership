"""Build fno_membership_history from parsed FAOP introduction/exclusion events.

Algorithm: read the notices in the order NSE made them.
  - An `introduction` opens an interval, an `exclusion` closes it. A stock that comes back
    gets a new interval.
  - A `withdrawal` removes an announced entry before it starts.
  - A `cancels_circular` drops the circular it names, as if never announced.
  - A new date for an entry or exit that has not come yet replaces the old date.
  - Anything else that does not fit stops the build and names the circular: a person reads it
    and enters it in data/manual_events.json. A wrong guess here is a stock wrongly in or out
    of F&O for years (LTI, MPHASIS and PNBHOUSING from 2019).

Idempotent: full rebuild each run.

Run:
    python -m fno_history.code.build_history --csv-out fno_history/data/fno_membership_history.csv
"""
from __future__ import annotations
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PARSED_DIR = ROOT / "data" / "parsed"

sys.path.insert(0, str(ROOT.parent))
from fno_history.code.parse_circulars import IMAGE, INDEX, UNREAD  # noqa: E402

CIRCULAR_LIST = ROOT / "data" / "circular_list.csv"     # written by fetch_circulars
NOT_READ = (UNREAD, IMAGE)
FLOOR = date(2000, 1, 1)     # "in F&O since before our circulars start"
MANUAL_EVENTS = ROOT / "data" / "manual_events.json"

# Symbol renames that happened WHILE in F&O: an exclusion published under the new name must
# close the interval opened under the old one (PVR's 2017 interval stayed open after PVRINOX
# was excluded in 2025; RDEL->RNAVAL excluded 2018; SKSMICRO->BHARATFIN excluded 2019).
# Intervals keep the symbol as printed in their circular; matching uses the final name.
RENAMES: dict[str, str] = {
    "PVR": "PVRINOX", "RDEL": "RNAVAL", "SKSMICRO": "BHARATFIN", "KPIT": "BSOFT",
    "LTI": "LTIM", "LTIM": "LTM",
    "CADILAHC": "ZYDUSLIFE", "IDFCBANK": "IDFCFIRSTB", "L&TFH": "LTF",
    "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON", "NIITTECH": "COFORGE",
    "INFRATEL": "INDUSTOWER", "ZOMATO": "ETERNAL", "AMARAJABAT": "ARE&M",
    "IBULHSGFIN": "SAMMAANCAP", "EQUITAS": "EQUITASBNK", "ICICIPRULI": "ICICILIFE",
    "GMRINFRA": "GMRAIRPORT", "SRTRANSFIN": "SHRIRAMFIN", "TATAGLOBAL": "TATACONSUM",
    "TATAMOTORS": "TMPV", "CROMPGREAV": "CGPOWER", "SSLT": "VEDL",
}


def canon(sym: str) -> str:
    seen = set()
    while sym in RENAMES and sym not in seen:
        seen.add(sym)
        sym = RENAMES[sym]
    return sym


def _no(ref: str | None) -> int:
    """NSE's running number, from "NSE/FAOP/76865" or "FAOP76865.pdf". It grows with time."""
    m = re.search(r"(\d+)(?:\.pdf)?$", ref or "")
    return int(m.group(1)) if m else 0


def _event_no(d: dict) -> int:
    return _no(d.get("circular_no")) or _no(d.get("source_pdf"))


KINDS = ("introduction", "exclusion", "withdrawal", "cancels_circular", None)
MANUAL_FIELDS = {"kind", "symbols", "effective_date", "circular_no", "circular_date", "cancels",
                 "source_url", "read_by", "notes", "no_circular"}


class NeedsAPerson(ValueError):
    """The build cannot go on. The last line is short and names every circular, because
    whoever runs this in a job often sees only the end of the error."""

    def __init__(self, problems: list[tuple[str, str]]):
        names = list(dict.fromkeys(n.replace("NSE/", "") for n, _ in problems))
        more = f" and {len(names) - 25} more" if len(names) > 25 else ""
        super().__init__("\n  ".join(["The F&O log was not built.", *(f"{n}: {why}" for n, why in problems)])
                         + "\nRead these, then enter each in fno_history/data/manual_events.json (fno_history/README.md, "
                           f"\"When the build stops\"): {', '.join(names[:25])}{more}")


def check_manual(manual: list[dict], listed: dict[str, str]) -> list[tuple[str, str]]:
    """What is wrong with the entries a person typed. A typo here removes an exit silently."""
    out, seen = [], set()
    for i, d in enumerate(manual, 1):
        no = d.get("circular_no")
        name = no or f"manual_events.json entry {i}"
        if unknown := set(d) - MANUAL_FIELDS:
            out.append((name, f"unknown fields {sorted(unknown)} in manual_events.json"))
        if "kind" not in d or d["kind"] not in KINDS:
            out.append((name, f"unknown kind {d.get('kind')!r} in manual_events.json"))
        if no and d.get("no_circular") or not no and d.get("no_circular") is not True:
            out.append((name, 'needs a circular_no, or "no_circular": true when NSE has none; not both'))
        if no and not re.fullmatch(r"NSE/FAOP/\d+", no) or no and f"FAOP{_no(no)}" not in listed:
            out.append((name, f"{no} is not in {CIRCULAR_LIST.name}"))
        if no and (no, d.get("kind")) in seen:
            out.append((name, "is in manual_events.json twice"))
        seen.add((no, d.get("kind")))
        if d.get("kind") in ("introduction", "exclusion", "withdrawal") and not d.get("symbols"):
            out.append((name, "has no symbols in manual_events.json"))
        if d.get("kind") == "cancels_circular" and not d.get("cancels"):
            out.append((name, 'has no "cancels" in manual_events.json'))
        if not d.get("notes") or not d.get("source_url"):
            out.append((name, "needs notes and a source_url in manual_events.json"))
        for f in ("circular_date", "effective_date"):
            try:
                d.get(f) is None or date.fromisoformat(d[f])
            except (TypeError, ValueError):
                out.append((name, f"{f} {d[f]!r} is not a date"))
    return out


def load_events() -> list[dict]:
    """The events of all circulars, with NSE's own withdrawals applied.

    Raises NeedsAPerson, naming every circular, when one of them does."""
    parsed = [json.loads(f.read_text()) for f in sorted(PARSED_DIR.glob("*.json"))]
    manual = json.loads(MANUAL_EVENTS.read_text()) if MANUAL_EVENTS.exists() else []
    with CIRCULAR_LIST.open(newline="") as f:
        listed = {r["circular"]: r["title"] for r in csv.DictReader(f)}
    have = {f.stem for f in PARSED_DIR.glob("*.json")}
    problems = check_manual(manual, listed)
    problems += [(c, f"listed but not in {PARSED_DIR.name}/ ({t})") for c, t in listed.items() if c not in have]
    if problems:
        raise NeedsAPerson(problems)

    # A person's reading of a circular replaces the parser's.
    by_hand = {_no(d["circular_no"]) for d in manual if d.get("circular_no")}
    faop = [d for d in parsed if not (d.get("source_pdf") or "").upper().startswith(("CMPT", "SURV"))]
    raw = [d for d in faop if _event_no(d) not in by_hand] + manual

    named = defaultdict(set)      # what all circulars together say happens on a date
    stocks_of = defaultdict(set)  # circular number -> the stocks it lets in or out
    for d in raw:
        syms = {s.upper() for s in d.get("symbols") or []}
        named[d.get("kind"), d.get("effective_date")] |= syms
        if d.get("kind") in ("introduction", "exclusion"):
            stocks_of[_event_no(d)] |= syms
    events = {_event_no(d): d for d in raw if d.get("kind") in ("introduction", "exclusion")}
    for d in raw:
        name, kind = d.get("circular_no") or d.get("source_pdf") or "manual event", d.get("kind")
        about = [_no(r) for r in d.get("refers") or [] if _no(r) in events]
        bad = lambda why: problems.append((name, why))
        if kind not in KINDS:
            bad(f"unknown kind {kind!r}")
        elif d.get("problem"):
            bad(d["problem"])
        elif kind is None and d.get("notes") in NOT_READ:
            bad(d["notes"])
        elif d.get("notes") == INDEX:
            if about:
                bad(f"its title is about an index, but it names circular {about} on stocks")
            elif d.get("withdraws") and not all(f"FAOP{r}" in listed for r in d.get("refers") or ["none"]):
                bad("its title is about an index, and it withdraws something we do not know")
        elif kind in ("introduction", "exclusion", "withdrawal"):
            # NSE announces an entry twice (the names, then the lot sizes), so a table we
            # cannot read in one is fine when the two together give the number in the title.
            short = d.get("stated") and len(named[kind, d.get("effective_date")]) < d["stated"]
            if not d.get("effective_date") or short or not (d.get("symbols") or d.get("stated")):
                bad(f"{kind} with date {d.get('effective_date')}, symbols {d.get('symbols')}, "
                    f"title says {d.get('stated') or 'no number'}")
            elif not d.get("circular_date"):
                bad("no circular date")
            elif d.get("revises") and (old := events.get(_no(d["revises"]))) and old["effective_date"] == d["effective_date"]:
                bad(f"revises {d['revises']} but gives the same date")
            elif kind == "exclusion" and not d.get("revises") and any(
                    stocks_of[r] & {s.upper() for s in d["symbols"]} for r in about):
                bad(f"an exit notice about circular {about} on the same stock; what does it change?")

    # A later notice about an entry that has not started must list every stock of the first.
    # NSE would otherwise have dropped one without saying so.
    gone = defaultdict(set)       # effective date -> stocks whose entry was withdrawn
    for d in raw:
        if d.get("kind") == "withdrawal":
            gone[d.get("effective_date")] |= {s.upper() for s in d.get("symbols") or []}
    for d in raw:
        no, told, eff = _event_no(d), d.get("circular_date"), d.get("effective_date")
        if d.get("kind") != "introduction" or not told or not eff:
            continue
        here, refers = {s.upper() for s in d.get("symbols") or []}, {_no(r) for r in d.get("refers") or []}
        first: set[str] = set()
        for n, e in events.items():
            if (e["kind"] == "introduction" and n < no and (e.get("effective_date") or "") > told
                    and (n in refers or stocks_of[n] & here or refers and e["effective_date"] == eff)):
                first |= stocks_of[n] - gone[e["effective_date"]]
        # When a row could not be read, all we have is the number in the title.
        read_in_full = len(here) >= d.get("stated", 1)
        if (lost := sorted(first - here)) and (read_in_full or d.get("stated", 0) < len(first)):
            problems.append((d.get("circular_no") or d["source_pdf"],
                             f"a later notice of an entry leaves out {lost}, and nothing withdraws it"))

    # Withdrawn circulars.
    cancelled = set()
    for w in (d for d in raw if d.get("kind") == "cancels_circular"):
        name, no = w.get("circular_no") or w.get("source_pdf"), _no(w["cancels"])
        old = [d for d in raw if _event_no(d) == no]
        if not old:
            problems.append((name, f"withdraws {w['cancels']}, which is not in {PARSED_DIR.name}/"))
        elif len(stocks_of[no]) > 1 and _event_no(w) not in by_hand:
            # It may be for one of them, and say so in words we do not know.
            problems.append((name, f"withdraws {w['cancels']} on {sorted(stocks_of[no])}; on all of them?"))
        elif any(d.get("effective_date") and d["effective_date"] <= (w.get("circular_date") or "") for d in old):
            problems.append((name, f"withdraws {w['cancels']} after it took effect"))
        else:
            cancelled.add(no)
    if problems:
        raise NeedsAPerson(problems)

    out, seen = [], set()
    for d in raw:
        if _event_no(d) in cancelled or d.get("kind") not in ("introduction", "exclusion", "withdrawal"):
            continue
        if not d.get("symbols"):     # its twin has them (checked above)
            continue
        key = (d["kind"], d["effective_date"], tuple(sorted(s.upper() for s in d["symbols"])))
        if key in seen:          # same notice issued twice (.pdf + .zip bundle)
            continue
        seen.add(key)
        out.append(d)
    return out


def build_intervals(events: list[dict]):
    """Turn announcements into intervals, in the order NSE made them.

    A later notice about a date that has not come yet replaces the earlier one, whichever way
    the date moves. A notice that does not fit what we know (an entry of a stock that is
    already trading, an exit of one that has left) means a circular is missing or misread:
    NeedsAPerson, naming it."""
    order = {"introduction": 0, "withdrawal": 1, "exclusion": 2}
    events = sorted(events, key=lambda e: (e["circular_date"], _event_no(e), order[e["kind"]]))
    stocks: dict[str, list[dict]] = {}      # canonical symbol -> its intervals, oldest first
    problems: list[tuple[str, str]] = []

    for ev in events:
        eff, told = date.fromisoformat(ev["effective_date"]), date.fromisoformat(ev["circular_date"])
        name = ev.get("circular_no") or ev.get("source_pdf")
        for raw in ev["symbols"]:
            sym = raw.upper().strip()       # as printed in the circular (kept in the output)
            ivs = stocks.setdefault(canon(sym), [])      # matching key across renames
            last = ivs[-1] if ivs else None
            still_in = last and (last["valid_to"] is None or last["valid_to"] > told)
            pending = last and last["valid_from"] > told
            bad = lambda why: problems.append((name or "manual event", f"{ev['kind']} of {sym} on {eff}, but {why}"))

            if ev["kind"] == "withdrawal":          # of an announced entry
                if not pending:
                    bad("no entry is waiting to start")
                else:
                    ivs.pop()
            elif ev["kind"] == "introduction":
                if last and last["valid_from"] == eff:
                    continue                        # the same entry again, now with lot sizes
                if pending:
                    if last["valid_to"]:
                        bad("its entry already has an exit")
                        continue
                    last["notes"] = f"entry moved from {last['valid_from']} by {name}"
                    last["valid_from"] = eff
                elif last and (last["valid_to"] is None or last["valid_to"] > eff):
                    bad("it is already in F&O")
                else:
                    ivs.append({"symbol": sym, "valid_from": eff, "valid_to": None,
                                "source_url": ev.get("source_url", ""),
                                "circular_no": ev.get("circular_no"), "notes": None})
            elif last is None:
                # Excluded without a recorded introduction: it joined before coverage starts.
                ivs.append({"symbol": sym, "valid_from": FLOOR, "valid_to": eff,
                            "source_url": ev.get("source_url", ""), "circular_no": ev.get("circular_no"),
                            "notes": "exclusion without prior introduction in coverage"})
            elif last["valid_to"] == eff:
                continue                            # the same exit again
            elif not still_in:
                bad(f"it left on {last['valid_to']}")
            elif eff <= last["valid_from"]:
                bad(f"it only enters on {last['valid_from']}")
            else:
                moved = " (revised)" if last["valid_to"] else ""
                last["valid_to"] = eff
                last["notes"] = f"closed by {name}{moved}"
    if problems:
        raise NeedsAPerson(problems)
    return [r for ivs in stocks.values() for r in ivs]


CSV_COLS = ["symbol", "valid_from", "valid_to", "source", "source_url", "circular_no", "notes"]


def write_csv(records: list[dict], path: Path):
    rows = sorted(records, key=lambda r: (r["symbol"], r["valid_from"]))
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({"symbol": r["symbol"], "valid_from": r["valid_from"],
                        "valid_to": r["valid_to"] or "", "source": "circular",
                        "source_url": r.get("source_url") or "", "circular_no": r.get("circular_no") or "",
                        "notes": r.get("notes") or ""})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv-out", type=str, required=True, help="write the intervals to this CSV path")
    args = ap.parse_args()
    try:
        events = load_events()
        intervals = build_intervals(events)
    except NeedsAPerson as e:
        sys.exit(str(e))
    print(f"Events: {len(events)} ({sum(1 for e in events if e['kind']=='introduction')} intro / "
          f"{sum(1 for e in events if e['kind']=='exclusion')} excl)")
    print(f"Intervals: {len(intervals)}")
    open_now = sum(1 for r in intervals if r["valid_to"] is None)
    print(f"Open intervals (currently F&O member): {open_now}")
    write_csv(intervals, Path(args.csv_out))
    print(f"Wrote {args.csv_out}")


if __name__ == "__main__":
    main()
