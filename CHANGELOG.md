# Changelog

## Unreleased

**F&O: notices that change earlier notices are read, and the log agrees with NSE's daily files.** The log
is current to 2026-12-23. Three withdrawals had been missed since 2014, and four circulars had been
skipped without a word. 319 → 326 intervals.

| Past membership that changes | Before | Now | Why |
|---|---|---|---|
| LTI, MPHASIS | in from 2019-05-31 | in from 2021-02-26 | the 2019 entry (`NSE/FAOP/40873`) was withdrawn by `NSE/FAOP/41132` |
| PNBHOUSING | in from 2019-05-31 | in from 2025-03-28 | the same |
| GRANULES | in through 2021-02-25 | out from 2018-11-30, back on 2021-02-26 | `NSE/FAOP/38923`, a scanned image |
| PTC | no row | in until 2019-01-31 | `NSE/FAOP/39461`, a scanned image |
| MCDOWELL-N | in from 2016-02-26 | also in until 2014-09-18 | `NSE/FAOP/27399`, no symbol parsed |
| FRL | no row | in until 2014-01-30 | announced before our circulars start; from NSE's daily file |

**A backtest that used this log as its F&O universe between 2014-01-01 and 2025-03-27 read some of these rows.**

- Future dates: CUPID, GROWW, HBLENGINE, LENSKART, LLOYDSME, TDPOWERSYS and WOCKPHARMA enter on 2026-12-30
  (`NSE/FAOP/77862`), if they still meet NSE's criteria. NBCC leaves on 2027-02-24 (`NSE/FAOP/78126`). POLYCAB stays: its exit
  (`NSE/FAOP/76865`) was withdrawn by `NSE/FAOP/77218`, titled "Update on Futures and Options contract on ...".
- ZEEL's 2023 exit was also withdrawn (`NSE/FAOP/55787`). Its dates were right; its source is now the 2024 circular.
- The parser knows every wording NSE has used to withdraw a circular. A plain entry or exit notice must have the form of every
  earlier one, or the build stops and names it. It also stops on a circular it cannot read, a listed circular that is missing, a later
  notice that drops a stock, a withdrawal of a circular with several stocks, and a typing error in `manual_events.json`. Some changes can
  still pass: see "What it cannot catch" in `fno_history/README.md`.
- An entry or exit announced again with another date now moves, in either direction. Before, a moved entry
  kept its old start, and an exit moved earlier was ignored.
- `fetch_circulars` exits 1 when NSE did not answer for a year or a file. It used to print a line and go on.
- New check: `python -m fno_history.code.check_daily_files`, also in `pytest`. On 384 days since 2014 the log now
  equals the stocks with futures in NSE's daily files. The old log fails it for seven stocks.
- Six more renames are known: GMRINFRA, SRTRANSFIN, TATAGLOBAL, TATAMOTORS, CROMPGREAV and SSLT. They change no row.

**The review effective 2026-12-31 is in the file.** `ind_prs11122026` was read but held back, because the
build dropped every change dated after the snapshot. It now settles the history against NSE's list of the
snapshot day and then applies what NSE has announced for later. An announced change that excludes a
non-member or includes a member stops the build. 21 names in and 21 out across eight indices: Nifty 500,
Smallcap 250, Microcap 250, Alpha 50, High Beta 50, Low Volatility 50, Nifty100 Low Volatility 30 and
Nifty100 Quality 30. 6,973 → 6,994 intervals; membership on every day up to 2026-12-30 is unchanged.
- **For consumers:** an empty `valid_to` no longer means "a member today" while such a change is
  pending. Test both dates.
- NSE releases are read through 2026-12-23. The two of that day change no tracked index.
- G2 and G4 also check the announced dates. G1 compares NSE's list on the day it was fetched, not on the
  day the gate runs; otherwise it would fail from 2026-12-31 until the next snapshot.

**Index membership repaired and proven against NSE's own lists.** 249 of 277 constituent lists NSE
published from January 2014 on, as archived, now equal the history exactly (120 before), and 274 of 294 of
its month-end files for Nifty 50 and Next 50 (104 before). Every difference is explained in
`index_history/docs/INDEPENDENT_LISTS.md`. The member count is right on every day since 2014 for every index
NSE sets a size for. 6,757 → 6,973 intervals; every changed row, with its cause, is in
`index_history/docs/rebuild_2026_12_changes.csv`. NSE releases are read through 2026-12-22.

What was wrong:
1. *Headings the parser missed.* "B. Revision in criteria and replacements in Nifty Energy index"
   (Energy 10 → 40 on 2024-12-31), "B. Inclusions in Nifty Bank index for adherence ..." (12 → 14 on
   2025-12-31), all 2016 releases (they say "scrips"), several 2015 layouts, and "LIX15 Index"
   sections read as part of the index above.
2. *Prose read as tickers.* `NIFTY`, `NSE` and `IISL` from the "About ..." text, and OCR damage such as
   `SHTV`. Symbols are now checked against `known_symbols.csv`, built from NSE's bhavcopies.
3. *Mergers treated as renames.* MINDTREE → LTM closed LTI's membership of Nifty IT; MSUMI → MOTHERSON
   merged two listed companies; DALMIABHA → DALBHARAT likewise. All three are their own symbols now,
   and the `lti_mindtree` and `pvr_inox` overrides, which patched the damage, are gone. The rename
   map is completed from NSE's symbol-change file, so **some symbols in the CSV changed name** (for example
   IDFCBANK → IDFCFIRSTB, TIPSINDLTD → TIPSMUSIC, AEGISCHEM → AEGISLOG).
4. *Revoked announcements applied.* `ind_prs15092021` replaced the lists of `ind_prs23082021`, and the
   March 2020 review was deferred, then cancelled; both were applied. `release_supersessions.json` records these.
5. *Scans and unusual layouts.* `ind_prs23082021`, `ind_prs10092018` and `ind_prs24092018` (the October 2018
   change of Nifty CPSE) are re-typed from the page images. Thirteen more releases no parser can read (a
   "Remarks" table, a different effective date per part) are corrected by hand. A `hand_corrected` key says
   who did it and from which pages, and protects the file from `parse_all --force`, which used to overwrite it.
6. *Gates that could not fail.* Sectors have dated sizes; `validate` exits 1; new gates for unknown
   tickers, guessed dates, independent lists, releases with several dates, and stocks not yet
   listed. The 200 rows with a guessed date are down to none, and the build no longer reads the clock (`fetched_on` in the snapshot manifest is its "today").

**CSV only: no database code.** The pipeline writes CSV files and nothing else. Removed: the
loader that synced one index of a database table to the CSV, the database-write mode of both
`build_history` scripts (`--csv-out` is now required), and two maintenance scripts that read or
wrote a private database (`detect_renames`, `refresh_current_snapshot`; the current-snapshot seed
has come from `fetch_nse_snapshot` since v0.2.0). Both `pit_cli` tools now answer from the
published CSVs (`--csv PATH` reads another copy). `sqlalchemy` and `psycopg2-binary` are no longer
requirements.

**Today is never marked a holiday.** `fetch_bhavcopy` treated any miss (404, a copy of the previous
session, a PR zip without the day's `bh`) as a holiday and wrote the empty marker that every later
run skips, so fetching up to today before NSE publishes that evening dropped the session for good
(2026-12-08 on one machine). A miss for today or later (IST) is now `not_published` (`pending` in
the progress line, `n_pending` in the summary) and writes nothing; `--end today` is the IST date.

**Renames and table loader.** ICICIPRULI→ICICILIFE (23-OCT-2026) and HEG→HEGAM (22-SEP-2026) carry
NSE's symbol-change dates; tests fail when an open interval is not in NSE's current list or a
renamed-away symbol remains. A table loader diffed one index of a database table against the CSV
(removed again before release; see above). The repo's own `tools/` package is now `scripts/`.

**Exclusions no longer erase membership.** The parser dropped table rows whose company name ends
in a `#` footnote mark, and `parse_all` never re-parsed cached PDFs, so 37 parsed files missed
rows the current parser reads (`*`-marked delisting/merger exclusions such as ADANIPOWER,
HEXAWARE, JUBILANT, MINDTREE in ind_prs20082020 / ind_prs01092022, and 8KMILES). `parse_all
--force` now re-parses, keeping a file whose new parse would lose events (no OCR on this machine).
`build_history` nets each index's events per day: an exclusion and inclusion on one day cancel
(NSE reversing an announcement, SHILPAMED 2020-03-27), and one exit listed in two PRs counts once
(FCONSUMER 2021-09-30). FCEL→FCONSUMER joins the rename map. 6,670 → 6,757 intervals; G2 13 → 11
of 20 invariants failing, G4 604 → 541 of 974.

**Data refresh through 2026-12-05.**
- F&O: 3 new circulars. ACUTAAS and APARINDS enter on 2026-11-25; GODFRYPHLP exits
  2027-01-27. 319 intervals, 139 open; open intervals match NSE's `fo_mktlots.csv`.
- Shareholding: 132 new filings, 66,026 rows, 3,047 symbols; every existing row kept.
- Index history: 23 new press releases (Oct 30 → Dec 4), none changing the 41 tracked
  indices (demerger dummies for HEG and India Glycols leave Nifty 500 / Smallcap 250 /
  Microcap 250 snapshots; the rest are IPO, SME, debt, Shariah and Nifty 1000). G1 0/41.
- Fix: NSE now serves shareholding XBRL from `nseindia.in`; `fetch_filings` merged by full
  URL and so listed every re-fetched filing twice. It now keys on record id + file name.
- Fix: niftyindices.com's `sitemap.xml` is now a soft-404, so off-cycle index PRs were no
  longer found. `fetch_press_releases` probes every day from the newest cached PR to today,
  and stops on a 403 rather than reporting "no new PRs".

**`nse_eod` — point-in-time market cap and NSE's band-hitter list.** `fetch_bhavcopy --dataset pr`
keeps the `bh` (band hitters), `bc` (corporate actions) and `mcap` (issue size, from 2024-02)
files of NSE's daily PR zip. New `build_market_cap` gives every daily OHLC row a share count and
market cap from NSE's `mcap`, else quarterly shareholding (renames followed), else a backfill
through bonuses and splits; the sources agree to a median 0.00% where they overlap. README
documents how the price-based circuit flags compare with NSE's `bh` list (99% recall, ~80% precision).

**`nse_eod` — daily price bands and circuit flags.** `fetch_bhavcopy --dataset bands`
downloads NSE's daily `sec_list_DDMMYYYY.csv` (each security's 2/5/10/20 % band; NSE
publishes file D after the close for the next session, and the build re-dates it). `build_daily_ohlc` joins it and adds `band_pct`, `upper_hit`, `upper_close`, `lower_hit`,
`lower_close`, and now keeps `deliv_qty` / `deliv_pct` from the bhavcopy.
- Fix: on some weekday holidays (e.g. 26-Jan-2024) NSE returns the previous session's
  bhavcopy with HTTP 200; the fetcher saved it under the holiday's date and the build counted
  that session twice. The fetcher now checks the file's own date, and the build drops
  duplicate (symbol, date, series) rows.

**Data license: CC BY 4.0 → CC0 1.0.** The data files are now dedicated to the public
domain — use them however you like. Code stays MIT.

**Index history — dropped Nifty100 Equal Weight (42 → 41 indices).** Equal-weight indices
hold the same members as their parent (Nifty 100), so tracking one adds no information; it
also had no press releases of its own, so all its rows were "member since 2014" floor
stubs. Use Nifty 100 instead.

**Data refresh (2026-11-02) — index history through 2026-10-13, F&O through 2026-10-28.**
- Index: 124 new NSE Indices press releases (2026-05-20 → 2026-10-29), incl. the Sep-2026
  semi-annual review (BSE into Nifty 50, WIPRO out) and the June/Sep strategy reviews.
  6,525 → 6,670 intervals (after dropping Equal Weight). G1 0/41, G3 29/29, G4 608/984 → 604/974.
- `current_snapshot/`: NSE retired `nseindia.com/api/equity-stockIndices`; the 13 indices
  that used it now pull static constituent CSVs (`archives.nseindia.com` / `niftyindices.com`).
- Parser fixes (`parse_press_release.py`), re-applied to every 2025–26 PR:
  - digit-leading symbols (3MINDIA, 360ONE) and footnote-marked names (`Vedanta Ltd.* VEDL`)
    were dropped from replacement lists;
  - one-index sub-headings ("B. Replacement in Nifty50 Value 20 index:") were swallowed by the
    section above — recovered Nifty50 Value 20 reviews in Feb/Aug 2025 and Sep 2026;
  - "Nifty India Consumption" is now an alias of Nifty Consumption.
  `tests/test_index_parser.py` pins both.
- Renames: HEG → HEGAM (graphite demerger, DUMMYHEG dropped), ICICIPRULI → ICICILIFE (index
  and F&O).
- F&O: 4 new circulars — introductions COROMANDEL, CUB, DATAPATTNS, KARURVYSYA, NAVINFLUOR,
  SYRMA (10-28); exclusions POLYCAB, INOXWIND (12-30). 317 intervals / 281 symbols / 138 open.
- Shareholding: Jun + Sep 2026 quarters added — 59,773 → 65,881 rows, 2,261 → 3,021 symbols
  (720 new symbols carry only 2026 filings so far), data through 2026-10. Every existing
  row kept unchanged. 237 older filings 404 on NSE and stay missing.
- Shareholding incremental refresh (the raw XBRL cache is gone, and NSE's per-symbol endpoint
  now returns only ~23 recent filings, so the old full-rebuild path would have lost history):
  - `fetch_filings --since DD-MM-YYYY`: every filing submitted in a window, main board + SME,
    in 2 calls instead of ~2,900; also picks up symbols listed after `_universe.csv`.
  - re-fetched filing lists are merged into the committed ones, never replace them.
  - `download_xbrl --new-only`, `parse_xbrl --append` (keeps existing rows, de-duplicates
    NSE's repeated filings). `tests/test_shareholding_incremental.py` pins all three.

**F&O history — refreshed through 2026-10 and reconciled against NSE's live F&O list (2026-10-09).**
- Data: 11 new circulars (May–Sep 2026): introductions GVT&D, RADICO (05-27), ATHERENERG,
  MAHABANK, SAGILITY (08-26), ANANDRATHI, ENRIN, UJJIVANSFB (09-30); exclusions EXIDEIND, NUVAMA
  (07-29), DALBHARAT (08-26), BAJAJHLDNG (10-28), IEX, IREDA (11-25).
- Build/parse fixes — each one left a phantom or missing membership in the published CSV:
  - **Withdrawn introductions** ("Withdrawal of Introduction of F&O Contracts on …") were parsed
    as introductions: GLAND, CASTROLIND, ARE&M, FSL, SUPREMEIND showed as members though they
    never entered. New `withdrawal` kind cancels the announced introduction.
  - **Withdrawn circulars** ("… circular NSE/FAOP/57580 … stands withdrawn"): CONCOR's 2023
    exclusion was cancelled, so CONCOR never left. New `cancels_circular` kind.
  - **Discontinuations** (merger/delisting exits, "Discontinuation of F&O Contracts in the
    security … (SYM)") were never fetched: RANBAXY, CAIRN, ABIRLANUVO, CAPF now close.
  - **Renames while in F&O**: an exclusion under the new name now closes the interval opened
    under the old one (`RENAMES`): PVR→PVRINOX, RDEL→RNAVAL, SKSMICRO→BHARATFIN, KPIT→BSOFT,
    LTI→LTIM→LTM, … Intervals keep the symbol as printed in their circular.
  - **Duplicate notices** (.pdf + .zip re-issues, "Update" circulars) produced zero-length
    intervals and, in GSPL's case, kept a 2022 exclusion from closing. De-duplicated; same-date
    re-announcements are no-ops; zero-length intervals are dropped.
  - **Digit-leading symbols** (360ONE) never matched the symbol patterns.
  - **.zip bundles** are now extracted by `fetch_circulars` (3 of 2026's introductions were zip-only).
- `manual_events.json`: curated events with no circular, each with a source (HCC's exit
  2018-11-30, from the NSE F&O bhavcopy).
- `build_history --csv-out` (no database needed), matching `index_history`.
- Result: every open interval is on NSE's F&O list today (after renames); the 76 current
  members without an interval all traded F&O in Jan 2014 (pre-coverage, never excluded).
  311 intervals / 278 symbols / 134 open. `tests/test_fno_build_rules.py` pins each fix (39/39).
- Repeat exclusions with no re-introduction collapse to the last date (MRF, APOLLOTYRE, ZEEL
  had duplicate `(symbol, valid_from)` stubs), same rule as `index_history`.

**Disk cleanup — purged local raw XBRL cache (2026-06-13).**
- Deleted `shareholding_history/data/xbrl/` (~16 GB, ~60K `SHP_*.xml` files) to
  reclaim disk. The directory is git-ignored (raw source cache), so nothing
  committed was lost — `data/filings_index/` and `data/parsed/` outputs remain
  intact.
- Rebuild path if raw XBRL is needed again: rerun `fetch_filings.py` then
  `download_xbrl.py` (resumable). Documented in `shareholding_history/README.md`.

**Index history — build fix: dedup superseded excludes (early-period accuracy).**
- `build_history.py` now collapses a run of exclude events for the same symbol
  with no intervening re-inclusion down to its *last* effective date. NSE
  routinely re-announces a deferred reconstitution with a later effective date
  (e.g. the March-2020 review was COVID-deferred to June 2020), so a symbol
  appeared in two exclude lists ~3 months apart. The old build closed the
  interval at the *first* exclude and fabricated a phantom "member since
  launch" stub from the *second* (orphan-exclude), inflating early-period
  membership.
- Effect: mean per-month cardinality error (vs target size) drops sharply for
  every broad index — Nifty 500 13.5 → 1.6, Smallcap 250 23.5 → 11.0, Midcap
  150 13.9 → 6.9, Next 50 4.4 → 1.8, Nifty 50 0.4 → 0.0. Overall Gate 4
  failures 619 → 608. G1 (0/42) and G3 (0/29) unchanged; pytest 16/16.
- Residual early-period over-count is now dominated by genuine missing include
  events (symbols seeded at the launch floor that actually joined later),
  tracked under R1b in `ROADMAP.md`.

**Index history — added Nifty Microcap 250 (41 → 42 indices).**
- New broad-family registry record (`id` 228, `target_size` 250, launch
  2019-04-01, snapshot `ind_niftymicrocap250_list.csv`).
- Re-parsed the 44 cached press releases that reference the index so its
  include/exclude events are extracted; rebuilt `index_membership_history.csv`
  (now ~6,730 intervals, +815 Microcap intervals).
- Reconstructs to NSE's published current list exactly (G1 snapshot match
  0/42; the `DUMMYALCAR` placeholder in the NSE CSV is filtered, leaving 250
  real constituents). Famous-transition gate unaffected (G3 0/29).
- Coverage caveat: NSE press-release coverage for Microcap 250 begins
  **2021-10**, so the index is reliable from then. Its 2019-04 → 2021-10
  stretch is seeded from the current snapshot and over-counts (walk-back drift,
  ~+15), consistent with the documented best-effort early-coverage limitation.

## v0.2.0 — 2026-05-11 — Multi-family coverage, registry, validation overhaul

**Index history — coverage 6 → 41 indices** (broad + sector + strategy + thematic).
The dataset previously tracked only the six broad-market indices. v0.2.0 adds
35 more across three new families.

- New `index_history/data/index_registry.json` is the single source of truth
  for every tracked index: `id`, `canonical_name`, `family`, `launch_date`,
  `target_size`, `aliases`, `snapshot_slug`, `snapshot_url`. Adding a new
  index is one JSON record + a re-fetch + rebuild.
- `parse_press_release.py`, `build_history.py`, `validate.py`, and
  `fetch_nse_snapshot.py` all consume the registry — no more hardcoded
  index lists across files.
- Sector indices (15): Bank, IT, FMCG, Pharma, Auto, Metal, Realty, Energy,
  PSU Bank, Private Bank, Healthcare, Financial Services, Media, Consumer
  Durables, Oil & Gas.
- Strategy indices (9): Alpha 50, High Beta 50, Low Volatility 50, Nifty50
  Value 20, Nifty100 Equal Weight, Nifty100 Low Volatility 30, Nifty100
  Quality 30, Midcap 50, Smallcap 50.
- Thematic indices (11): Commodities, Consumption, CPSE, Infrastructure, MNC,
  PSE, Services Sector, India Manufacturing, India Defence, Tata 25% Cap,
  MAATR.
- `fetch_nse_snapshot.py` gained an `nseapi:<INDEX NAME>` URL transport that
  uses nseindia.com's `/api/equity-stockIndices` JSON endpoint (warmed-up
  cookie session) for indices not mirrored on `archives.nseindia.com`.

**Pre-2017 PR parser overhaul.**
- Recognises legacy "CNX"/"S&P CNX" prefixes (`CNX Nifty`, `CNX Nifty Junior`,
  `CNX 100`, `CNX 500`, `CNX Bank`, `CNX IT`, etc.) so 2014–2016 PRs map onto
  the post-rebrand canonical names.
- Recognises the parenthesised "(N) Section Name Index" header form used in
  pre-2017 PRs (post-2017 PRs use bare "1) Section Name").
- Auto-detects the early-2014 NSE PDF font glitch where pdfplumber extracts
  each glyph twice ("IInnddeexx") and falls back to OCR (`pdftoppm` +
  `tesseract`) on those documents.
- More robust symbol-row regex: handles OCR output that drops the "Sr. No."
  column or inserts cell-border pipes (`| 6 | Some Co. SYMBOL`).
- All 55 previously-empty pre-2017 Index-Maintenance PDFs now re-parse cleanly.
- Total parsed PRs with at least one event for a tracked index: 130 (was ~100).

**Build pipeline.**
- Per-index launch-date floor — `build_history.py` no longer emits intervals
  before an index existed. Nifty Midcap 150 / Smallcap 250 clamped to
  2016-04-01; sector indices clamped per their own launch.
- **Reverse-reconciliation fix**: build opens an inferred-include interval
  for any symbol present in NSE's current snapshot but absent from our
  walk-forward (the symbol was excluded in some PR we parsed, then
  re-included in a later PR we did not parse). Without this, symbols like
  BANKBARODA (excluded from Nifty Next 50 in 2021-03-31, re-included later)
  silently dropped from "today's" membership. Drove Gate 1 to 0/41.
- The database import is now lazy — `build_history --csv-out` runs on
  a clean public clone with no database.
- Symbol-rename `TATAMTRDVR → TMPV` changed to `_DUMMY_DROP`. Collapsing the
  DVR class into TMPV caused walk-forward to spuriously close TATAMOTORS'
  Nifty 50 interval at the 2017 PR that excluded TATAMTRDVR from a different
  index. The DVR is no longer listed; dropping it from canon is safe.

**Validation overhaul — 5 gates, no Postgres.**
`validate.py` rewritten to read from CSV + registry only. Runs on a clean
public clone.
- **G1 snapshot match** — `members(today, idx)` must equal NSE's published
  current CSV (DUMMY*/TEMP* placeholders filtered). Currently **0/41**.
- **G2 internal consistency** — Nifty 50 ⊆ Nifty 100, Nifty 100 ⊆ Nifty 500,
  each sector ⊆ Nifty 500. 19 semi-annual sample dates.
- **G3 famous transitions** — 29 hand-curated PIT checks covering all four
  families (broad, sector, strategy, thematic). Currently **0/29**.
- **G4 cardinality** — fixed-size indices' member count == target on
  quarterly samples; pre-launch dates skipped per index.
- **G5 Wayback cross-check** — pulls every Wayback Machine snapshot of each
  index's `archives.nseindia.com/.../ind_<name>list.csv`, samples up to 8
  evenly across time, diffs against our reconstruction at the snapshot's
  exact date. Nifty 50 currently has **mean drift 0.0** across 5 snapshots.
  Skip with `--skip-wayback` for a 30-second run.

**Numbers.** CSV grew from 2,820 → ~5,920 intervals across 41 indices.
838 events from 130 PRs. 16/16 pytest pass.

**Known limitations** — pre-2018 cardinality drifts ±2–13 on broad indices
and somewhat more on sparse-PR strategy/thematic indices, all due to
walk-back from current snapshot through balanced events not being
idempotent under lateral inter-index moves. ROADMAP R1b (2014-01-01 seed
snapshot per index) closes the gap.

## v0.1.0 — 2026-05-10 — Initial public release

First open release. Two datasets, both as CSV + parsed-JSON intermediate.

**Index history** (`index_history/data/index_membership_history.csv`)
- 2,820 half-open intervals across 6 NSE indices: Nifty 50, Next 50, 100, 500, Midcap 150, Smallcap 250.
- Coverage: high confidence 2017+, partial 2014–2016.
- Walk-back seeded from NSE Indices' authoritative published CSVs at `archives.nseindia.com`.
- Snapshot-reconciliation step: walk-back intervals still open today whose symbol is *not* in NSE's official current list are auto-closed at the next semi-annual review with `notes='inferred-exclude'`.
- Image-only PDFs OCR'd via `tesseract` + `pdftoppm`.
- All 13 famous transitions reconcile (HDFC merger, ZOMATO→ETERNAL, INDIGO/MAXHEALTH inclusion, MINDTREE→LTM rename, ADANIGAS→ATGL, etc.).
- Symbols stored canonically — terminal name in any rename chain.

**F&O history** (`fno_history/data/fno_membership_history.csv`)
- 311 half-open intervals across 270 distinct symbols, 2014–2026.
- 140 currently-open intervals (NSE's actual ~220 F&O list — 80 missing are pre-2014 introductions never excluded since).
- Source: parsed FAOP circulars from `nseindia.com/api/circulars`.

**Code**
- MIT-licensed (`LICENSE`).
- Build pipeline runs CSV-only, no database required (`build_history --csv-out`).
- 16-test pytest suite covering all famous transitions + Nifty 50 size invariant + 3 F&O reconciliation cases.

**Data license**
- CC BY 4.0 (`LICENSE-DATA`). Attribution required.
- Raw NSE press release / circular PDFs intentionally not redistributed; users rebuild via `fetch_press_releases.py` and `fetch_circulars.py`.

**Known gaps** — see `ROADMAP.md` for the full list. Highest impact:
- Pre-2017 NSE Indices PRs (~40 image-only or layout-incompatible PDFs).
- Pre-2014 F&O introductions (RELIANCE, INFY, TCS, HDFCBANK, etc. absent from open intervals).
