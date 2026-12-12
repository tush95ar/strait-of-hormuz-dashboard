# Strait of Hormuz: crisis analytics dashboard

A multi-page interactive dashboard built from data scraped from **https://straits.live/data** and everything it links to, crawled 2026-12-01.

**Live dashboard:** https://tush95ar.github.io/strait-of-hormuz-dashboard/ · **Walkthrough deck:** [Strait_of_Hormuz_Dashboard_Walkthrough.pdf](Strait_of_Hormuz_Dashboard_Walkthrough.pdf)

## Run it
Open the live link above, or download **`dashboard.html`** and open it in any modern browser. It is a single file with all data embedded, so no server or build step is needed. Plotly and its base-map outline load from `cdn.plot.ly`, so the first open needs an internet connection.

Pages:
- Executive Overview
- Transits & Chokepoints
- Vessels & AIS Presence
- Oil & Markets
- Risk Index & Insurance
- Incidents & Diplomacy
- Countries & Ports
- Cross-Analysis
- Geospatial Map
- Data Explorer
- Sources & Methodology

How the interactivity works:
- **Global filters** apply on every page and persist across page switches and reloads (localStorage). They cover date range, vessel type, event type, severity, chokepoint and country (country matches importer profile, port country or vessel flag).
- **Cross-filtering:**
  - Dragging to zoom on any timeline sets the global date range.
  - Clicking a vessel type, event type, severity, chokepoint, flag or port isolates it everywhere; clicking it again restores the full selection.
  - Clicking a month zooms to that month.
- **Drill-down:**
  - Clicking an events bar opens that day's headlines, grouped by story, along with that day's brief.
  - Clicking a heatmap cell loads that pair into the dual-axis chart and the scatter.
  - Clicking a KPI card opens its page.
- **Accessibility:** light and dark themes (◐), keyboard-navigable tabs (←/→), a colour-blind-validated palette, and every chart's data available as a table with CSV export in the Data Explorer.

## Re-scrape and refresh
```bash
sh refresh.sh
```
This takes about 10 minutes at ~1 request/second. `sh refresh.sh --no-html` refreshes only the data endpoints and the GitHub mirror (about 1 minute). Requirements are Python 3.8+ (standard library only) and git. The pipeline is:

| Step | Script | Output |
|---|---|---|
| Crawl (robots.txt-aware, retries/backoff) | `scripts/crawl.py` | `data/raw/` (api/, pages/, crawl_manifest.csv, pages_index.csv, link_graph.csv, external_links.csv) |
| Mirror history | in `refresh.sh` | `data/raw/github/` (every committed status.csv and events.csv) |
| Page extraction | `scripts/html_extract.py` | vessel positions, port particulars, country profiles, event pages |
| Clean and model | `scripts/clean.py` | `data/clean/*.csv`, `dq_findings.json`, `dashboard_data.json` |
| Dictionary | `scripts/dictionary.py` | `data/data_dictionary.csv` (fails if any column is undocumented) |
| Build | `scripts/build.py` | `dashboard.html` |
| Build shareable page | `scripts/build_publish.py` | `publish/index.html` + `publish/data.json` (published at https://claude.ai/artifact/977gwyLZJq11MrkMq2ERuH; Plotly from jsDelivr, CSV export copies to the clipboard instead of downloading) |
| Reconcile | `scripts/qa_reconcile.py` | `data/qa_reconciliation.md` (non-zero exit on any unexplained mismatch) |

## Live mode
On the GitHub Pages site the dashboard is live while it is open:
- **Live figures.** It fetches straits.live’s free `/status` bundle when the page loads and every 5 minutes while the tab is visible (the site documents this API as CORS-open and keyless, with a 60-second cache). The Overview’s headline cards switch to the current values and are tagged **live**; trend lines and history still come from the daily build. A header badge shows **Live · updated HH:MM UTC**, or says the live feed is unavailable and the snapshot is shown instead.
- **Live Ships page.** An embedded live AIS map from [VesselFinder](https://www.vesselfinder.com) (its free “Embed map” service), centred on the Strait, beside straits.live’s live counts: ships moving and holding position, vessels by type, port congestion, the last 48 hours of hourly presence, the newest headlines and the site’s feed health. The map loads from vesselfinder.com only when this page is opened, and VesselFinder receives the page’s address, as with its standard embed code. VesselFinder and straits.live use different receiver networks, so their counts can differ.

The downloaded `dashboard.html` behaves the same when opened from a web server; opened as a local file it shows the snapshot. The claude.ai copy (`publish/`) cannot reach other sites, so it shows the snapshot and links to the live map instead.

## Automatic daily refresh
The live site updates itself every day. [`.github/workflows/refresh.yml`](.github/workflows/refresh.yml) runs at 16:30 UTC, about two hours after straits.live updates its data mirror, and can also be started from the **Actions** tab (**Daily data refresh → Run workflow**). Each run:

1. runs `sh refresh.sh --auto` ([`scripts/auto_refresh.py`](scripts/auto_refresh.py)), then the usual clean, build and reconcile steps;
2. commits the refreshed source data (`data/raw`, `data/clean/*.csv`, the reports), so the history keeps growing;
3. publishes the rebuilt dashboard to GitHub Pages.

If any reconciliation check fails, the run stops before step 2: nothing is committed or published, the site keeps its last good build, and GitHub emails the repo owner.

**What an automated run can refresh.** An unattended job is an ordinary crawler, so it identifies itself as `strait-of-hormuz-dashboard-refresh/1.0` and follows the robots.txt rules for generic crawlers, which close `/data/`, `/api/` and `/status`. It reads:
- straits.live's official data mirror ([jasonhjohnson/strait-of-hormuz-data](https://github.com/jasonhjohnson/strait-of-hormuz-data)): transits, oil, Hormuz Index, events, the status snapshot and its history, and the full `/status` bundle. Carriers, pipelines, insurance, trade impact, JWC, SPR, the Tehran rate, AIS-dark and sanctioned counts are rebuilt from that bundle; the newest chokepoint day and daily brief are appended to the stored history;
- crawler-allowed pages: `/live` (vessel positions), `/ports/*`, `/regions/*`, `/strait-of-hormuz`.

Feeds that exist only behind closed endpoints are **carried forward** with their date: hourly AIS presence and AIS by type, port AIS counts, vessel counts by type, US gas by state and Cushing stocks. The dashboard says so in an Overview alert and in the **Data freshness** table on the Sources page, and `data/raw/refresh_status.json` records every input. A person can still run the full `sh refresh.sh` to refresh everything.

**One-time setup:** the workflow publishes Pages itself, so set **Settings → Pages → Build and deployment → Source** to **GitHub Actions**. Daily runs commit only the text sources; the built `dashboard.html` in the repo is updated by manual refreshes, and the live site always has the latest build.

## Data model
Tables are prefixed `fact_*` (time series), `snap_*` (snapshot at scrape) and `dim_*` (dimensions). They join on these shared dimensions:
- **date**: `dim_date` (UTC day, crisis day, phase);
- **vessel_type**: `dim_vessel_type`, hierarchy total → tanker/cargo → container/dry bulk/general/Ro-Ro, plus military/other for AIS;
- **chokepoint**: `dim_chokepoint`;
- **country**: `dim_country_profiles`, `dim_port_particulars.country`, and `snap_vessel_positions.flag_derived`;
- **port**: `port_id`, shared by `snap_ports` and `dim_port_particulars`.

The site doesn't publish route/direction or commodity breakdowns, so those dimensions are absent.

Other documentation:
- `data/data_dictionary.csv`: field, description, source URL and refresh cadence for all 319 fields.
- `data/data_quality_report.md`: coverage and issues.
- `FINDINGS.md`: eight data-backed insights, each with sources.

## Choices made
- **robots.txt:** the site disallows `/data/` and most of `/api/` for generic crawlers and ClaudeBot, but explicitly allows `/data/`, `/api/v1/`, `/api/index` and `/openapi.json` for **Claude-User** (user-initiated fetches). The crawler identifies as Claude-User and obeys that group. `/embed/*`, the RSS feeds and other `/api/*` paths were skipped (4 URLs, logged in the manifest).
- **Paywall:** `/api/premium/*` is paid per request (x402, USDC). Those 12 endpoints were **not fetched**; they are listed in the manifest as paywalled. This means no per-vessel sanctions dossiers, flag rollup, bunker prices, risk-premium nowcast, or history longer than the free windows.
- **Translations:** the `/ko/` and `/ja/` subtrees are translated duplicates and were not crawled; only the language landing pages were fetched.
- **Longer history:** the free API keeps short windows, and the status file is a single row. Daily history was rebuilt from the site's own GitHub mirror, which commits the files daily: 161 status snapshots and 162 events snapshots. That mirror is linked from /data as the official mirror.
- **Dual-axis chart:** dual-axis charts invite misreading, but one was requested for Cross-Analysis. Each axis is titled and coloured to match its series, and a one-click "index both to 100" alternative is provided.

## Known limitations
- PortWatch data lags about 9 days (newest day 2026-11-22) and publishes weekly. Chokepoint comparison history is 90 days, AIS hourly is 30 days, and Hormuz Index ticks are 7 days, all limited by the free tier.
- The events archive only starts densely in mid-June 2026. It counts headlines, not incidents; the story grouping is a heuristic. Events are not geolocated by the source (17 of 6,359 have coordinates).
- AIS counting-basis changes (20 Jul, 30 Jul, 26 Sep 2026) break the stranded/transiting series.
- The Tehran rate has an unexplained level break on 29 July. Insurance and trade-impact figures are hand-authored and stale per the source.
- Vessel positions are a single snapshot, so the map's time slider replays the daily strait state (transits, stranded vessels, headlines), not vessel movement.
- `flag_derived` decodes the MMSI MID prefix with an analyst-supplied ITU table. A MID is the flag the transponder was registered under, which can differ from the current flag. Since early December 2026 the `/live` page publishes anonymised vessel IDs instead of MMSIs, so snapshots from then on carry no flags (`id_anonymised` is true); the anonymisation is not reversed.
- Figures are as published by straits.live and its upstream sources (IMF PortWatch, EIA, AAA, Yahoo/ICE/NYMEX, Kalshi, Polymarket, Manifold, OFAC). Nothing has been independently verified. Licensing is per series (see /data): computed series are CC0, and transits are © IMF PortWatch, which should be cited.
