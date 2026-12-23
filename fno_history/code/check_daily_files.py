"""Check the F&O log against NSE's own daily F&O files (the "bhavcopy").

The circulars say what NSE announced. The daily file says which stocks really had futures that
day. They come from different NSE systems, so a missed or misread circular shows up here.

data/nse_daily_files.csv (committed) holds the stocks with futures on each checked day, as the
changes since the checked day before: date, stocks (how many), added, removed. The checked days
are the 15th of every month since 2014 (or the next trading day), the last trading day before
and the first on or after every entry and exit in the log, and the newest file at the last run.

Renames: both sides are compared under a stock's newest ticker (build_history.RENAMES).
A stock with futures but no row at all is accepted only if it is in every checked file: it
joined before 2014 and never left, so no circular names it.

Run:
    python -m fno_history.code.check_daily_files            # compare; exit 1 on any difference
    python -m fno_history.code.check_daily_files --fetch    # first download the days we need
"""
from __future__ import annotations
import argparse
import csv
import io
import sys
import time
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent))
from fno_history.code.build_history import canon  # noqa: E402

LOG = ROOT / "data" / "fno_membership_history.csv"
DAILY = ROOT / "data" / "nse_daily_files.csv"
START = date(2014, 1, 1)
NEAR = timedelta(days=7)        # no NSE holiday run is longer
OLD_URL = "https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{d.year}/{m}/fo{d:%d}{m}{d.year}bhav.csv.zip"
NEW_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
NEW_FROM = date(2024, 7, 6)     # NSE changed the file's name and columns


def read_log(path: Path = LOG) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_daily(path: Path = DAILY) -> dict[date, set[str]]:
    out, now = {}, set()
    if path.exists():
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                now = (now | set(r["added"].split())) - set(r["removed"].split())
                if len(now) != int(r["stocks"]):
                    raise ValueError(f"{path.name}: {r['date']} says {r['stocks']} stocks, its changes give {len(now)}")
                out[date.fromisoformat(r["date"])] = now
    return out


def write_daily(files: dict[date, set[str]], path: Path = DAILY) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date", "stocks", "added", "removed"])
        before: set[str] = set()
        for d in sorted(files):
            w.writerow([d, len(files[d]), " ".join(sorted(files[d] - before)), " ".join(sorted(before - files[d]))])
            before = files[d]


def edges(log: list[dict], last: date) -> list[date]:
    days = {date.fromisoformat(r[c]) for r in log for c in ("valid_from", "valid_to") if r[c]}
    return sorted(d for d in days if START < d <= last)


def compare(log: list[dict], files: dict[date, set[str]]) -> list[str]:
    """Every difference between the log and the daily files, one line per stock."""
    traded = {d: {canon(s) for s in f} for d, f in files.items()}
    always = set.intersection(*traded.values()) - {canon(r["symbol"]) for r in log}
    wrong = defaultdict(list)
    for d, t in traded.items():
        day = d.isoformat()
        members = {canon(r["symbol"]) for r in log
                   if r["valid_from"] <= day and (not r["valid_to"] or r["valid_to"] > day)}
        for s in members - t:
            wrong[s, "in the log, no futures at NSE"].append(d)
        for s in t - members - always:
            wrong[s, "futures at NSE, not in the log"].append(d)
    out = [f"{s}: {why} on {len(ds)} checked days, {min(ds)} to {max(ds)}" for (s, why), ds in sorted(wrong.items())]
    for e in edges(log, max(files)):
        if not any(e - NEAR <= d < e for d in files) or not any(e <= d <= e + NEAR for d in files):
            out.append(f"{e}: an entry or exit with no daily file on both sides; run with --fetch")
    return out


def download(session, d: date) -> set[str] | None:
    """Stocks with futures on `d`; None if NSE has no file (a holiday). Raises if it cannot tell."""
    import requests
    url = (OLD_URL if d < NEW_FROM else NEW_URL).format(d=d, m=f"{d:%b}".upper())
    why = ""
    for attempt in range(4):
        try:
            r = session.get(url, timeout=60)
            if r.status_code == 404:
                return None
            if r.content[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                rows = csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0])))
                return {(q.get("SYMBOL") or q.get("TckrSymb")).strip() for q in rows
                        if (q.get("INSTRUMENT") or q.get("FinInstrmTp")).strip() in ("FUTSTK", "STF")}
            why = f"http {r.status_code}"
        except requests.RequestException as e:
            why = type(e).__name__
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"no daily file for {d}: {why}")


def fetch(log: list[dict], files: dict[date, set[str]], today: date) -> None:
    """Add the days we need to `files`. Asks NSE only for days not there yet."""
    from fno_history.code.fetch_circulars import make_session
    session, holidays = make_session(), set()

    def walk(d: date, step: int) -> None:
        for _ in range(NEAR.days):
            if not START <= d <= today or d in files:
                return
            if d.weekday() < 5 and d not in holidays:
                time.sleep(0.4)
                got = download(session, d)
                if got:
                    files[d] = got
                    print(f"  {d}: {len(got)} stocks")
                    return
                holidays.add(d)
            d += timedelta(days=step)

    walk(today, -1)
    last = max(files)
    for e in edges(log, last):
        walk(e, 1)
        walk(e - timedelta(days=1), -1)
    for y in range(START.year, last.year + 1):
        for m in range(1, 13):
            if (d := date(y, m, 15)) <= last and not any(d <= x <= d + NEAR for x in files):
                walk(d, 1)


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare the F&O log with NSE's daily F&O files.")
    ap.add_argument("--fetch", action="store_true", help="download the days we need first")
    args = ap.parse_args()
    log, files = read_log(), read_daily()
    if args.fetch:
        try:
            fetch(log, files, date.today())
        finally:
            write_daily(files)
    wrong = compare(log, files)
    print(f"{len(files)} days, {min(files)} to {max(files)}: {len(wrong)} differences")
    for line in wrong:
        print(f"  {line}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
