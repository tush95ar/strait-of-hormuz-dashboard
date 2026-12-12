#!/usr/bin/env python3
"""Unattended daily refresh of data/raw/ (used by the scheduled GitHub Actions job).

An unattended job is an ordinary crawler, so it identifies itself as one and obeys the generic
(`User-Agent: *`) group of straits.live/robots.txt, which blocks /data/, /api/ and /status. It therefore
takes its data from:
  1. the site's official GitHub data mirror (github.com/jasonhjohnson/strait-of-hormuz-data), which the
     site refreshes daily for re-use: transits, oil, Hormuz Index, events, the status snapshot and its
     history, and the full /status bundle;
  2. public pages robots.txt allows for any crawler: /live (vessel positions), /ports/*, /regions/*,
     /strait-of-hormuz.
Raw files the pipeline expects from /api/v1/* are rebuilt from the /status bundle where it carries the
same data. Feeds only available from blocked endpoints are carried forward unchanged and labelled with
their date. Every decision is written to data/raw/refresh_status.json and data/raw/auto_refresh_log.csv.

Usage: python3 -I scripts/auto_refresh.py        (stdlib only; needs git on PATH)
"""
import csv, glob, json, os, re, shutil, subprocess, sys, tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crawl  # noqa: E402  (reuses its polite fetch, robots parser and page parser)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
API, PAGES, GH = (os.path.join(RAW, d) for d in ("api", "pages", "github"))
SITE = "https://straits.live"
MIRROR = "jasonhjohnson/strait-of-hormuz-data"
UA = "strait-of-hormuz-dashboard-refresh/1.0 (+https://github.com/tush95ar/strait-of-hormuz-dashboard)"
crawl.UA = UA
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
LOG = []      # one row per input: file, mode, as_of, note


def log(file, mode, as_of="", note=""):
    LOG.append(dict(file=file, mode=mode, as_of=as_of or "", note=note))
    print(f"[{mode:16}] {file:48} {as_of or '':25} {note}", flush=True)


def jload(name):
    return json.load(open(os.path.join(API, name), encoding="utf-8"))


def jsave(name, obj):
    json.dump(obj, open(os.path.join(API, name), "w", encoding="utf-8"), separators=(",", ":"))


def as_of_of(obj):
    if isinstance(obj, dict):
        for k in ("asOf", "generatedAt", "updatedAt", "newestUpdatedAt"):
            if obj.get(k):
                return str(obj[k])
    return ""


def carry(name, why):
    p = os.path.join(API, name)
    log(name, "carried-forward", as_of_of(json.load(open(p))) if p.endswith(".json") and os.path.exists(p) else "", why)


# ---------------------------------------------------------------------------------------------
# 1. Official mirror: current files + every new committed version of status.csv / events.csv
# ---------------------------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="mirror-")
subprocess.run(["git", "clone", "--quiet", f"https://github.com/{MIRROR}.git", tmp + "/repo"], check=True)
repo = tmp + "/repo"
mirror_commit = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%cI"], capture_output=True, text=True, check=True).stdout.strip()
os.makedirs(os.path.join(GH, "history", "status"), exist_ok=True)
os.makedirs(os.path.join(GH, "history", "events"), exist_ok=True)
for f in ("README.md", "datapackage.json", "LICENSE", "data/events.csv", "data/hormuz-index-daily.csv", "data/status.csv",
          "data/status.json", "data/transits.csv", "data/oil.csv", "data/hormuz-index.csv", "data/hormuz-index.json", "data/transits.json"):
    if os.path.exists(os.path.join(repo, f)):
        shutil.copyfile(os.path.join(repo, f), os.path.join(GH, f.replace("/", "_")))
new_hist = 0
for name in ("status", "events"):
    out = subprocess.run(["git", "-C", repo, "log", "--format=%H %cI", "--", f"data/{name}.csv"], capture_output=True, text=True, check=True).stdout
    have = {os.path.basename(p)[-12:-4] for p in glob.glob(os.path.join(GH, "history", name, "*.csv"))}
    for line in out.splitlines():
        h, d = line.split()
        if h[:8] in have:
            continue
        blob = subprocess.run(["git", "-C", repo, "show", f"{h}:data/{name}.csv"], capture_output=True, check=True).stdout
        open(os.path.join(GH, "history", name, f"{d.replace(':', '-')}_{h[:8]}.csv"), "wb").write(blob)
        new_hist += 1
shutil.rmtree(tmp, ignore_errors=True)
log("github mirror", "mirror", mirror_commit, f"{new_hist} new history snapshots")

M = lambda f: os.path.join(GH, "data_" + f)
for src, dst in (("transits.csv", "data_transits.csv.csv"), ("oil.csv", "data_oil.csv.csv"), ("hormuz-index.csv", "data_hormuz-index.csv.csv"),
                 ("hormuz-index-daily.csv", "data_hormuz-index.csv_granularity_daily.csv"), ("status.csv", "data_status.csv.csv"),
                 ("events.csv", "data_events.csv.csv"), ("status.json", "status.json"), ("hormuz-index.json", "api_index_history_30d.json"),
                 ("transits.json", "api_v1_transits_history_1_limit_365.json")):
    shutil.copyfile(M(src), os.path.join(API, dst))
    log(dst, "mirror", mirror_commit, f"mirror data/{src}")

S = jload("status.json")
row = list(csv.DictReader(open(os.path.join(API, "data_status.csv.csv"), encoding="utf-8")))[0]
DH = S.get("dataHealth") or {}

# ---------------------------------------------------------------------------------------------
# 2. /api/v1 files rebuilt from the /status bundle (same objects the endpoints serve)
# ---------------------------------------------------------------------------------------------
def from_status(name, obj, as_of, note="rebuilt from /status bundle (mirror)"):
    jsave(name, obj)
    log(name, "status-bundle", as_of, note)


if S.get("carrierSuspensions"):
    from_status("api_v1_carriers.json", {"asOf": (DH.get("carriers") or {}).get("verifiedAt"), "carriers": S["carrierSuspensions"]},
                (DH.get("carriers") or {}).get("verifiedAt"))
else:
    carry("api_v1_carriers.json", "not in today's bundle")
if S.get("pipelineBypass"):
    from_status("api_v1_pipelines.json", {"asOf": S.get("asOf"), "pipelines": S["pipelineBypass"]}, S.get("asOf"))
else:
    carry("api_v1_pipelines.json", "not in today's bundle")
if S.get("insurance"):
    from_status("api_v1_insurance.json", {"asOf": S["insurance"].get("authoredAt"), "figuresStale": (DH.get("insurance") or {}).get("figuresStale"),
                                          "insurance": S["insurance"]}, S["insurance"].get("authoredAt"))
else:
    carry("api_v1_insurance.json", "not in today's bundle")
if S.get("tradeImpact"):
    from_status("api_v1_trade-impact.json", {"asOf": S["tradeImpact"].get("authoredAt"), "figuresStale": (DH.get("tradeImpact") or {}).get("figuresStale"),
                                             "tradeImpact": S["tradeImpact"]}, S["tradeImpact"].get("authoredAt"))
else:
    carry("api_v1_trade-impact.json", "not in today's bundle")
if S.get("jwc"):
    from_status("api_v1_jwc.json", {"asOf": S["jwc"].get("checkedAt"), "jwc": S["jwc"]}, S["jwc"].get("checkedAt"))
else:
    carry("api_v1_jwc.json", "not in today's bundle")
if S.get("spr"):
    old = jload("api_v1_spr.json")
    old["spr"].update(S["spr"]); old["asOf"] = S["spr"].get("asOfDate")
    from_status("api_v1_spr.json", old, S["spr"].get("asOfDate"), "latest SPR level from /status; source labels kept")
else:
    carry("api_v1_spr.json", "not in today's bundle")
if S.get("iranRate"):
    from_status("api_v1_iran-rate.json", {"asOf": S["iranRate"].get("updatedAt"), "rate": S["iranRate"]}, S["iranRate"].get("updatedAt"))
else:
    carry("api_v1_iran-rate.json", "not in today's bundle")
if S.get("predictionMarkets"):
    mk = S["predictionMarkets"]
    from_status("api_v1_markets_limit_50.json", {"asOf": S.get("asOf"), "count": len(mk), "markets": mk}, S.get("asOf"),
                f"top {len(mk)} contracts carried in /status (the full list is on a blocked endpoint)")
else:
    carry("api_v1_markets_limit_50.json", "not in today's bundle")
if S.get("events"):
    from_status("api_v1_events_limit_200.json", {"asOf": S.get("asOf"), "count": len(S["events"]), "events": S["events"]}, S.get("asOf"),
                "newest headlines in /status; the archive comes from the mirror's events.csv history")
# AIS-dark tankers: /status object, else the status.csv columns, else carry forward (feed outage)
ag = S.get("aisGaps")
if isinstance(ag, dict) and ag.get("count") is not None:
    from_status("api_v1_ais-gaps.json", {**ag, "asOf": (DH.get("aisGaps") or {}).get("verifiedAt") or S.get("asOf")}, (DH.get("aisGaps") or {}).get("verifiedAt"))
elif row.get("ais_dark_tankers"):
    f = lambda k: float(row[k]) if row.get(k) not in (None, "") else None
    from_status("api_v1_ais-gaps.json", {"asOf": row["as_of"], "count": int(f("ais_dark_tankers")), "baseline7d": f("ais_dark_baseline_7d"),
                                         "eligibleTankers": f("ais_dark_eligible_tankers"), "ambientDarkRate": f("ais_dark_ambient_rate"),
                                         "expectedDarkTankers": f("ais_dark_expected"), "stratifiedZ": None}, row["as_of"], "from status.csv columns")
else:
    carry("api_v1_ais-gaps.json", "site's AIS-gap feed is stale or empty today")
if row.get("sanctioned_in_window"):
    from_status("api_v1_sanctioned-vessels.json", {"asOf": row["as_of"], "count": int(float(row["sanctioned_in_window"]))}, row["as_of"], "from status.csv")
else:
    carry("api_v1_sanctioned-vessels.json", "site's AIS feed is stale or empty today")
# Oil: the API's recent points are the tail of the mirror's oil.csv
oil = list(csv.DictReader(open(M("oil.csv"), encoding="utf-8")))[-300:]
from_status("api_v1_oil_limit_2000.json",
            {"asOf": S.get("oilAsOf"), "latest": {"brent": S.get("brent"), "updatedAt": S.get("oilAsOf")},
             "points": [{"iso": r["timestamp_iso"], "brent": float(r["brent_usd"]) if r["brent_usd"] else None,
                         "wti": float(r["wti_usd"]) if r["wti_usd"] else None, "brent_symbol": r.get("brent_symbol") or None,
                         "wti_symbol": r.get("wti_symbol") or None} for r in oil]},
            S.get("oilAsOf"), "tail of mirror oil.csv")
# Chokepoints and briefs: merge the newest day into the stored history (so these series keep growing)
if S.get("chokepoints"):
    cp = jload("api_v1_chokepoints_history_1.json"); added = 0
    by = {c["key"]: c for c in cp["chokepoints"]}
    for c in S["chokepoints"]:
        if c["key"] not in by:
            continue
        o = by[c["key"]]
        o.update({k: c[k] for k in ("date", "nTotal", "preCrisisBaselineMedian", "baselineMedian") if k in c})
        dates = {h["date"] for h in o["history"]}
        if c.get("date") and c["date"] not in dates:
            o["history"].append({"date": c["date"], "nTotal": c["nTotal"]}); added += 1
        o["history"].sort(key=lambda h: h["date"])
    cp["asOf"] = max(c.get("date", "") for c in S["chokepoints"])
    from_status("api_v1_chokepoints_history_1.json", cp, cp["asOf"], f"{added} new chokepoint-days appended to stored history")
b = S.get("dailyBrief")
if isinstance(b, dict) and b.get("date"):
    br = jload("api_v1_briefs_limit_120.json")
    br["briefs"] = [x for x in br["briefs"] if x.get("date") != b["date"]] + [b]
    br["briefs"].sort(key=lambda x: x["date"], reverse=True); br["count"] = len(br["briefs"]); br["asOf"] = b.get("generatedAt")
    from_status("api_v1_briefs_limit_120.json", br, b.get("generatedAt"), f"brief for {b['date']} merged into stored archive")

for name, why in (("api_v1_stranded_limit_720.json", "hourly AIS presence: /api/v1/stranded is blocked for crawlers"),
                  ("api_v1_transits-by-type_limit_720.json", "hourly AIS by type: /api/v1/transits-by-type is blocked for crawlers"),
                  ("api_v1_ports.json", "port AIS counts: /api/v1/ports is blocked; port pages refresh particulars"),
                  ("api_v1_vessels.json", "vessel counts by type: /api/v1/vessels is blocked"),
                  ("api_v1_vessels_flagged_1.json", "sanctioned counts by type: /api/v1/vessels is blocked"),
                  ("api_v1_gas_states_1.json", "per-state gas prices: /api/v1/gas is blocked"),
                  ("api_v1_cushing.json", "Cushing stocks: /api/v1/cushing is blocked"),
                  ("api_v1_hormuz-snapshot.json", "retired feed"), ("api_v1_cape-snapshot.json", "retired feed")):
    carry(name, why)

# ---------------------------------------------------------------------------------------------
# 3. Public pages allowed for any crawler
# ---------------------------------------------------------------------------------------------
st, ct, body, _, err = crawl.fetch(SITE + "/robots.txt")
if st != 200:
    sys.exit(f"robots.txt fetch failed ({st} {err}); refusing to crawl without it")
open(os.path.join(RAW, "robots.txt"), "wb").write(body)
rules = crawl.parse_robots(body.decode("utf-8", "replace"), agent="strait-of-hormuz-dashboard-refresh")
paths = ["/live", "/strait-of-hormuz"] + [
    "/" + os.path.basename(p)[:-5].replace("_", "/", 1) for p in sorted(glob.glob(os.path.join(PAGES, "ports_*.html")) + glob.glob(os.path.join(PAGES, "regions_*.html")))]


def save_page(path):
    if not crawl.allowed(path, rules):
        log(path, "skipped", "", "disallowed by robots.txt for generic crawlers"); return
    st, ct, body, _, err = crawl.fetch(SITE + path)
    fn = crawl.fname_for(path)
    if st != 200 or "html" not in ct:
        log(path, "carried-forward", "", f"fetch failed ({st} {err or ''}); kept previous copy"); return
    text = body.decode("utf-8", "replace")
    if path == "/live" and '\\"positions\\":[' not in text and '"positions":[' not in text:
        log(path, "carried-forward", "", "page had no vessel positions today (AIS outage); kept previous copy"); return
    open(os.path.join(PAGES, fn + ".html"), "wb").write(body)
    pp = crawl.PageParser()
    pp.feed(text)
    ld = [s["text"] for s in pp.scripts if s["type"] == "application/ld+json"]
    if ld:
        open(os.path.join(PAGES, fn + ".jsonld.txt"), "w", encoding="utf-8").write("\n\n".join(ld))
    log(path, "page", NOW, "fetched")


for p in paths:
    save_page(p)

# ---------------------------------------------------------------------------------------------
# 4. Freshness record
# ---------------------------------------------------------------------------------------------
json.dump(dict(run_at_utc=NOW, user_agent=UA, robots_group="*", mirror_last_commit_utc=mirror_commit,
               site_status_as_of=S.get("asOf"), sources=LOG), open(os.path.join(RAW, "refresh_status.json"), "w"), indent=1)
logp = os.path.join(RAW, "auto_refresh_log.csv")
new = not os.path.exists(logp)
with open(logp, "a", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["run_at_utc", "file", "mode", "as_of", "note"])
    if new:
        w.writeheader()
    for r in LOG:
        w.writerow({"run_at_utc": NOW, **r})
print(f"done: {sum(r['mode'] != 'carried-forward' for r in LOG)} refreshed, {sum(r['mode'] == 'carried-forward' for r in LOG)} carried forward")
