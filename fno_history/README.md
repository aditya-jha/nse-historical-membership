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
- 6 circulars or events are read by hand (`data/manual_events.json`): 3 scanned images, 1 the parser finds no symbol in, 1 withdrawal of several stocks (`NSE/FAOP/41132`), and 1 exit announced before our circulars start.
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
    source      VARCHAR(50),          -- always 'circular' (also for FRL, whose exit comes from NSE's daily file: see its source_url)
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
| `cancels_circular` | "circular NSE/FAOP/NNNNN … stands withdrawn", "the aforesaid circular stands withdrawn", and the like | drops the circular it names, if that is about one stock; otherwise a person decides |
| new date | the same entry or exit announced again with another date | the later notice wins, whether the date moves forward or back |
| not fetched before Dec 2026 | "Update on Futures and Options contract on …" | read like any other: NSE withdrew the exclusions of ZEEL (2023) and POLYCAB (2026) under this title |
| manual | `data/manual_events.json` | what a person read: an event with no circular, or a circular the parser cannot read (each carries its source) |

**When the build stops.** A plain entry or exit notice is accepted only if it has the form of every one NSE has issued
since 2014. `build_history` names the circular, writes nothing and exits 1 when
- a notice has words of withdrawing, cancelling, postponing, deferring, replacing or revising, and we cannot tell which circular it changes and how;
- an entry notice names another F&O circular but gives no market lots, or has a word entry notices never have ("not", "void", "recalled", ...);
- an exit notice does not say "no contracts ... shall be available", or is about an earlier exit of the same stock without saying that it revises it, or revises it without one clear new date;
- a later notice of an entry leaves out a stock of the first one, and nothing withdrew that stock;
- a withdrawal is of a circular with several stocks (it may be for one of them only), of a circular we do not have, or of one that has taken effect;
- a notice whose title mentions an index names a circular on a stock;
- a stock circular is a scanned image, or has no date, no symbols, or fewer symbols than its title says (unless the other notice of the same entry has them);
- a circular in `data/circular_list.csv` has no parsed file (a lost withdrawal would bring the old exit back);
- a notice does not fit the ones before it: an entry of a stock already in F&O, an exit of one that has left;
- an entry in `data/manual_events.json` has an unknown kind or field, a wrong date, or a circular number that is not in `data/circular_list.csv`.

**What it cannot catch.** A program cannot understand every sentence NSE may write. These still pass:
- a change under a title that `fetch_circulars` does not fetch, or announced by another department only;
- a normal-looking entry or lot-size notice that says in new words that one of its stocks stays out, while it still lists it;
- a first notice whose title gives no number of securities, with a table row we could not read.

Until the announced day, nothing else finds such a mistake. From that day, two checks do: the loader's comparison with NSE's lot file,
which refuses the load, and `check_daily_files --fetch`. So read NSE's notices yourself around an announced date.

**What to do.** Read the circular, then add an entry to `data/manual_events.json`. It replaces the parser's reading of that circular.
- Fields: `kind` (`introduction`, `exclusion`, `withdrawal`, `cancels_circular`, or `null` for "changes nothing by itself"), `circular_no`,
  `circular_date`, `effective_date`, `symbols`, `cancels`, `source_url`, `read_by`, `notes`. No others.
- An event with no circular has `"no_circular": true` instead of `circular_no`, and says in `notes` where the date comes from (FRL).
- When a withdrawal covers all stocks of a circular, enter it as `cancels_circular` with `cancels`.
- When it covers only some, add two: the old circular with the stocks that still apply, and the withdrawal with `"kind": null`.

**A table row that wraps.** In 11 stored entry notices a long company name takes two lines, and the parser misses that symbol. In a new batch you see
`FAOPnnnnn: introduction with date ..., symbols [...], title says 7`, with six symbols listed. Open the PDF, find the missing symbol, and enter the
circular by hand with all seven. Usually the lot-size notice, a day before the start, has the row in full and the stop goes away by itself; do not wait for it if the log must load earlier.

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
code and parsed files from the local clone of this repo, fetches the newest circulars from NSE, rebuilds the log, and compares the
members of the day with NSE's lot file (`fo_mktlots.csv`). It replaces the table only when the two agree.
It uses **whichever branch is checked out in that clone** (it runs `git pull --ff-only`, and never switches branch). So a correction
counts only after it is merged and the clone is on an up-to-date `main`.

A refused load changes nothing: **the old rows stay in the table**, future ones included. Exit 1 means the log and NSE's lot file differ.
Exit 2 means an error: a build stop (the message ends with the circulars to read), or NSE did not answer. So:
1. Load before an announced date (for example before 2026-12-30), so the coming entries and exits are in the table.
2. Load again once NSE's lot file shows the new list, and require exit 0. Until the file shows it, the load is refused, which is right.
3. On exit 1 or 2, a stock may have been loaded in step 1 that did not join, and it stays a member in the table. A person finds NSE's notice,
   corrects this repo (`data/manual_events.json`), merges that, updates the clone, and loads again until it exits 0.

What a reader of the table sees for a stock NSE lists today:

| Rows of the stock | Meaning |
|---|---|
| none | not in the log. That is right only for a stock in F&O since before 2014. EntropyTerminal's `IndiaFnoUniverse` takes every such stock as a member since 2000-01-01, so a new entrant with no row gets a false history |
| only closed rows | not a member today: the log is behind, or an exit was withdrawn |
| a row that starts later | a member from that date, not before |

## Known limitations

1. **Coverage starts 2014.** Symbols that joined F&O before 2014 and were never excluded (e.g., RELIANCE, INFY, TCS) are absent. To recover them: scrape pre-2014 NSE circulars (different URL pattern, less consistent format) OR seed the table from a 2014 snapshot of NSE's F&O list if one exists.
2. **11 entry notices parsed with fewer symbols than their title says** (table rows that wrap). The other notice of the same entry has the rest; the build checks that and stops if it does not. See "A table row that wraps".
3. **CMPT/SURV circulars skipped**: those mention "Exclusion" but are clearing/surveillance notices, not F&O segment changes. Correctly skipped.
4. **Index F&O introductions skipped**: e.g. "Introduction of F&O on Nifty Midcap Select Index" — those add an index-level future, not a stock-level F&O membership change.
