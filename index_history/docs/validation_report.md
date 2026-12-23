# Validation Report — 2026-12-23T22:09:01

Indices: 41 (7 broad, 15 sector, 8 strategy, 11 thematic).
Source: index_history/data/index_membership_history.csv

=== Gate 1: snapshot match (2026-12-23) ===
  ✓ all 41 indices match their published snapshot
  Result: 0/41 mismatches

=== Gate 2: internal consistency ===
  ✓ all 22 subsumption invariants hold on every date a membership changes
  Result: 0/22 invariants failed

=== Gate 3: famous transitions ===
  [PASS] HDFC absent post-merger — HDFC on 2023-07-14: expected=False got=False
  [PASS] HDFCBANK still in Nifty 50 on merger day — HDFCBANK on 2023-07-14: expected=True got=True
  [PASS] SHRIRAMFIN added 2024-03-28 — SHRIRAMFIN on 2024-03-28: expected=True got=True
  [PASS] UPL excluded 2024-03-28 — UPL on 2024-03-28: expected=False got=False
  [PASS] BPCL was member on 2022-01-01 — BPCL on 2022-01-01: expected=True got=True
  [PASS] ETERNAL (was ZOMATO) joined Nifty 50 in Mar 2025 — ETERNAL on 2025-04-01: expected=True got=True
  [PASS] ETERNAL NOT in Nifty 50 pre-Mar 2025 — ETERNAL on 2024-12-31: expected=False got=False
  [PASS] INDIGO joined Nifty 50 on 2025-09-30 — INDIGO on 2025-10-01: expected=True got=True
  [PASS] MAXHEALTH joined Nifty 50 on 2025-09-30 — MAXHEALTH on 2025-10-01: expected=True got=True
  [PASS] HEROMOTOCO excluded from Nifty 50 on 2025-09-30 — HEROMOTOCO on 2025-10-01: expected=False got=False
  [PASS] INDUSINDBK excluded from Nifty 50 on 2025-09-30 — INDUSINDBK on 2025-10-01: expected=False got=False
  [PASS] ATGL (was ADANIGAS) member of Nifty 500 in 2021 — ATGL on 2021-06-01: expected=True got=True
  [PASS] LTM (was LTI→LTIM) member of Nifty 500 in 2022 — LTM on 2022-12-31: expected=True got=True
  [PASS] MINDTREE a member of its own until absorbed — MINDTREE on 2022-09-29: expected=True got=True
  [PASS] MINDTREE gone from 2022-09-30 — MINDTREE on 2022-09-30: expected=False got=False
  [PASS] LTM (was LTI) still in Nifty IT when MINDTREE leaves — LTM on 2022-09-30: expected=True got=True
  [PASS] ICICILIFE (was ICICIPRULI) member of Nifty 500 in 2018 — ICICILIFE on 2018-06-01: expected=True got=True
  [PASS] HEGAM (was HEG) member of Nifty 500 in 2019 — HEGAM on 2019-06-01: expected=True got=True
  [PASS] HEGAM still in Nifty 500 the day before the 2026-12-31 review — HEGAM on 2026-12-30: expected=True got=True
  [PASS] HEGAM out of Nifty 500 from 2026-12-31 — HEGAM on 2026-12-31: expected=False got=False
  [PASS] DHOOTTRANS not in Nifty 500 before 2026-12-31 — DHOOTTRANS on 2026-12-30: expected=False got=False
  [PASS] DHOOTTRANS in Nifty 500 from 2026-12-31 — DHOOTTRANS on 2026-12-31: expected=True got=True
  [PASS] HDFC merged into HDFCBANK — HDFC absent from Nifty Bank post-2023-07-13 — HDFC on 2023-07-14: expected=False got=False
  [PASS] HDFCBANK is in Nifty Bank today — HDFCBANK on 2026-12-23: expected=True got=True
  [PASS] ICICIBANK is in Nifty Bank today — ICICIBANK on 2026-12-23: expected=True got=True
  [PASS] TCS is in Nifty IT today — TCS on 2026-12-23: expected=True got=True
  [PASS] INFY is in Nifty IT today — INFY on 2026-12-23: expected=True got=True
  [PASS] LTM (was LTIM) is in Nifty IT today — LTM on 2026-12-23: expected=True got=True
  [PASS] HINDUNILVR is in Nifty FMCG today — HINDUNILVR on 2026-12-23: expected=True got=True
  [PASS] ITC is in Nifty FMCG today — ITC on 2026-12-23: expected=True got=True
  [PASS] SUNPHARMA is in Nifty Pharma today — SUNPHARMA on 2026-12-23: expected=True got=True
  [PASS] CIPLA is in Nifty Pharma today — CIPLA on 2026-12-23: expected=True got=True
  [PASS] MARUTI is in Nifty Auto today — MARUTI on 2026-12-23: expected=True got=True
  [PASS] M&M is in Nifty Auto today — M&M on 2026-12-23: expected=True got=True
  [PASS] ONGC is in Nifty CPSE today — ONGC on 2026-12-23: expected=True got=True
  [PASS] GAIL leaves Nifty CPSE 2018-10-26 (a scanned release) — GAIL on 2018-10-25: expected=True got=True
  [PASS] NTPC joins Nifty CPSE 2018-10-26 — NTPC on 2018-10-25: expected=False got=False
  [PASS] NTPC in Nifty CPSE from 2018-10-26 — NTPC on 2018-10-26: expected=True got=True
  [PASS] GAYAPROJ still in Nifty 500: March 2020 was deferred — GAYAPROJ on 2020-06-25: expected=True got=True
  [PASS] FLUOROCHEM in Nifty Smallcap 250 only from June 2020 — FLUOROCHEM on 2020-06-25: expected=False got=False
  [PASS] FLUOROCHEM in Nifty Smallcap 250 from 2020-06-26 — FLUOROCHEM on 2020-06-26: expected=True got=True
  [PASS] TATASTEEL in Nifty Alpha 50 from 2016-10-24, not 11-15 — TATASTEEL on 2016-10-24: expected=True got=True
  [PASS] COALINDIA is in Nifty CPSE today — COALINDIA on 2026-12-23: expected=True got=True
  [PASS] HINDUNILVR is in Nifty MNC today — HINDUNILVR on 2026-12-23: expected=True got=True
  [PASS] HDFCBANK is in Nifty Services today — HDFCBANK on 2026-12-23: expected=True got=True
  Result: 0/45 failures

=== Gate 4: daily cardinality ===
  Not checked, NSE sets no size: Nifty CPSE, Nifty Infrastructure, Nifty India Manufacturing, Nifty India Defence, Nifty India Corporate Group - Tata 25% Cap, Nifty India Select 5 Corporate Groups (MAATR)
  Where the expected size comes from: 917 dates from an NSE document or the index's definition; 5 from an NSE list gate 8 also uses; 6 worked out from the releases that build the history (a consistency check, not independent)
  Result: 0/928 cardinality failures

=== Gate 6: known tickers ===
  Result: 0/6994 rows with a symbol that is not a ticker

=== Gate 7: guessed dates ===
  Result: 0 not allowed, of 0 guessed dates

=== Gate 8: independent NSE lists ===
  249 of 277 equal ours exactly: constituent lists NSE published at the time, as archived
  274 of 294 equal ours exactly: NSE's month-end constituent files for Nifty 50 and Next 50
  41 of 41 equal ours exactly: today's lists. NOT independent: the build starts from them
  Result: 0/612 unexplained

=== Gate 9: release dates ===
  Result: 0/15 releases with more than one date and a wrong or unread one

=== Gate 10: listed before joining ===
  Known: 18 Nifty Microcap 250 rows start before the stock traded on NSE (do not use that index before 2021-06-12)
  Result: 0/6994 rows start before the stock traded

=== Gate 5: Wayback archive cross-check ===
    41 archive-mirrored indices (up to 8 samples each)
  DRIFT  2022-05-04  Nifty 500                         +1 ours / +1 wb
  (indices with no Wayback CDX coverage: 35)
  Result: 1/13 cross-checks with non-zero drift

  Mean drift per index (lower = better; n = #snapshots checked):
    Nifty 50                          mean=  0.0  (n=5)
    Nifty Next 50                     mean=  0.0  (n=2)
    Nifty 100                         mean=  0.0  (n=1)
    Nifty Midcap 150                  mean=  0.0  (n=1)
    Nifty 500                         mean=  0.5  (n=4)

=== Summary ===
  Gate 1 snapshot match           : 0 / 41 failed
  Gate 2 internal consistency     : 0 / 22 failed
  Gate 3 famous transitions       : 0 / 45 failed
  Gate 4 daily cardinality        : 0 / 928 failed
  Gate 6 known tickers            : 0 / 6994 failed
  Gate 7 guessed dates            : 0 / 0 failed
  Gate 8 independent NSE lists    : 0 / 612 failed
  Gate 9 release dates            : 0 / 15 failed
  Gate 10 listed before joining   : 0 / 6994 failed
  Gate 5 Wayback (reported only)  : 1 / 13 failed
  PASS
