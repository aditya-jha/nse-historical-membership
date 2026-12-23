"""Build index_membership_history from the current snapshot + parsed releases.

For each index and symbol, the announcements that touch it are laid on one
timeline and read as in / out:

  1. Announcements NSE later revoked or replaced are dropped
     (manual_overrides/release_supersessions.json), and of two announcements of
     the same move the later-published one is kept (_reannounced).
  2. A first announcement of "excluded" means the symbol was a member at the
     coverage floor; a first "included" means it was not. A symbol no
     announcement mentions is a member throughout if NSE lists it today.
  3. Each "included" opens a half-open interval [valid_from, valid_to), each
     "excluded" closes it.
  4. Where the timeline contradicts itself or NSE's list of today, a release is
     missing. The interval is kept with a guessed date and an `inferred-` note.
     Guessed dates are written down in manual_overrides/inferred_dates.json so a
     later rebuild cannot move them; validate.py fails on one that is not there.

  5. A change NSE has announced for after the snapshot is applied on top: the
     timeline is settled against NSE's list first, then the change closes or opens
     an interval on its future date. If it excludes a non-member or includes a
     member, a release is missing and the build stops.

The snapshot's `fetched_on` date (current_snapshot/_manifest.csv) is "today":
the build never reads the clock, so the same inputs give the same file.

Run: python -m index_history.code.build_history --csv-out index_history/data/index_membership_history.csv [--floor YYYY-MM-DD]
"""
from __future__ import annotations
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
PARSED_DIR = ROOT / "data" / "parsed"
OVERRIDES_DIR = ROOT / "data" / "manual_overrides"

sys.path.insert(0, str(ROOT.parent))

from index_history.code import registry as _reg

TARGET_INDEX_IDS: tuple[int, ...] = _reg.target_index_ids()
DEFAULT_FLOOR = date(2014, 1, 1)

# Per-index inception dates from the registry. Walking back past launch is
# meaningless — the index didn't exist yet — so we clamp the floor.
INDEX_LAUNCH: dict[int, date] = _reg.index_launch()


@dataclass(frozen=True)
class Event:
    effective_date: date
    publication_date: Optional[date]
    index_id: int
    excluded: tuple[str, ...]
    included: tuple[str, ...]
    source_url: str
    source_pdf: str
    source: str = "press_release"  # or "merger" for manual overrides


def _date(text: Optional[str]) -> Optional[date]:
    return datetime.fromisoformat(text).date() if text else None


def _published(release: str) -> Optional[date]:
    """Publication date from the file name: ind_prsDDMMYYYY[_n].pdf."""
    m = re.match(r"ind_prs(\d{2})(\d{2})(\d{4})", release)
    return date(int(m[3]), int(m[2]), int(m[1])) if m else None


def _load_parsed_events(parsed_dir: Optional[Path] = None) -> list[Event]:
    """Every parsed announcement for a tracked index. A release that takes effect on
    more than one date (hand-corrected parses only) carries the date on the event."""
    events: list[Event] = []
    for path in sorted((parsed_dir or PARSED_DIR).glob("*.json")):
        d = json.loads(path.read_text())
        if not d.get("is_index_maintenance"):
            continue
        source_pdf = d.get("source_pdf", path.stem + ".pdf")
        for ev in d.get("events", []):
            eff = _date(ev.get("effective_date") or d.get("effective_date"))
            if ev["index_id"] not in TARGET_INDEX_IDS or eff is None:
                continue
            events.append(Event(
                effective_date=eff,
                publication_date=_date(d.get("publication_date")) or _published(source_pdf),
                index_id=ev["index_id"],
                excluded=_canon_list(ev["excluded"]),
                included=_canon_list(ev["included"]),
                source_url=d.get("source_url", ""),
                source_pdf=source_pdf,
            ))
    return events


def _load_supersessions() -> list[dict]:
    path = OVERRIDES_DIR / "release_supersessions.json"
    return json.loads(path.read_text())["supersessions"] if path.exists() else []


def apply_supersessions(events: list[Event], entries: list[dict]) -> list[Event]:
    """Drop what a later release revoked or replaced. `index_ids` limits an entry to
    those indices; `excluded` / `included` limit it to those symbols, else the whole
    list goes. An entry that finds nothing to drop is an error: it is stale or wrong."""
    out = list(events)
    for entry in entries:
        ids = entry.get("index_ids")
        by_symbol = "excluded" in entry or "included" in entry
        drop_exc = set(_canon_list(entry.get("excluded", [])))
        drop_inc = set(_canon_list(entry.get("included", [])))
        found_ids: set[int] = set()
        found: set[tuple[str, str]] = set()
        kept: list[Event] = []
        for ev in out:
            if ev.source_pdf != entry["supersedes"] or (ids and ev.index_id not in ids):
                kept.append(ev)
                continue
            found_ids.add(ev.index_id)
            if by_symbol:
                found |= {("excluded", s) for s in ev.excluded if s in drop_exc}
                found |= {("included", s) for s in ev.included if s in drop_inc}
                kept.append(replace(
                    ev,
                    excluded=tuple(s for s in ev.excluded if s not in drop_exc),
                    included=tuple(s for s in ev.included if s not in drop_inc),
                ))
        wanted = {("excluded", s) for s in drop_exc} | {("included", s) for s in drop_inc}
        if not found_ids or set(ids or ()) - found_ids or wanted - found:
            raise ValueError(
                f"supersession of {entry['supersedes']} by {entry['release']} matches nothing "
                f"for indices {sorted(set(ids or ()) - found_ids)} symbols {sorted(wanted - found)}"
            )
        out = kept
    return out


def _load_inferred_dates() -> dict[tuple[int, str, str], date]:
    """{(index_id, symbol, "exclude" | "include"): date} from inferred_dates.json."""
    path = OVERRIDES_DIR / "inferred_dates.json"
    if not path.exists():
        return {}
    return {
        (r["index_id"], _canon(r["symbol"]), r["kind"]): date.fromisoformat(r["date"])
        for r in json.loads(path.read_text())["rows"]
    }


def _load_overrides() -> list[Event]:
    """Manual overrides for events that PR PDFs miss (mergers, name changes,
    early-termination cases, etc). Each override JSON has the same schema as
    a parsed PR but with `source: 'merger' | 'manual'`.

    Files with a top-level `_schema` (renames, supersessions, inferred dates) are
    not events; each has its own loader.
    """
    out: list[Event] = []
    if not OVERRIDES_DIR.exists():
        return out
    for path in sorted(OVERRIDES_DIR.glob("*.json")):
        d = json.loads(path.read_text())
        if "_schema" in d:
            continue
        if "effective_date" not in d or "events" not in d:
            continue  # not an event file; skip silently
        eff = datetime.fromisoformat(d["effective_date"]).date()
        for ev in d["events"]:
            if ev["index_id"] not in TARGET_INDEX_IDS:
                continue
            out.append(Event(
                effective_date=eff,
                publication_date=eff,
                index_id=ev["index_id"],
                excluded=_canon_list(ev.get("excluded", [])),
                included=_canon_list(ev.get("included", [])),
                source_url=d.get("source_url", ""),
                source_pdf=d.get("source_pdf", path.name),
                source=d.get("source", "manual"),
            ))
    return out


def _load_renames() -> dict[str, str]:
    """Load symbol_renames.json and resolve transitive chains.

    Returns dict {historical_symbol → terminal_canonical_symbol}. Multi-step
    chains (e.g., LTI → LTIM → LTM) collapse to the terminal.
    """
    path = OVERRIDES_DIR / "symbol_renames.json"
    if not path.exists():
        return {}
    d = json.loads(path.read_text())
    direct = {}  # one-step
    for r in d.get("renames", []):
        old = (r.get("old") or "").upper().strip()
        new = (r.get("new") or "").upper().strip()
        if not old or not new or old == new:
            continue
        direct[old] = new

    # Resolve transitive
    resolved: dict[str, str] = {}
    for old in direct:
        seen = {old}
        cur = direct[old]
        while cur in direct and cur not in seen:
            seen.add(cur)
            cur = direct[cur]
        resolved[old] = cur
    return resolved


RENAMES: dict[str, str] = {}  # populated in main()


def _canon(sym: str) -> str:
    s = sym.upper().strip()
    out = RENAMES.get(s, s)
    return "" if out == "_DUMMY_DROP" else out


def _canon_list(syms) -> tuple[str, ...]:
    return tuple(c for c in (_canon(s) for s in syms) if c)


SNAPSHOT_DIR = ROOT / "data" / "current_snapshot"

# Snapshot filenames come from the registry (slug + .csv).
_SNAPSHOT_FILES: dict[int, str] = {
    s.id: f"{s.snapshot_slug}.csv" for s in _reg.load()
}


def _load_current_snapshot() -> dict[int, list[tuple[str, Optional[float]]]]:
    """Seed the walk-back from NSE Indices' authoritative published CSVs in
    data/current_snapshot/. These are produced by fetch_nse_snapshot.py.

    The prior seed (an older, separately kept constituent list) carried 5-7 stale Next 50
    entries that NSE's published list did not (ABBOTINDIA, ALKEM, IDBI, MRF,
    PETRONET, UBL, MCDOWELL-N). The walk-back propagated them backward,
    producing systematic +5/+17/+19 over-counts on every historical date.
    NSE's published CSV is the source of truth.
    """
    out: dict[int, list[tuple[str, Optional[float]]]] = {}
    if not SNAPSHOT_DIR.exists():
        raise RuntimeError(
            f"Current-snapshot directory not found: {SNAPSHOT_DIR}\n"
            f"Run: python -m index_history.code.fetch_nse_snapshot"
        )
    missing = []
    for idx, fname in _SNAPSHOT_FILES.items():
        path = SNAPSHOT_DIR / fname
        if not path.exists():
            missing.append(fname)
            continue
        with path.open() as f:
            rows = list(csv.DictReader(f))
        out[idx] = [
            (r["symbol"].upper().strip(), None)
            for r in rows
            if r.get("symbol")
            and not r["symbol"].upper().startswith("DUMMY")
            and not r["symbol"].upper().startswith("TEMP")
        ]
    if missing:
        print(
            f"  WARN: {len(missing)} snapshot CSVs missing — these indices "
            f"will be skipped. Run fetch_nse_snapshot to populate. Examples: "
            f"{missing[:3]}"
        )
    return out


def _cancel_same_day_reversals(evs: list[Event]) -> list[Event]:
    """Net out each index's events per effective date, so no event erases membership:
    - excluded and included on the same day is NSE reversing an earlier announcement
      (ind_prs12032020 re-includes SHILPAMED that ind_prs18022020 excluded for
      2020-03-27): drop it from both sides;
    - the same exclusion or inclusion in two PRs for one day (a replacement PR, e.g.
      FCONSUMER in ind_prs23082021 and ind_prs15092021) is kept once, else the second
      copy of an exclusion became an "orphan" stub and both copies were skipped."""
    by_day: dict[date, tuple[set, set]] = defaultdict(lambda: (set(), set()))
    for ev in evs:
        by_day[ev.effective_date][0].update(ev.excluded)
        by_day[ev.effective_date][1].update(ev.included)
    out, seen = [], set()
    for ev in evs:
        d = ev.effective_date
        both = by_day[d][0] & by_day[d][1]

        def keep(syms, side):
            kept = []
            for x in syms:
                if x not in both and (d, side, x) not in seen:
                    seen.add((d, side, x))
                    kept.append(x)
            return tuple(kept)

        out.append(replace(ev, excluded=keep(ev.excluded, "exc"), included=keep(ev.included, "inc")))
    return out


def _reannounced(timeline: list[tuple[date, str, Event]]) -> list[tuple[date, str, Event]]:
    """Keep one of two announcements of the same move. NSE often moves a change it has
    already announced: later (the March-2020 review) or earlier (a merger that completes
    sooner). When the second release came out before the first took effect it is the
    same move, and the later-published date stands."""
    out: list[tuple[date, str, Event]] = []
    for item in timeline:
        if out and out[-1][1] == item[1]:
            first, second = out[-1], item
            pubs = (first[2].publication_date, second[2].publication_date)
            if None in pubs or pubs[1] >= pubs[0]:
                if None in pubs or pubs[1] <= first[0]:
                    out[-1] = second
                    continue
            else:  # the earlier date was published later: brought forward
                continue
        out.append(item)
    return out


def _review_after(d: date) -> date:
    """The next end-March or end-September review after d."""
    return next(c for y in (d.year, d.year + 1) for c in (date(y, 3, 31), date(y, 9, 30)) if c > d)


def _review_before(d: date) -> date:
    """The last end-March or end-September review before d."""
    return next(c for y in (d.year, d.year - 1) for c in (date(y, 9, 30), date(y, 3, 31)) if c < d)


def build_intervals(
    current: dict[int, list[tuple[str, Optional[float]]]],
    events: list[Event],
    floor: date,
    as_of: Optional[date] = None,
    inferred: Optional[dict[tuple[int, str, str], date]] = None,
):
    """Yield (index_id, symbol, valid_from, valid_to, weightage, source, source_url, notes).

    `as_of` is the date of the snapshot (default: the last event). `inferred` holds the
    pinned guessed dates."""
    inferred = inferred or {}
    as_of = as_of or max((e.effective_date for e in events), default=floor)
    events_by_index: dict[int, list[Event]] = defaultdict(list)
    for ev in events:
        events_by_index[ev.index_id].append(ev)

    for index_id, snapshot in current.items():
        weights = {_canon(s): w for s, w in snapshot if _canon(s)}
        # Never emit an interval from before the index was launched.
        idx_floor = max(floor, INDEX_LAUNCH.get(index_id, floor))
        timelines: dict[str, list[tuple[date, str, Event]]] = {s: [] for s in weights}
        for ev in _cancel_same_day_reversals(events_by_index[index_id]):
            if ev.effective_date <= idx_floor:
                continue
            for kind, syms in (("exc", ev.excluded), ("inc", ev.included)):
                for s in syms:
                    timelines.setdefault(s, []).append((ev.effective_date, kind, ev))

        for sym in sorted(timelines):
            line = _reannounced(sorted(timelines[sym], key=lambda t: t[0]))
            for row in _symbol_intervals(index_id, sym, line, sym in weights, idx_floor, as_of, inferred):
                start, end, source, url, note = row
                yield index_id, sym, start, end, weights.get(sym), source, url, note


def _symbol_intervals(index_id, sym, line, listed_now, idx_floor, as_of, inferred):
    """One symbol's intervals in one index, from its cleaned timeline."""
    line, announced = [t for t in line if t[0] <= as_of], [t for t in line if t[0] > as_of]
    member = line[0][1] == "exc" if line else listed_now
    opened = (idx_floor, "snapshot_floor", "") if member else None
    last_exit = idx_floor

    def guess_exit(start: date, before: date) -> Optional[tuple]:
        """Close an interval whose exclusion no release shows."""
        end = inferred.get((index_id, sym, "exclude")) or _review_after(start)
        if not start < end <= before:
            return None
        return (start, end, opened[1], opened[2],
                "inferred-exclude: left before NSE's next evidence, no release found "
                "(guessed date)")

    for when, kind, ev in line:
        if kind == "inc":
            if opened:  # included again while a member: an exclusion is missing
                row = guess_exit(opened[0], when)
                if row:
                    yield row
                elif opened[0] < when:
                    continue  # too close together to hold a review: one membership
            opened = (when, ev.source, ev.source_url)
        else:
            note = f"closed by {ev.source_pdf}"
            if not opened:  # excluded while not a member: an inclusion is missing
                start = inferred.get((index_id, sym, "include")) or _review_before(when)
                opened = (max(start, last_exit), "snapshot_floor", "")
                note = f"inferred-include: no release found (guessed start), {note}"
            if opened[0] < when:
                yield (opened[0], when, opened[1], opened[2], note)
            opened, last_exit = None, when

    # Settle against NSE's list of the snapshot date.
    note = None
    if listed_now and not opened:
        start = inferred.get((index_id, sym, "include")) or _review_before(as_of)
        opened = (max(start, last_exit), "snapshot", "")
        note = "inferred-include: in NSE current snapshot, no release found (guessed start)"
    elif opened and not listed_now:
        row = guess_exit(opened[0], as_of)
        if row:
            yield row
        opened = None

    # Then what NSE has announced for later.
    for when, kind, ev in announced:
        if (kind == "exc") != bool(opened):
            raise ValueError(f"{ev.source_pdf}: {sym} is {kind}luded in index {index_id} on {when} but is "
                             f"{'already' if opened else 'not'} a member: a release is missing")
        if kind == "inc":
            opened, note = (when, ev.source, ev.source_url), None
        else:
            closed = f"closed by {ev.source_pdf}"
            yield (opened[0], when, opened[1], opened[2], f"{note}, {closed}" if note else closed)
            opened = None
    if opened:
        yield (opened[0], None, opened[1], opened[2], note)


def _snapshot_date() -> date:
    with (SNAPSHOT_DIR / "_manifest.csv").open() as f:
        return max(date.fromisoformat(r["fetched_on"]) for r in csv.DictReader(f))


def _moves(events: list[Event]) -> int:
    return sum(len(e.excluded) + len(e.included) for e in events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--floor", type=str, default="2014-01-01",
                    help="Coverage floor date (YYYY-MM-DD). Default 2014-01-01.")
    ap.add_argument("--csv-out", type=str, required=True,
                    help="Write the intervals to this CSV path.")
    args = ap.parse_args()
    floor = datetime.fromisoformat(args.floor).date()

    global RENAMES
    RENAMES = _load_renames()
    print(f"Renames loaded: {len(RENAMES)}")
    for old, new in sorted(RENAMES.items()):
        print(f"  {old:14s} → {new}")
    print()

    parsed = _load_parsed_events()
    events = apply_supersessions(parsed, _load_supersessions()) + _load_overrides()
    current = _load_current_snapshot()
    as_of = _snapshot_date()

    print(f"Floor: {floor}   snapshot: {as_of}")
    print(f"Superseded announcements dropped: {_moves(parsed) - _moves(events)}")
    print(f"Events: {len(events)}")
    for idx in TARGET_INDEX_IDS:
        n = len([e for e in events if e.index_id == idx])
        print(f"  index_id={idx}: {n} events, current={len(current.get(idx, []))}")

    intervals = list(build_intervals(current, events, floor, as_of, _load_inferred_dates()))
    print(f"\nTotal intervals: {len(intervals)}")

    out = Path(args.csv_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Name lookup (canonical) for human-readable output.
    names = {s.id: s.canonical_name for s in _reg.load()}
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["index_id", "index_name", "symbol", "valid_from",
                    "valid_to", "weightage", "source", "source_url", "notes"])
        for row in intervals:
            idx, sym, vf, vt, weight, src, src_url, notes = row
            w.writerow([idx, names.get(idx, ""), sym, vf, vt or "",
                        weight or "", src or "", src_url or "", notes or ""])
    print(f"Wrote {len(intervals)} intervals to {out}")
    # Keep the generated coverage doc in sync with the headline CSV, but
    # only when we just rebuilt the canonical headline file (not an ad-hoc
    # --csv-out path). Never let this optional step fail the build.
    try:
        repo_root = Path(__file__).resolve().parents[2]
        canonical = repo_root / "index_history" / "data" / "index_membership_history.csv"
        if out.resolve() == canonical.resolve():
            import sys as _sys
            if str(repo_root) not in _sys.path:
                _sys.path.insert(0, str(repo_root))
            from scripts.build_coverage import main as _refresh_coverage
            _refresh_coverage()
    except Exception as e:  # noqa: BLE001
        print(f"  (coverage refresh skipped: {e})")


if __name__ == "__main__":
    main()
