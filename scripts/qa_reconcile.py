#!/usr/bin/env python3
"""Reconcile dashboard figures (data/clean/dashboard_data.json) against raw source figures (data/raw/...).
Writes data/qa_reconciliation.md. Exit code 1 if any check that is expected to match does not."""
import csv, json, os, re, statistics, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
A = lambda n: json.load(open(os.path.join(RAW, "api", n), encoding="utf-8"))
C = lambda p: list(csv.DictReader(open(os.path.join(RAW, p), encoding="utf-8")))
B = json.load(open(os.path.join(ROOT, "data", "clean", "dashboard_data.json")))
rows = lambda t: [dict(zip(B[t]["cols"], r)) for r in B[t]["rows"]]
K = {k["metric"]: k for k in B["kpis"]}
status, lt = A("status.json"), A("api_v1_transits_history_1_limit_365.json")["latest"]
results = []


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def check(area, what, dash, raw, expect_match=True, note=""):
    if raw is None or raw == "":
        results.append(dict(area=area, check=what, dashboard=dash, raw="(empty in source)", result="SKIPPED",
                            note="source value empty in this snapshot (e.g. a feed outage on the site)"))
        return
    ok =(str(dash) == str(raw)) if not isinstance(dash, float) and not isinstance(raw, float) else abs(float(dash) - float(raw)) < 1e-6
    results.append(dict(area=area, check=what, dashboard=dash, raw=raw,
                        result=("MATCH" if ok else ("MISMATCH" if expect_match else "EXPECTED DIFF")), note=note))


# transits
raw_tr = C("api/data_transits.csv.csv"); tr = rows("transits")
check("Transits", "row count (transits.csv)", len(tr), len(raw_tr))
check("Transits", "sum of n_total, all days", sum(r["n_total"] for r in tr), sum(int(r["n_total"]) for r in raw_tr))
check("Transits", "sum of n_tanker, all days", sum(T["n_tanker"] for T in rows("transits")), sum(int(r["n_tanker"]) for r in raw_tr))
check("Transits", "latest day count vs /status dailyTransits.nTotal", tr[-1]["n_total"], status["dailyTransits"]["nTotal"])
check("Transits", "latest date vs /status transits.asOfDate", tr[-1]["date"], status["transits"]["asOfDate"])
check("Transits", "pre-crisis baseline (median reproduced) vs /status transits.baseline", B["baseline"], status["transits"]["baseline"])
check("Transits", "7-day mean (derived) vs /api/v1/transits latest.ma7", tr[-1]["ma7_derived"], lt["ma7"])
check("Transits", "throughput % (derived, latest day) vs /status transits.throughputPct", round(tr[-1]["pct_of_precrisis_baseline_derived"]), status["transits"]["throughputPct"])
ch = rows("chokepoints")
hz = [r for r in ch if r["chokepoint_key"] == "hormuz"][-1]
check("Chokepoints", "Hormuz latest chokepoint count vs transits.csv same day", hz["n_total"], next(int(r["n_total"]) for r in raw_tr if r["date"] == hz["date"]))
check("Chokepoints", "rows (5 × 90 days)", len(ch), sum(len(c["history"]) for c in A("api_v1_chokepoints_history_1.json")["chokepoints"]))
# oil
raw_oil = C("api/data_oil.csv.csv"); oil = rows("oil")
check("Oil", "rows = oil.csv rows + newer /api/v1/oil points", len(oil), len(raw_oil) + next(d["n"] for d in B["dq"] if d["check"].startswith("rows only in /api/v1/oil")))
check("Oil", "Brent KPI vs /status brent", K["brent"]["value"], status["brent"])
check("Oil", "last Brent sample vs /api/v1/oil last point", oil[-1]["brent_usd_bbl"], A("api_v1_oil_limit_2000.json")["points"][-1]["brent"])
check("Oil", "Brent KPI vs last stored sample", K["brent"]["value"], oil[-1]["brent_usd_bbl"], expect_match=False,
      note="KPI is the live quote (/status, 60s cache); stored series lags by up to ~35 min")
# index
idx = rows("index_daily")
check("Hormuz Index", "daily rows vs hormuz-index.csv?granularity=daily", len(idx), len(C("api/data_hormuz-index.csv_granularity_daily.csv")))
check("Hormuz Index", "Crisis Pressure KPI vs /status", K["crisis_pressure"]["value"], status["hormuzIndex"]["crisisPressure"]["value"])
check("Hormuz Index", "Escalation Forecast KPI vs /status", K["escalation_forecast"]["value"], status["hormuzIndex"]["escalationProbability"]["value"])
comps = [c for c in B["index_components"] if c["index"] == "escalationProbability"]
check("Hormuz Index", "Σ component contributions vs reconciliation.rawComposite (Escalation)", round(sum(c["contribution"] for c in comps), 1),
      round(A("api_index_history_30d.json")["indices"]["escalationProbability"]["reconciliation"]["rawComposite"], 1))
# status history
sd = rows("status_daily"); live = C("api/data_status.csv.csv")[0]
check("Status", "last daily row: ships_stranded vs live status.csv", sd[-1]["ships_stranded"], num(live["ships_stranded"]))
check("Status", "last daily row: days_since_closure vs live status.csv", sd[-1]["days_since_closure"], num(live["days_since_closure"]))
check("Status", "stranded KPI (/status) vs status.csv snapshot", K["ships_stranded"]["value"], num(live["ships_stranded"]), expect_match=False,
      note="/status and /data/status.csv were fetched minutes apart; both are live counts")
# events
ev = rows("events")
titles = {(e["title"] or "").strip().lower() for e in ev}
live_ev = C("api/data_events.csv.csv")
check("Events", "live events.csv rows present in archive", sum((r["title"] or "").strip().lower() in titles for r in live_ev), len(live_ev))
api_ev = A("api_v1_events_limit_200.json")["events"]
check("Events", "live /api/v1/events rows present in archive", sum((e["title"] or "").strip().lower() in titles for e in api_ev), len(api_ev))
# AIS
ais = rows("ais_hourly"); st_raw = A("api_v1_stranded_limit_720.json")["points"]
check("AIS", "hourly rows vs /api/v1/stranded points", len(ais), len(st_raw))
check("AIS", "latest hourly stranded vs raw", ais[-1]["stranded"], st_raw[-1]["stranded"])
vs = B["vessels"]
# The /live page states its own counts in prose ("100 of 1174 moved ...; 776 sit anchored ..., and 287 more were last
# heard ...; 11 more were first seen ..."): read them from whichever copy of the page the positions came from.
live_html = open(os.path.join(RAW, "pages", "live.html"), encoding="utf-8").read().replace('\\"', '"')
grab = lambda pat: (lambda m: int(m.group(1)) if m else None)(re.search(pat, live_html))
moved, total = grab(r"(\d+) of \d+ moved"), grab(r"\d+ of (\d+) moved")
held = grab(r"(\d+)(?:<!-- -->|\",|,\")?\s*sit anchored")
stale, first = grab(r"and (\d+) more were last heard"), grab(r"(\d+) more were first seen")
# The page counts ships by how their status was measured (statusBasis), not by the map label: a first-fix ship is
# drawn as "transit" on some days and "anchored" on others, so compare on the basis.
basis = lambda *b: sum(v.get("status_basis") in b for v in vs)
check("AIS", "vessel positions vs /live page's own total", len(vs), total)
check("AIS", "measured moving positions vs page text ('N of M moved')", sum(v["status"] == "transit" and v.get("status_basis") == "measured" for v in vs), moved)
check("AIS", "measured holding positions vs page text ('sit anchored')", sum(v["status"] == "anchored" and v.get("status_basis") == "measured" for v in vs), held)
check("AIS", "stale-fix positions vs page text ('last heard over an hour ago')", basis("stale-fix"), stale)
check("AIS", "first-fix / gap positions vs page text ('first seen or back after a gap')", basis("first-fix", "gap-carryover"), first)
check("AIS", "transit positions vs /status shipsTransiting", sum(v["status"] == "transit" for v in vs), status.get("shipsTransiting"),
      expect_match=False, note="/live page and /status bundle are separate polls; equal only when fetched together")
check("AIS", "positions vs /api/v1/vessels count", len(vs), A("api_v1_vessels.json")["count"], expect_match=False,
      note="different polls (page render vs API call minutes later) and the API counts by 30-min activity window")
check("Ports", "Σ anchored across ports vs /api/v1/ports", sum(p["anchored"] for p in B["ports"]), sum(p["anchored"] for p in A("api_v1_ports.json")["ports"]))
# downstream
g = B["gas_states"]
check("Gas", "unweighted mean of 51 states vs site national average", round(statistics.mean(float(s["avg_price_usd_gal"]) for s in g), 2), A("api_v1_gas_states_1.json")["nationalAvgUsd"])
check("Markets", "contract rows vs /api/v1/markets count", len(B["markets"]), A("api_v1_markets_limit_50.json")["count"])
check("Briefs", "brief rows vs /api/v1/briefs count", len(B["briefs"]["rows"]), A("api_v1_briefs_limit_120.json")["count"])

bad = [r for r in results if r["result"] == "MISMATCH"]
md = ["# Reconciliation: dashboard vs raw source figures", "",
      f"Generated by `scripts/qa_reconcile.py`. {len(results)} checks: {sum(r['result']=='MATCH' for r in results)} match, "
      f"{sum(r['result']=='EXPECTED DIFF' for r in results)} expected differences (explained), "
      f"{sum(r['result']=='SKIPPED' for r in results)} skipped (source empty), {len(bad)} unexplained mismatches.", "",
      "| Area | Check | Dashboard | Raw | Result | Note |", "|---|---|---|---|---|---|"]
md += [f"| {r['area']} | {r['check']} | {r['dashboard']} | {r['raw']} | {r['result']} | {r['note']} |" for r in results]
fr = os.path.join(RAW, "refresh_status.json")
if os.path.exists(fr):   # automated run: say how fresh each input is
    from datetime import datetime, timezone
    R = json.load(open(fr))
    age = lambda t: (datetime.now(timezone.utc) - datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 86400 if t else None
    ma = age(R["mirror_last_commit_utc"])
    md += ["", "## Source freshness (automated refresh)", "",
           f"Run {R['run_at_utc']} as `{R['user_agent']}` (robots.txt group `{R['robots_group']}`). "
           f"Official mirror last updated {R['mirror_last_commit_utc']} ({ma:.1f} days before this run)"
           + (" **— older than 3 days: the site's mirror may have stopped updating.**" if ma and ma > 3 else "."), "",
           "| Input | How it was refreshed | As of | Note |", "|---|---|---|---|"]
    md += [f"| {s['file']} | {s['mode']} | {s['as_of']} | {s['note']} |" for s in R["sources"]]
open(os.path.join(ROOT, "data", "qa_reconciliation.md"), "w").write("\n".join(md) + "\n")
for r in results:
    print(f"{r['result']:14} {r['area']:13} {r['check'][:70]:70} dash={r['dashboard']} raw={r['raw']}")
sys.exit(1 if bad else 0)
