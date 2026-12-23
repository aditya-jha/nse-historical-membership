"""Was this string an NSE ticker at that time?

`data/known_symbols.csv` lists every symbol that traded in an equity series on NSE with the
first and last day we saw it, built from NSE's own bhavcopies (one a month for 2006-2019,
every session from 2020) and its symbol-change file. The parser and `validate` use it to
catch words that a table regex can take for a ticker ("NIFTY", "NSE", "IISL") and OCR
damage ("SHTV" for DISHTV).

Rebuild (needs nse_eod/data/bhavcopy and symbolchange.csv from `nse_eod.code.fetch_bhavcopy`, and a
directory of monthly cmDDMMMYYYYbhav.csv files for the years before 2020):
    python -m index_history.code.known_symbols --monthly-dir DIR
"""
from __future__ import annotations
import argparse
import csv
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "known_symbols.csv"
EOD_DIR = ROOT.parent / "nse_eod" / "data"

# Shares, SME shares, REITs and InvITs. Leaves out debt, funds and warrants.
EQUITY_SERIES = {"EQ", "BE", "BZ", "BT", "BL", "SM", "ST", "SZ", "RR", "IV", "IT", "D1"}
# A release can name a stock before it lists and long after it stops trading (suspension,
# a merger's swap), and the pre-2020 samples are a month apart.
BEFORE = timedelta(days=120)
AFTER = timedelta(days=500)


@lru_cache(maxsize=1)
def load() -> dict[str, tuple[date, date]]:
    with CSV_PATH.open() as f:
        return {r["symbol"]: (date.fromisoformat(r["first_seen"]), date.fromisoformat(r["last_seen"]))
                for r in csv.DictReader(f)}


def problem(symbol: str, on: Optional[str | date]) -> Optional[str]:
    """None if `symbol` was an NSE ticker around `on`, else the reason it was not.
    NSE's DUMMY* demerger placeholders are not tickers but are legitimate."""
    if symbol.startswith("DUMMY"):
        return None
    seen = load().get(symbol)
    if seen is None:
        return "never an NSE equity ticker"
    if on:
        d = date.fromisoformat(on) if isinstance(on, str) else on
        first, last = seen
        if d < first - BEFORE or d > last + AFTER:
            return f"an NSE ticker only {first} to {last}, not around {d}"
    return None


def _build(monthly_dir: Path) -> dict[str, list[date]]:
    import pandas as pd

    seen: dict[str, list[date]] = {}

    def add(sym: str, d: date) -> None:
        r = seen.setdefault(sym.strip().upper(), [d, d])
        r[0], r[1] = min(r[0], d), max(r[1], d)

    for path in sorted(monthly_dir.glob("*.csv")):
        df = pd.read_csv(path, skipinitialspace=True)
        df.columns = df.columns.str.strip()
        day = pd.to_datetime(df["TIMESTAMP"].iloc[0], format="mixed").date()
        for s in df[df.SERIES.str.strip().isin(EQUITY_SERIES)].SYMBOL:
            add(str(s), day)
    for path in sorted((EOD_DIR / "bhavcopy").glob("sec_bhavdata_full_*.csv")):
        if path.stat().st_size == 0:  # a holiday
            continue
        df = pd.read_csv(path, skipinitialspace=True, usecols=lambda c: c.strip() in ("SYMBOL", "SERIES", "DATE1"))
        df.columns = df.columns.str.strip()
        day = pd.to_datetime(df.DATE1.iloc[0], format="%d-%b-%Y").date()
        for s in df[df.SERIES.str.strip().isin(EQUITY_SERIES)].SYMBOL:
            add(str(s), day)
    # An old symbol ends, and a new one starts, on the change date.
    with (EOD_DIR / "symbolchange.csv").open(encoding="latin-1") as f:
        for r in csv.reader(f):
            try:
                day = pd.to_datetime(r[-1].strip(), format="%d-%b-%Y").date()
            except (ValueError, IndexError):
                continue
            if any(sym.strip().upper() in seen for sym in r[-3:-1]):
                for sym in r[-3:-1]:
                    add(sym, day)
    return seen


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--monthly-dir", type=Path, required=True)
    seen = _build(ap.parse_args().monthly_dir)
    with CSV_PATH.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "first_seen", "last_seen"])
        w.writerows([s, a, b] for s, (a, b) in sorted(seen.items()))
    print(f"{len(seen)} symbols -> {CSV_PATH}")


if __name__ == "__main__":
    main()
