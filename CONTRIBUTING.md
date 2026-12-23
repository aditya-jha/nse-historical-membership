# Contributing

Anything that improves the dataset's quality or coverage is welcome. The five contribution paths below are listed in rough order of leverage — `Add a missed press release` and `Add independent NSE lists` have the highest impact.

---

## 1. Add a missed press release

Symptom: a famous-transition or archive cross-check fails because we never saw the PR that recorded it.

```bash
# Find the missing PR — usually a niftyindices.com URL or a Wayback snapshot.
# Drop it into the cache and re-parse.
cp ind_prs<DDMMYYYY>.pdf index_history/data/press_releases/
python -m index_history.code.parse_all
python -m index_history.code.build_history --csv-out index_history/data/index_membership_history.csv
pytest tests/
```

If the parser handles it, you're done — open a PR with the new CSV and the updated `parsed/<stem>.json`. If the parser fails on it, see path 4 below.

---

## 2. Correct what a release alone does not say

Everything here is in `index_history/data/`. Re-run `build_history` afterwards, and give the NSE source in the entry.

| The problem | Where it goes |
|---|---|
| A later release revokes or replaces an announcement | `manual_overrides/release_supersessions.json`: the two release ids, the indices, the symbols if not the whole list, and NSE's words. An entry that matches nothing stops the build. A release that only moves a date needs no entry; the later one wins. |
| A company got a new ticker | `manual_overrides/symbol_renames.json`, from [NSE's symbol-change file](https://nsearchives.nseindia.com/content/equities/symbolchange.csv). |
| Two companies merged | Map only the listing that survived. The absorbed company keeps its own symbol and leaves through the release that excludes it. Mapping both once closed LTI's membership of Nifty IT on MindTree's exit. |
| A release no parser reads (a scan, a "Remarks" table, several effective dates) | Correct `parsed/<stem>.json` by hand: see below. |
| No release explains an entry or exit | `manual_overrides/inferred_dates.json`, with the date and a reason. Gate 7 fails on a guessed date from 2018 on that is not there. |
| An index changes size | A new step in its `sizes` in `index_registry.json`, with the release that says so. |
| An event no press release covers | A new JSON in `manual_overrides/` with `effective_date`, `events` (`index_id`, `excluded`, `included`), `source`, `source_pdf`, `source_url`. |

**Hand-corrected parses.** Add a top-level `"hand_corrected": {"on": "<date>", "why": "<what the parser cannot read>"}`. `parse_all --force` never overwrites a file that has it. (Before December 2026 a forced run replaced any file whose new parse did not *lose* events, which silently undid a hand edit of `ind_prs28022024.json`.) An event may carry its own `"effective_date"` when a release has more than one. To go back to the parser, delete the key.

F&O equivalents: an event with no circular goes in `fno_history/data/manual_events.json` (with its source), and a rename while in F&O goes in `RENAMES` in `fno_history/code/build_history.py`. Then run `python -m fno_history.code.build_history --csv-out fno_history/data/fno_membership_history.csv`.

---

## 3. Add independent NSE lists

`data/independent_lists.csv` holds constituent lists NSE published at the time, and gate 8 compares the history with each. Some strategy and thematic indices have few (see `supported from` in [`COVERAGE.md`](COVERAGE.md)). A copy from the Internet Archive or your own downloads is the contribution that adds most trust. Explain any difference in the `explanation` column.

---

## 4. Improve the parser

Look at `parse_press_release.py`. Common ways it fails:

- A new section-header layout (e.g. `"NIFTY 500 Index"` vs `"Nifty 500"`).
- A new exclusion-marker phrase (`is being excluded` vs `shall be excluded`).
- Multi-line wrapped table rows that pdfplumber's text extraction joins poorly.

Open a PR with both the parser fix and the previously-failing PDF as a fixture. The `parse_all` summary will show the recovery (`im_with_events` count goes up).

---

## 5. Validation gates

`validate.py` runs eight gates and exits 1 if any but G5 fails: snapshot match (G1), internal consistency (G2), famous transitions (G3), cardinality (G4), Wayback cross-check (G5, network, reported only), known tickers (G6), guessed dates (G7) and independent NSE lists (G8). New transitions worth adding to `FAMOUS`:

- Any merger / demerger that touches a Nifty 50 / 500 constituent.
- Any rename (canonicalised name in the CSV must match).
- Any documented inclusion/exclusion at a known effective date.

A new transition is one line in `validate.py`'s `FAMOUS` list and one line in `tests/test_pit_lookups.py`'s parametrization.

---

## What we *don't* accept

- **Index data sourced from non-public/scraped paid feeds.** Everything in this repo is derived from NSE's free public press releases and circulars, and stays that way.
- **Raw NSE PR PDFs in commits.** They're under NSE's copyright; we redistribute parsed facts, not the source documents. `data/press_releases/` and `data/circulars/` are gitignored.
- **Index methodology changes from anonymous sources.** Cite the upstream NSE document.

---

## Open a PR

1. Branch off `main`. Name your branch `fix/<short-description>` or `feat/<short-description>`.
2. Run `pytest tests/` — must be green.
3. Run `python -m index_history.code.validate` if you touched index data — paste the relevant section of the validation report into the PR description.
4. Include the NSE source URL (or Wayback link) for any factual change in the PR body.

---

## Asking for new tasks / changes you can't implement yourself

Open an Issue on GitHub describing:
- What's wrong / what's missing (be specific — "ABBOTINDIA's exclusion event isn't captured" beats "data is wrong").
- The upstream NSE source (URL / circular number / PR date).
- The expected vs actual output, ideally with a `pit_cli` query or a 3-line pandas snippet.

Issues that block production use of the dataset get prioritized over feature requests.
