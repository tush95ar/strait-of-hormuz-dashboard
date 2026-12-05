# Findings: Strait of Hormuz, as scraped from straits.live (2026-12-01)

Every figure below comes from scraped data. The source page is cited per finding. Correlation is not causation, and the caveats are in `data/data_quality_report.md`.

1. **Commercial traffic through the strait has effectively stopped and has not recovered.**
   - The pre-crisis median was 85 transits/day (2025-02-28 → 2026-02-27, reproduced exactly from the file).
   - Since 1 March 2026 the mean has been 5.9/day (median 4). The best crisis day was 51.
   - The newest 7-day mean is 2.71/day, 3.2% of normal, as of 2026-11-22.
   - The drop was abrupt: 57 transits on 28 Feb, 20 on 1 Mar, 4 on 2 Mar, 0 on 4 Mar.
   - Monthly means peaked at 12.9/day in June, then fell to 2.9/day in November.
   - Source: [/data/transits.csv](https://straits.live/data/transits.csv) (IMF PortWatch), [/status](https://straits.live/status).

2. **Tankers have been hit harder than other shipping.**
   - Tankers were 56% of transits before the crisis (17,376 of 30,969) and 38% since closure (602 of 1,576).
   - The newest PortWatch day (2026-11-22) had 0 tankers out of 1 transit.
   - Source: [/data/transits.csv](https://straits.live/data/transits.csv), [/api/v1/transits](https://straits.live/api/v1/transits).

3. **The disruption is specific to Hormuz; the other chokepoints are near normal.**
   - Over the last 90 days of PortWatch data (25 Aug → 22 Nov), Hormuz averaged 4% of its 2025-26 median.
   - Malacca averaged 93%, the Cape of Good Hope 96%, Suez 109% and Bab el-Mandeb 79%.
   - The site notes that the non-Hormuz medians already include diverted Red Sea traffic, so they are not peacetime levels.
   - Source: [/api/v1/chokepoints?history=1](https://straits.live/api/v1/chokepoints).

4. **Oil prices have not tracked the closure monotonically.**
   - Brent fell from $110 (5 May) to a low of $71 (1 Jul) while the strait stayed shut.
   - It then climbed to a high of $117 (23 Oct) and was $91 at scrape time.
   - Monthly means: May $101, Jun–Jul $84, Oct $108, Nov $95.
   - With transits pinned near zero all period, transit counts carry almost no information about price: r ≈ 0 on the Cross-Analysis page.
   - Contract rolls (◆ on the chart) add steps that are not market moves.
   - Source: [/data/oil.csv](https://straits.live/data/oil.csv), [/api/v1/oil](https://straits.live/api/v1/oil).

5. **Composite risk has stayed "extreme" since tracking began, and markets price no quick reopening.**
   - Crisis Pressure has closed between 84 and 95 every day since 3 June (88 now).
   - The Escalation Forecast ranged 48–76 (55 now, "elevated").
   - Polymarket put 2.1% on "traffic returns to normal by December 31", 13.3% on a US announcement ending the blockade by December, and 42.5% by March 2027.
   - Kalshi's ladder on the PortWatch 7-day average exceeding 60 transits/day: 2% before 1 Jan 2027, 17% before 1 Jul 2027, 31% before 1 Jan 2028 and 62% before 1 Jan 2029.
   - In other words, the market does not price better-than-even odds of a return to about 70% of normal traffic until 2028–29.
   - Source: [/data/hormuz-index.csv?granularity=daily](https://straits.live/data/hormuz-index.csv?granularity=daily), [/api/v1/markets](https://straits.live/api/v1/markets).

6. **Incident reporting is now dominated by attacks on ships, and diplomacy has receded since September.**
   - Ship-incident headlines rose from 176 in June to 799 in November.
   - Negotiation headlines fell from 22.6% of the mix in September (26.5% in August) to about 9–10% in October and November.
   - November had 1,448 headlines but only 779 distinct stories (derived), so raw headline counts roughly double-count incidents.
   - Source: [/data/events.csv](https://straits.live/data/events.csv) plus 162 daily copies in the [GitHub mirror](https://github.com/jasonhjohnson/strait-of-hormuz-data), [/api/v1/events](https://straits.live/api/v1/events).

7. **Around 776 vessels are holding position in the Gulf window, but only 59 are waiting offshore. "Dark" tankers are not unusual.**
   - Most held vessels are at berth near working ports: Jebel Ali alone has 42 anchored.
   - The offshore count has fallen from 209 (8 Oct) to 59, although the site flags receiver coverage as thin.
   - 28 tankers are AIS-dark, against 35.1 expected at the ambient drop-out rate of non-tankers, so the excess is not statistically significant.
   - 18 sanctions-listed hulls were heard in the window.
   - Source: [/status](https://straits.live/status), [/live](https://straits.live/live), [/api/v1/ais-gaps](https://straits.live/api/v1/ais-gaps), [/api/v1/ports](https://straits.live/api/v1/ports).

8. **Among importers, India looks most exposed and Japan most buffered.**
   - Japan sources 88% of its crude from the Gulf but holds about 240 days of reserves.
   - South Korea: 72% Gulf share, 200 days of reserves.
   - India: 50% of crude and 45% of LNG via the Gulf/Hormuz, with only 74 days of cover.
   - China: 46% share, about 90 days.
   - The site values Gulf-linked imports at $472M/day for China and $215M/day for India at current Brent.
   - Bypass capacity is limited: Saudi Arabia's East-West Pipeline (7 mb/d) was reported at 83% utilisation (6 Oct). The ranking above is the analyst's reading; the figures are the site's.
   - Source: [/regions/japan](https://straits.live/regions/japan), [/regions/india](https://straits.live/regions/india), [/regions/south-korea](https://straits.live/regions/south-korea), [/regions/china](https://straits.live/regions/china), [/api/v1/pipelines](https://straits.live/api/v1/pipelines).
