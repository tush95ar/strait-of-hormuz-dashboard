# Data-quality report

Scrape of **straits.live**, 2026-12-01 ~03:45 UTC. Machine-readable findings: `data/clean/dq_findings.json`; reconciliation: `data/qa_reconciliation.md` (33 checks, 0 unexplained mismatches).

## Coverage

| Domain | Clean table | Coverage | Rows |
|---|---|---|---|
| Daily transits (IMF PortWatch) | fact_transits_daily | 2025-02-28 → 2026-11-22 (no missing days) | 633 |
| Five chokepoints | fact_chokepoint_daily | 2026-08-25 → 2026-11-22 (free tier gives 90 days) | 450 |
| Brent / WTI futures | fact_oil_prices | 2026-05-05 → 2026-12-01, best-effort hourly | 3,563 |
| Hormuz Index daily | fact_index_daily | 2026-06-03 → 2026-11-30 | 181 |
| Hormuz Index 10-min | fact_index_10min | last 7 days only | 1,008 |
| Status snapshot history | fact_status_daily | 2026-06-13 → 2026-12-01, 158 days (14 calendar days have no snapshot) | 158 |
| Events archive | fact_events | dense from mid-June 2026; a few curated rows back to Feb 2026 | 6,359 headlines / 4,164 stories |
| Daily briefs | fact_briefs | 2026-08-04 → 2026-12-01 | 120 |
| Hourly AIS presence | fact_ais_hourly | last 30 days (720 rows; 56 hourly gaps in the window) | 720 |
| Vessel positions | snap_vessel_positions | one snapshot (/live page) | 1,174 |
| Ports, countries, carriers, pipelines, markets, gas | snap_* / dim_* | snapshot at scrape | 8 / 9 / 9 / 3 / 43 / 51 |

## What reconciles exactly
- The pre-crisis baseline reproduced from transits.csv (median of 2025-02-28 → 2026-02-27, 365 days) = **85**, identical to the published `transits.baseline`.
- transits.csv, `/api/v1/transits` history and the Hormuz row of `/api/v1/chokepoints` agree on every overlapping day. The derived 7-day mean on the newest day (2.71) equals the published `ma7`.
- The sum of Escalation Forecast component contributions (54.7) equals the published `rawComposite`.
- Vessel positions on /live (1,174 = 100 moving + 1,074 anchored) match the page's own text: 776 holding, 287 stale fix, 11 first-fix or back after a gap.
- The unweighted mean of the 51 state gas prices ($3.55) equals the site's national figure.

## Issues found and how they were handled (nothing silently dropped)

| Issue | Handling |
|---|---|
| The same headline is re-timestamped by the source between snapshots (37 cases) | Dedup key is (normalised title, source URL). The earliest timestamp is kept; the others are listed in `alt_occurred_at_utc` |
| Several outlets report one incident | Not removed. A derived `story_group` (same day + type, ≥60% title-word overlap) is provided; the dashboard shows headlines and stories side by side |
| 6,342 of 6,359 events have no coordinates (documented by the source) | Flag `not_geolocated`; only the 17 geolocated events go on the map |
| 759 events have no severity | Shown as "unrated"; filterable |
| AIS counting basis changed (2026-07-20, 07-30, 09-26) | `ships_basis_change` flag (2 detectable in snapshots, 30 snapshots predate the field). Dashed markers on charts. Stranded series are not comparable across breaks |
| Isolated zero AIS counts between non-trivial neighbours (2026-06-22 stranded, 08-04 sanctioned, 09-11 dark) | Flag `suspect_zero_*`. Kept in the CSV, excluded from dashboard charts and correlations |
| Tehran USD rate: ~720–900k toman/USD in June–July, ~192k from 29 Jul; one-day 159k on 22 Jun | Flag `tehran_rate_step_*_suspected_unit_or_basis_break`. The cause cannot be determined from the data. Cross-analysis uses only rows from 2026-07-29 on; the Markets chart plots the two segments separately on a log axis |
| Oil: 9 Brent / 4 WTI contract rolls; 3 Brent moves >5% between samples; 11-day hole 2026-05-16 → 05-26 (rows removed by the source) | Flags `brent_contract_roll`, `brent_jump_gt5pct`; rolls marked ◆ on the chart; gap left as a gap |
| Oil rows before 2026-07-30 have no contract symbol (continuous quote) | Flag `pre_symbol_continuous_quote` |
| Hand-authored figures are stale per the source (insurance multiple authored 2026-10-07; trade-impact fields from 2026-05-05 to 09-14) | Labelled "estimate · stale" with authored dates; never mixed into time series |
| Retired feeds (`/api/v1/hormuz-snapshot`, `/api/v1/cape-snapshot`, last data 2026-08-28) | Raw only; excluded from KPIs |
| 31 Hormuz Index days straddle a methodology version change | Flag `methodology_changed_in_day`; ▲ markers on the chart |
| `ships_stopped` is always 0 and `carriers_suspended` is always 0 (by design, per source) | Not charted |
| Live KPI vs stored-series timing (e.g. Brent $91.62 live vs $91.21 last stored sample) | Reported as an expected difference |
| 64 of 1,174 vessels have no decodable flag (MMSI MID not in the analyst table, or invalid MMSI) | `flag_derived` left blank ("Unknown MID") |

## Derived and estimated fields
Every derived field ends in `_derived` or is marked DERIVED in `data/data_dictionary.csv`:
- daily oil rollups;
- % of baseline;
- tanker share;
- 7-day means;
- story groups;
- pipeline implied flow (capacity × reported utilisation);
- `flag_derived`, decoded from the MMSI MID prefix with an analyst-supplied ITU table, so it is not scraped.

Figures the site itself labels as estimates (insurance multiple, trade impact) carry the "estimate" tag in the dashboard.
