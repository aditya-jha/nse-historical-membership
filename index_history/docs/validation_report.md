# Validation Report — 2026-12-23T13:51:26

Indices: 41 (7 broad, 15 sector, 8 strategy, 11 thematic).
Source: index_history/data/index_membership_history.csv

=== Gate 1: snapshot match (today) ===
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
  [PASS] COALINDIA is in Nifty CPSE today — COALINDIA on 2026-12-23: expected=True got=True
  [PASS] HINDUNILVR is in Nifty MNC today — HINDUNILVR on 2026-12-23: expected=True got=True
  [PASS] HDFCBANK is in Nifty Services today — HDFCBANK on 2026-12-23: expected=True got=True
  Result: 0/34 failures

=== Gate 4: daily cardinality ===
  Not checked, NSE sets no size: Nifty CPSE, Nifty Infrastructure, Nifty India Manufacturing, Nifty India Defence, Nifty India Corporate Group - Tata 25% Cap, Nifty India Select 5 Corporate Groups (MAATR)
  Result: 0/922 cardinality failures

=== Gate 6: known tickers ===
  Result: 0/6970 rows with a symbol that is not a ticker

=== Gate 7: guessed dates ===
  Result: 0 not allowed, of 0 guessed dates

=== Gate 8: independent NSE lists ===
  289 of 318 lists equal ours exactly; 29 differ as explained
  Result: 0/318 unexplained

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
  Gate 1 snapshot match (today)   : 0 / 41 failed
  Gate 2 internal consistency     : 0 / 22 failed
  Gate 3 famous transitions       : 0 / 34 failed
  Gate 4 daily cardinality        : 0 / 922 failed
  Gate 6 known tickers            : 0 / 6970 failed
  Gate 7 guessed dates            : 0 / 0 failed
  Gate 8 independent NSE lists    : 0 / 318 failed
  Gate 5 Wayback (reported only)  : 1 / 13 failed
  PASS
