# NSE Index Membership History (Point-in-Time)

`data/index_membership_history.csv` — PIT table of which symbols were in which NSE index on which date — built from the current snapshot and NSE's published replacement press releases.

## Indices in scope

| index_id | name              | inception |
|----------|-------------------|-----------|
| 217      | Nifty 50          | 1996      |
| 218      | Nifty Next 50     | 1996      |
| 219      | Nifty 100         | 2003      |
| 221      | Nifty 500         | 1995      |
| 223      | Nifty Midcap 150  | April 2016 |
| 227      | Nifty Smallcap 250| April 2016 |
| 228      | Nifty Microcap 250| April 2019 |

How far to trust each index, and from when, is in [`COVERAGE.md`](../COVERAGE.md#indices-41): the NSE lists that agree with ours and the longest gap without one. Microcap 250 is not usable before 2021-06-12.

The full tracked set is **41 indices** across broad / sector / strategy / thematic families. The 7 above are the broad family; for the complete per-index table — id, family, target size, current member count, and the date range actually present in the data — see the generated [`COVERAGE.md`](../COVERAGE.md) at the repo root (machine source of truth: `data/index_registry.json`).

## Source

`https://niftyindices.com/Press_Release/ind_prs<DDMMYYYY>[_N].pdf`

URL pattern discovered via `sitemap.xml`. The page `/Resources/Press-Release` is JS-rendered and useless for scraping. Pre-July-2022 PDFs not all in current sitemap; recovered via union of 29 historical sitemap snapshots from Wayback CDX, plus targeted probe-sweep around Feb-end and Aug-end of each year (semi-annual Index Maintenance Sub-committee review windows).

## Pipeline

```
fetch_nse_snapshot.py     # NSE's current published constituent lists → data/current_snapshot/ (the seed)
fetch_press_releases.py   # union sitemap snapshots + probe-sweep → cache PDFs
parse_press_release.py    # PDF → {effective_date, index, included[], excluded[]}
                          # falls back to pdftoppm + tesseract OCR for image-only PDFs
parse_all.py              # run the parser over every cached PDF → data/parsed/*.json
build_history.py          # current snapshot + releases → intervals
validate.py               # gates G1–G10 (see below); writes docs/validation_report.md, exits 1 on a failure
pit_cli.py                # `python -m index_history.code.pit_cli member --index 'Nifty 50' --as-of 2022-06-15`
```

## Validation gates

`validate.py` runs ten gates and exits 1 if any but G5 fails; the latest run is in `docs/validation_report.md` and summarised in the main [README](../README.md#coverage-and-known-gaps). The offline gates also run in `pytest tests/`.

- **G1 snapshot match:** our members equal NSE's current published CSV for every index, on the day it was fetched.
- **G2 internal consistency:** Nifty 100 = Nifty 50 + Next 50, Nifty 500 = Nifty 100 + Midcap 150 + Smallcap 250, and sectors inside Nifty 500 as far as NSE's rule says.
- **G3 famous transitions:** documented real-world changes, one line each.
- **G4 cardinality:** the member count equals the registry's size on every day. Like G2, it also checks the dates of changes NSE has announced for later. An index whose size changed has dated `sizes`, each with its NSE document.
- **G5 Wayback cross-check:** live, against archive.org. Reported only, because an archived copy can be stale.
- **G6 known tickers:** every symbol is in `data/known_symbols.csv` for its time. Catches words from the prose ("NIFTY", "NSE") and OCR damage ("SHTV" for DISHTV).
- **G7 guessed dates:** no guessed date from 2018 on unless `manual_overrides/inferred_dates.json` lists it with a reason.
- **G8 independent lists:** the history equals each list in `data/independent_lists.csv`, but for the differences explained there. `kind` tells archived lists and month-end files (independent) from today's lists (the seed).
- **G9 release dates:** the parser records every date a release calls effective. One that no event carries fails, unless `manual_overrides/reviewed_dates.json` says what it belongs to.
- **G10 listed before joining:** no membership starts before the stock traded on NSE.

## Failure policy

A press release that fails to parse stops the build until it's either fixed or has a human-curated entry in `data/manual_overrides/`.

## Known limitations

- What is left out on purpose, and the one open point, are in the main [README](../README.md#coverage-and-known-gaps).
- Image-only press releases (scans) need `tesseract` + `pdftoppm`. Three of the 15 change a tracked index (`ind_prs23082021`, `ind_prs10092018`, `ind_prs24092018`); all three are hand-corrected from the page images. The other twelve were read too: bond and SME indices, launches, fund news and a court order. `parse_all --force` keeps the corrections (see [CONTRIBUTING](../CONTRIBUTING.md#2-correct-what-a-release-alone-does-not-say)).
