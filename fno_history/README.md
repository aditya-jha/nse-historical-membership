# NSE F&O Membership History (Point-in-Time)

`data/fno_membership_history.csv` — PIT table of which symbols were in NSE's Futures & Options segment on which dates — built by parsing FAOP circulars from `nseindia.com/api/circulars`.

## Why a separate pipeline from `index_history/`?

F&O segment membership is governed by **NSE Exchange** (the trading exchange), while index membership is governed by **NSE Indices Limited** (a separate subsidiary). They publish at different domains in different formats:

|             | index_history                               | fno_history                                       |
|-------------|---------------------------------------------|---------------------------------------------------|
| Publisher   | NSE Indices Limited                         | NSE Exchange                                      |
| URL         | `niftyindices.com/Press_Release/`           | `nsearchives.nseindia.com/content/circulars/`     |
| Discovery   | `niftyindices.com/press-release?date=YYYY`  | `nseindia.com/api/circulars?dept=FAO&fromDate=…`  |
| Anti-bot    | none                                        | session cookies required (warm via homepage GET)  |
| File type   | mostly PDF                                  | mostly PDF, some `.zip`-bundled (post-2024)       |
| Content     | index inclusions/exclusions                 | F&O introduction/exclusion                        |

## Coverage

- 219 F&O circulars, 2014 to 2026-12-23, listed in `data/circular_list.csv`: introductions, exclusions, withdrawals, discontinuations, and other notices about the contracts on a stock.
- They hold 4 withdrawals of an announced entry and 5 withdrawals of a whole circular: one entry (LTI, MPHASIS and PNBHOUSING, 2019), three exits (ZEEL and CONCOR, 2023; POLYCAB, 2026) and one change of an exit date (BERGEPAINT, 2025).
- 5 circulars or events are read by hand (`data/manual_events.json`): 3 scanned images, 1 the parser finds no symbol in, and 1 exit announced before our circulars start.
- 326 interval rows in `fno_membership_history.csv`, covering 291 distinct symbols (2026-12-23).
- 142 members on 2026-12-23. NSE lists 218 stocks that day; the other 76 joined before 2014 and never left, so no circular names their entry.
- Announced for later: seven entries on 2026-12-30 (`NSE/FAOP/77862`), and the exits of INOXWIND (2026-12-30), GODFRYPHLP (2027-01-27) and NBCC (2027-02-24).

**Shipped & freshness:** the headline `fno_membership_history.csv` and the `parsed/*.json` intermediates are committed — read them directly, no rebuild needed. Raw circular PDFs are not redistributed (rebuild via `fetch_circulars.py`). Current data-through date is shown in the repo-root [`COVERAGE.md`](../COVERAGE.md).

## Pipeline

```
fetch_circulars.py    # nseindia.com/api/circulars → cache PDFs (incl. zip extraction)
parse_circulars.py    # PDF → {kind, effective_date, symbols, …}
build_history.py      # notices in the order NSE made them → half-open intervals
check_daily_files.py  # the log against NSE's daily F&O files
pit_cli.py            # members --as-of / was-fno / changes
```

## Schema

```sql
CREATE TABLE fno_membership_history (
    id          BIGSERIAL PRIMARY KEY,
    symbol      VARCHAR(50) NOT NULL,
    valid_from  DATE NOT NULL,
    valid_to    DATE,                 -- NULL = no exit announced
    source      VARCHAR(50),          -- 'circular'
    source_url  TEXT,
    circular_no VARCHAR(40),          -- e.g. 'NSE/FAOP/73205'
    notes       TEXT,
    created     TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE (symbol, valid_from)
);
```

A symbol may have multiple intervals (re-introduction after exclusion). PIT query: `valid_from <= D AND (valid_to IS NULL OR valid_to > D)`. Always test both dates: the file also holds entries and exits NSE has announced for later. NSE announces an entry "subject to fulfilment of eligibility criteria" and has withdrawn some before they took effect (GLAND, CASTROLIND, ARE&M, FSL, SUPREMEIND), so load again on the day (see "Loading the log into a database").

## Verified spot checks

- HDIL: F&O member up to 2018-04-27, excluded thereafter. ✓
- ZOMATO: introduced 2024-11-29 (NSE/FAOP/65295). ✓
- JIOFIN: introduced 2024-11-29. ✓
- SAMMAANCAP: introduced 2025-08-29, excluded 2026-07-01 (NSE/FAOP/73769). ✓
- November 2024 batch: 45 introductions on 2024-11-29 (matches NSE's published big addition list).

## Event kinds the build understands

| Kind | Circular wording | Effect |
|---|---|---|
| `introduction` | "Introduction of Futures & Options Contracts on …" | opens an interval |
| `exclusion` | "Exclusion of Futures and Options contracts on …", "Discontinuation of F&O Contracts in the security … (SYM)" | closes the open interval (renames followed) |
| `withdrawal` | "Withdrawal of Introduction of F&O Contracts on …" | removes the announced entry; the build stops if the stock is already trading |
| `cancels_circular` | "circular NSE/FAOP/NNNNN … stands withdrawn", "the aforesaid circular stands withdrawn", and the like | drops the circular it names |
| new date | the same entry or exit announced again with another date | the later notice wins, whether the date moves forward or back |
| not fetched before Dec 2026 | "Update on Futures and Options contract on …" | read like any other: NSE withdrew the exclusions of ZEEL (2023) and POLYCAB (2026) under this title |
| manual | `data/manual_events.json` | what a person read: an event with no circular, or a circular the parser cannot read (each carries its source) |

**When the build stops.** `build_history` names the circular and writes nothing when
- a notice speaks of withdrawing, cancelling, postponing, deferring, replacing or revising an earlier one and we cannot tell exactly what it does;
- a withdrawal names a circular we do not have, names some of the stocks of a circular with several, or comes after the date it withdraws;
- a stock circular is a scanned image, or has no date, no symbols, or fewer symbols than its title says (unless the second notice of the same entry has them);
- a circular in `data/circular_list.csv` has no parsed file (a lost withdrawal would bring the old exit back);
- a notice does not fit the ones before it: an entry of a stock already in F&O, an exit of one that has left.

Read the circular, then add an entry to `data/manual_events.json` with its `circular_no`, `circular_date`,
`effective_date`, `symbols`, `kind`, `source_url`, `read_by` and a note. It replaces the parser's reading of that
circular. When a withdrawal covers only some stocks, add two: the old circular with the stocks that still
apply, and the withdrawal itself with `"kind": null`.

**Renames:** `build_history.RENAMES` maps an old symbol to its successor so an exclusion published
under the new name closes the interval opened under the old one. Output keeps the printed symbol.

**Reconcile after every refresh:** the members of the day (after renames) must equal NSE's current
`nsearchives.nseindia.com/content/fo/fo_mktlots.csv` minus pre-2014 legacy members. Look at its month
columns too: a stock with contracts beyond its exit date in our file has had that exit withdrawn (POLYCAB).

**Check the whole history:** `python -m fno_history.code.check_daily_files --fetch`. NSE's daily F&O file (the
"bhavcopy") lists every contract of that day, so it shows which stocks really had futures. The check compares
the log with it on 384 days from 2014-01-01 to 2026-12-23: mid-month every month, and the trading days on both sides of every entry
and exit. It finds no difference. The stocks of each checked day are in `data/nse_daily_files.csv`, and
`pytest` repeats the check offline. After a refresh, run it with `--fetch` so the new dates are covered.

## Loading the log into a database

An example is EntropyTerminal's `tools.universe.refresh_fno_membership`. It does **not** load the committed CSV: it takes the
code and parsed files from this repo's `main`, fetches the newest circulars from NSE, rebuilds the log, and compares the
members of the day with NSE's lot file (`fo_mktlots.csv`). It replaces the table only when the two agree.

A refused load (exit 1 or 2) changes nothing: **the old rows stay in the table**, future ones included. So:
1. Load before an announced date (for example before 2026-12-30), so the coming entries and exits are in the table.
2. Load again once NSE's lot file shows the new list, and require exit 0. Until the file shows it, the load is refused, which is right.
3. On exit 1, a stock may have been loaded in step 1 that did not join, and it stays a member in the table. A person finds NSE's notice,
   corrects this repo (`data/manual_events.json`), and loads again until it exits 0.

What a reader of the table sees for a stock NSE lists today:

| Rows of the stock | Meaning |
|---|---|
| none | not in the log. That is right only for a stock in F&O since before 2014. EntropyTerminal's `IndiaFnoUniverse` takes every such stock as a member since 2000-01-01, so a new entrant with no row gets a false history |
| only closed rows | not a member today: the log is behind, or an exit was withdrawn |
| a row that starts later | a member from that date, not before |

## Known limitations

1. **Coverage starts 2014.** Symbols that joined F&O before 2014 and were never excluded (e.g., RELIANCE, INFY, TCS) are absent. To recover them: scrape pre-2014 NSE circulars (different URL pattern, less consistent format) OR seed the table from a 2014 snapshot of NSE's F&O list if one exists.
2. **11 introductions parsed with fewer symbols than their title says** (table rows that wrap). NSE announces each entry twice, and the other notice has the rest; the build checks that and stops if it does not.
3. **CMPT/SURV circulars skipped**: those mention "Exclusion" but are clearing/surveillance notices, not F&O segment changes. Correctly skipped.
4. **Index F&O introductions skipped**: e.g. "Introduction of F&O on Nifty Midcap Select Index" — those add an index-level future, not a stock-level F&O membership change.
