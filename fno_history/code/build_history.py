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
from fno_history.code.parse_circulars import IMAGE, UNREAD  # noqa: E402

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


def load_events() -> list[dict]:
    """The events of all circulars, with NSE's own withdrawals applied.

    Raises ValueError, naming every circular, when one of them needs a person."""
    parsed = [json.loads(f.read_text()) for f in sorted(PARSED_DIR.glob("*.json"))]
    manual = json.loads(MANUAL_EVENTS.read_text()) if MANUAL_EVENTS.exists() else []
    problems: list[str] = []

    # A person's reading of a circular replaces the parser's.
    by_hand = {_no(d["circular_no"]) for d in manual if d.get("circular_no")}
    faop = [d for d in parsed if not (d.get("source_pdf") or "").upper().startswith(("CMPT", "SURV"))]
    raw = [d for d in faop if _event_no(d) not in by_hand] + manual

    if CIRCULAR_LIST.exists():
        with CIRCULAR_LIST.open(newline="") as f:
            listed = {r["circular"]: r["title"] for r in csv.DictReader(f)}
        have = {f.stem for f in PARSED_DIR.glob("*.json")}
        problems += [f"{c}: listed but not in {PARSED_DIR.name}/ ({t})" for c, t in listed.items() if c not in have]

    named = defaultdict(set)      # what all circulars together say happens on a date
    for d in raw:
        named[d.get("kind"), d.get("effective_date")] |= {s.upper() for s in d.get("symbols") or []}
    for d in raw:
        name, kind = d.get("circular_no") or d.get("source_pdf"), d.get("kind")
        if d.get("problem"):
            problems.append(f"{name}: {d['problem']}")
        elif kind is None and d.get("notes") in NOT_READ:
            problems.append(f"{name}: {d['notes']}")
        elif kind in ("introduction", "exclusion", "withdrawal"):
            # NSE announces an entry twice (the names, then the lot sizes), so a table we
            # cannot read in one is fine when the two together give the number in the title.
            short = d.get("stated") and len(named[kind, d.get("effective_date")]) < d["stated"]
            if not d.get("effective_date") or short or not (d.get("symbols") or d.get("stated")):
                problems.append(f"{name}: {kind} with date {d.get('effective_date')}, symbols {d.get('symbols')}, "
                                f"title says {d.get('stated') or 'no number'}")
            elif not d.get("circular_date"):
                problems.append(f"{name}: no circular date")

    # Withdrawn circulars. "says" is the text of the withdrawal.
    cancelled = set()
    for w in (d for d in raw if d.get("kind") == "cancels_circular"):
        name = w.get("circular_no") or w.get("source_pdf")
        old = [d for d in raw if _event_no(d) == _no(w["cancels"])]
        if not old:
            problems.append(f"{name}: withdraws {w['cancels']}, which is not in {PARSED_DIR.name}/")
            continue
        stocks = {s.upper() for d in old for s in d.get("symbols") or []}
        said = {s for s in stocks if re.search(rf"(?<![A-Z0-9]){re.escape(s)}(?![A-Z0-9])", w.get("says") or "")}
        if len(stocks) > 1 and said:
            problems.append(f"{name}: withdraws {w['cancels']} on {sorted(stocks)} but names {sorted(said)}; for which?")
        elif any(d.get("effective_date") and d["effective_date"] <= (w.get("circular_date") or "") for d in old):
            problems.append(f"{name}: withdraws {w['cancels']} after it took effect")
        else:
            cancelled.add(_no(w["cancels"]))
    if problems:
        raise ValueError("These circulars need a person. Read each, then enter it in manual_events.json "
                         "(see fno_history/README.md):\n  " + "\n  ".join(problems))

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
    ValueError, naming it."""
    order = {"introduction": 0, "withdrawal": 1, "exclusion": 2}
    events = sorted(events, key=lambda e: (e["circular_date"], _event_no(e), order[e["kind"]]))
    stocks: dict[str, list[dict]] = {}      # canonical symbol -> its intervals, oldest first
    problems: list[str] = []

    for ev in events:
        eff, told = date.fromisoformat(ev["effective_date"]), date.fromisoformat(ev["circular_date"])
        name = ev.get("circular_no") or ev.get("source_pdf")
        for raw in ev["symbols"]:
            sym = raw.upper().strip()       # as printed in the circular (kept in the output)
            ivs = stocks.setdefault(canon(sym), [])      # matching key across renames
            last = ivs[-1] if ivs else None
            still_in = last and (last["valid_to"] is None or last["valid_to"] > told)
            pending = last and last["valid_from"] > told
            bad = lambda why: problems.append(f"{name} ({told}): {ev['kind']} of {sym} on {eff}, but {why}")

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
        raise ValueError("These notices do not fit the ones before them; a circular is missing or misread:\n  "
                         + "\n  ".join(problems))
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
    events = load_events()
    print(f"Events: {len(events)} ({sum(1 for e in events if e['kind']=='introduction')} intro / "
          f"{sum(1 for e in events if e['kind']=='exclusion')} excl)")
    intervals = build_intervals(events)
    print(f"Intervals: {len(intervals)}")
    open_now = sum(1 for r in intervals if r["valid_to"] is None)
    print(f"Open intervals (currently F&O member): {open_now}")
    write_csv(intervals, Path(args.csv_out))
    print(f"Wrote {args.csv_out}")


if __name__ == "__main__":
    main()
