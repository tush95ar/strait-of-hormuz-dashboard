#!/usr/bin/env python3
"""Clean + model the raw straits.live scrape into tidy tables (data/clean/*.csv) and one
dashboard bundle (data/clean/dashboard_data.json). Stdlib only.

Rules followed: nothing is silently dropped or invented. Duplicates are removed only when exact
(same key), and every anomaly is flagged in a `dq_flag` column and tallied in dq_findings.json.
Derived/estimated fields are suffixed or listed as derived in the data dictionary.
"""
import csv, glob, json, os, re, statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, API, GH = (os.path.join(ROOT, "data", "raw"), os.path.join(ROOT, "data", "raw", "api"),
                os.path.join(ROOT, "data", "raw", "github"))
OUT = os.path.join(ROOT, "data", "clean")
os.makedirs(OUT, exist_ok=True)
SITE = "https://straits.live"
DQ = []          # list of dicts: table, check, n, detail


def dq(table, check, n, detail=""):
    DQ.append(dict(table=table, check=check, n=n, detail=detail))


def jload(name):
    return json.load(open(os.path.join(API, name), encoding="utf-8"))


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def num(v):
    if v is None or v == "" or v == "None":
        return None
    try:
        x = float(v)
        return int(x) if x.is_integer() and "." not in str(v) and "e" not in str(v).lower() else x
    except (TypeError, ValueError):
        return None


def boolv(v):
    if v in (True, "true", "True", "1", 1):
        return True
    if v in (False, "false", "False", "0", 0):
        return False
    return None


def iso_utc(s):
    """Normalise any ISO-ish timestamp (or ms epoch) to 'YYYY-MM-DDTHH:MM:SSZ' UTC."""
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)) or (isinstance(s, str) and s.isdigit()):
        return datetime.fromtimestamp(int(s) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    s = str(s).strip().replace("Z", "+00:00")
    if len(s) == 13 and s[10] == "T":          # '2026-10-29T20' hour buckets
        s += ":00:00+00:00"
    if len(s) == 10:
        return s                                 # pure date stays a date
    try:
        d = datetime.fromisoformat(re.sub(r"\.(\d{1,6})\d*", r".\1", s))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name, rows, cols=None):
    cols = cols or (list(rows[0].keys()) if rows else [])
    with open(os.path.join(OUT, name + ".csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    return rows


# ============================================================================================
# 1. Daily transits (IMF PortWatch, chokepoint6)                                 fact_transits_daily
# ============================================================================================
tr_raw = read_csv(os.path.join(API, "data_transits.csv.csv"))
seen, transits = set(), []
for r in tr_raw:
    if r["date"] in seen:
        dq("fact_transits_daily", "duplicate date removed", 1, r["date"]); continue
    seen.add(r["date"])
    nt, ntk, nc = num(r["n_total"]), num(r["n_tanker"]), num(r["n_cargo"])
    flag = []
    if None in (nt, ntk, nc):
        flag.append("missing_value")
    elif ntk + nc != nt:
        flag.append("tanker+cargo!=total")
    transits.append(dict(date=r["date"], n_total=nt, n_tanker=ntk, n_cargo=nc, dq_flag=";".join(flag)))
transits.sort(key=lambda r: r["date"])
# gap check
d0 = date.fromisoformat(transits[0]["date"]); d1 = date.fromisoformat(transits[-1]["date"])
missing_days = [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)
                if (d0 + timedelta(i)).isoformat() not in seen]
dq("fact_transits_daily", "missing calendar days", len(missing_days), ",".join(missing_days[:20]))
dq("fact_transits_daily", "tanker+cargo != total", sum("tanker+cargo" in r["dq_flag"] for r in transits))
# baseline reproduction: median of 2025-02-28 .. 2026-02-27 (documented on /data)
base_rows = [r["n_total"] for r in transits if "2025-02-28" <= r["date"] <= "2026-02-27"]
BASELINE = statistics.median(base_rows)
status_json = jload("status.json")
pub_baseline = status_json["transits"]["baseline"]
dq("fact_transits_daily", "reproduced pre-crisis baseline vs published", 0 if BASELINE == pub_baseline else 1,
   f"reproduced median={BASELINE} over {len(base_rows)} days; published transits.baseline={pub_baseline}")

# breakdown (container/dry bulk/...) only exists on the latest record
latest_tr = jload("api_v1_transits_history_1_limit_365.json")["latest"]
# api history cross-check
api_hist = {h["date"]: h for h in jload("api_v1_transits_history_1_limit_365.json")["history"]}
mism = [d for d, h in api_hist.items() if d in seen and
        next(r for r in transits if r["date"] == d)["n_total"] != h["nTotal"]]
dq("fact_transits_daily", "CSV vs /api/v1/transits history mismatches", len(mism), ",".join(mism[:10]))

vals = [r["n_total"] for r in transits]
for i, r in enumerate(transits):
    w = vals[max(0, i - 6): i + 1]
    r["ma7_derived"] = round(sum(w) / 7, 2) if len(w) == 7 else None
    r["pct_of_precrisis_baseline_derived"] = round(100 * r["n_total"] / BASELINE, 1)
    r["tanker_share_pct_derived"] = round(100 * r["n_tanker"] / r["n_total"], 1) if r["n_total"] else None
    r["period"] = ("pre-crisis baseline window" if r["date"] <= "2026-02-27" else "crisis")
    r["provisional"] = (date.fromisoformat(status_json["asOf"][:10]) - date.fromisoformat(r["date"])).days <= 3
    r["source_url"] = SITE + "/data/transits.csv"
write("fact_transits_daily", transits)

# ============================================================================================
# 2. Five-chokepoint comparison (90 days)                                     fact_chokepoint_daily
# ============================================================================================
cp = jload("api_v1_chokepoints_history_1.json")
choke_rows, dim_choke = [], []
for c in cp["chokepoints"]:
    dim_choke.append(dict(chokepoint_key=c["key"], chokepoint=c["label"],
                          precrisis_baseline_median=c["preCrisisBaselineMedian"],
                          trailing30_baseline_median=c["baselineMedian"],
                          baseline_note=("genuine pre-crisis" if c["key"] == "hormuz" else
                                         "window already carried diverted Red Sea traffic (per site note)")))
    for h in c["history"]:
        choke_rows.append(dict(date=h["date"], chokepoint_key=c["key"], n_total=h["nTotal"],
                               pct_of_precrisis_baseline_derived=round(100 * h["nTotal"] / c["preCrisisBaselineMedian"], 1)
                               if c["preCrisisBaselineMedian"] else None,
                               source_url=SITE + "/api/v1/chokepoints?history=1"))
hz = {r["date"]: r["n_total"] for r in choke_rows if r["chokepoint_key"] == "hormuz"}
mm = [d for d, v in hz.items() if d in seen and next(t for t in transits if t["date"] == d)["n_total"] != v]
dq("fact_chokepoint_daily", "Hormuz chokepoint history vs transits.csv mismatches", len(mm), ",".join(mm[:10]))
write("fact_chokepoint_daily", sorted(choke_rows, key=lambda r: (r["date"], r["chokepoint_key"])))
write("dim_chokepoint", dim_choke)

# ============================================================================================
# 3. Oil prices (hourly best-effort)                                               fact_oil_prices
# ============================================================================================
oil = {}
for r in read_csv(os.path.join(API, "data_oil.csv.csv")):
    ts = iso_utc(r["timestamp_iso"])
    oil[ts] = dict(timestamp_utc=ts, timestamp_raw=r["timestamp_iso"], brent_usd_bbl=num(r["brent_usd"]),
                   wti_usd_bbl=num(r["wti_usd"]), brent_symbol=r["brent_symbol"] or None,
                   wti_symbol=r["wti_symbol"] or None, origin="oil.csv")
api_oil = jload("api_v1_oil_limit_2000.json")["points"]
added = 0
for p in api_oil:
    ts = iso_utc(p["iso"])
    if ts not in oil:
        added += 1
        oil[ts] = dict(timestamp_utc=ts, timestamp_raw=p["iso"], brent_usd_bbl=p.get("brent"), wti_usd_bbl=p.get("wti"),
                       brent_symbol=p.get("brent_symbol"), wti_symbol=p.get("wti_symbol"), origin="/api/v1/oil")
dq("fact_oil_prices", "rows only in /api/v1/oil (not yet in cached CSV), appended", added)
oil_rows = sorted(oil.values(), key=lambda r: r["timestamp_utc"])
prev = None
for r in oil_rows:
    f = []
    if r["brent_usd_bbl"] is None or r["wti_usd_bbl"] is None:
        f.append("missing_price")
    if prev and r["brent_symbol"] and prev["brent_symbol"] and r["brent_symbol"] != prev["brent_symbol"]:
        f.append("brent_contract_roll")
    if prev and r["wti_symbol"] and prev["wti_symbol"] and r["wti_symbol"] != prev["wti_symbol"]:
        f.append("wti_contract_roll")
    if prev and r["brent_usd_bbl"] and prev["brent_usd_bbl"] and "brent_contract_roll" not in f:
        if abs(r["brent_usd_bbl"] / prev["brent_usd_bbl"] - 1) > 0.05:
            f.append("brent_jump_gt5pct")
    if r["timestamp_utc"] < "2026-07-30":
        f.append("pre_symbol_continuous_quote")
    r["date"] = r["timestamp_utc"][:10]
    r["dq_flag"] = ";".join(f)
    r["source_url"] = SITE + "/data/oil.csv"
    prev = r
for k in ("missing_price", "brent_contract_roll", "wti_contract_roll", "brent_jump_gt5pct"):
    dq("fact_oil_prices", k, sum(k in r["dq_flag"] for r in oil_rows))
gaps = []
for a, b in zip(oil_rows, oil_rows[1:]):
    ha = (datetime.fromisoformat(b["timestamp_utc"][:-1]) - datetime.fromisoformat(a["timestamp_utc"][:-1])).total_seconds() / 3600
    if ha > 72:
        gaps.append(f"{a['timestamp_utc'][:10]}→{b['timestamp_utc'][:10]} ({ha:.0f}h)")
dq("fact_oil_prices", "sampling gaps > 72h", len(gaps), "; ".join(gaps))
write("fact_oil_prices", oil_rows)
# daily rollup (derived)
by_day = defaultdict(list)
for r in oil_rows:
    if r["brent_usd_bbl"] is not None:
        by_day[r["date"]].append(r)
oil_daily = []
for d in sorted(by_day):
    L = by_day[d]
    oil_daily.append(dict(date=d, brent_close_usd_bbl=L[-1]["brent_usd_bbl"], wti_close_usd_bbl=L[-1]["wti_usd_bbl"],
                          brent_mean_usd_bbl=round(statistics.mean(x["brent_usd_bbl"] for x in L), 2),
                          brent_min=min(x["brent_usd_bbl"] for x in L), brent_max=max(x["brent_usd_bbl"] for x in L),
                          n_samples=len(L), contract_roll_in_day=any("roll" in x["dq_flag"] for x in L)))
write("fact_oil_daily_derived", oil_daily)

# ============================================================================================
# 4. Hormuz Index: daily OHLC (full) + 10-minute ticks (7d)
# ============================================================================================
idx_daily = []
for r in read_csv(os.path.join(API, "data_hormuz-index.csv_granularity_daily.csv")):
    row = {k: (num(v) if k not in ("date", "crisis_band", "forecast_band", "methodology_version") else v) for k, v in r.items()}
    row["methodology_changed_in_day"] = ">" in r["methodology_version"]
    row["source_url"] = SITE + "/data/hormuz-index.csv?granularity=daily"
    idx_daily.append(row)
dq("fact_index_daily", "days straddling a methodology change", sum(r["methodology_changed_in_day"] for r in idx_daily))
write("fact_index_daily", idx_daily)
idx10 = []
for r in read_csv(os.path.join(API, "data_hormuz-index.csv.csv")):
    idx10.append(dict(timestamp_utc=iso_utc(r["timestamp_iso"]), crisis_pressure=num(r["crisis_pressure"]),
                      crisis_band=r["crisis_band"], escalation_forecast=num(r["escalation_forecast"]),
                      forecast_band=r["forecast_band"], methodology_version=r["methodology_version"]))
write("fact_index_10min", idx10)
# current component breakdown
ix = jload("api_index_history_30d.json")
comp_rows = []
for name, blk in ix["indices"].items():
    for k, c in blk["components"].items():
        comp_rows.append(dict(index=name, component=k, raw=c.get("raw"), score=round(c["score"], 2) if c.get("score") is not None else None,
                              weight=round(c["weight"], 4), contribution=round(c["contribution"], 2), health=c.get("health"),
                              as_of_utc=iso_utc(c.get("asOf")), index_value=blk["value"], band=blk["band"],
                              confidence=blk.get("confidence")))
write("snap_index_components", comp_rows)

# ============================================================================================
# 5. Status snapshots → daily status history (GitHub mirror commit history + live)
# ============================================================================================
snaps = []
for f in sorted(glob.glob(os.path.join(GH, "history", "status", "*.csv"))) + [os.path.join(API, "data_status.csv.csv")]:
    rows = read_csv(f)
    if not rows:
        dq("fact_status_daily", "empty snapshot file", 1, os.path.basename(f)); continue
    r = rows[0]
    r["_file"] = os.path.relpath(f, RAW)
    snaps.append(r)
by_asof = {}
for r in snaps:
    by_asof.setdefault(r["as_of"], r)
dq("fact_status_daily", "duplicate snapshots (same as_of) removed", len(snaps) - len(by_asof))
snaps = sorted(by_asof.values(), key=lambda r: r["as_of"])
per_day = {}
for r in snaps:
    per_day[iso_utc(r["as_of"])[:10]] = r       # keep last snapshot per UTC day
dq("fact_status_daily", "intraday snapshots collapsed to last-of-day", len(snaps) - len(per_day))
STATUS_NUM = ["days_since_closure", "brent_usd", "wti_usd", "brent_change_24h_pct", "insurance_multiple",
              "transits_count", "transits_baseline", "transits_throughput_pct", "transits_ma7", "ships_transiting",
              "ships_anchored", "ships_stranded", "ships_stranded_offshore", "ais_dark_tankers", "ais_dark_baseline_7d",
              "ais_dark_vessels_tracked", "ais_dark_eligible_tankers", "ais_dark_expected", "sanctioned_in_window",
              "carriers_total", "carriers_rerouting", "carriers_hormuz_stopped", "carriers_hormuz_stopped_current",
              "tehran_toman_per_usd", "tehran_rial_delta_day_pct", "tehran_rial_delta_7d_pct", "events_recent_count",
              "events_recent_stories"]
STATUS_TXT = ["verdict_status", "verdict_short", "ais_status", "transits_asof_date", "ships_basis", "tehran_rate_basis",
              "brent_basis", "jwc_circular_date", "data_oil_source", "data_ships_source", "data_events_source"]
status_daily, closure_dates = [], Counter()
prev, last_basis, last_tb = None, [None], [None]
for d in sorted(per_day):
    r = per_day[d]
    row = dict(date=d, as_of_utc=iso_utc(r["as_of"]), as_of_raw=r["as_of"])
    for k in STATUS_NUM:
        row[k] = num(r.get(k))
    for k in STATUS_TXT:
        row[k] = r.get(k) or None
    row["insurance_figures_stale"] = boolv(r.get("insurance_figures_stale"))
    row["ships_stranded_offshore_coverage_thin"] = boolv(r.get("ships_stranded_offshore_coverage_thin"))
    if row["days_since_closure"] is not None:
        closure_dates[(date.fromisoformat(d) - timedelta(days=row["days_since_closure"])).isoformat()] += 1
    f = []
    if not row["ships_basis"]:
        f.append("ships_basis_missing")
    elif last_basis[0] and row["ships_basis"] != last_basis[0]:
        f.append("ships_basis_change")
    if row["ships_basis"]:
        last_basis[0] = row["ships_basis"]
    if row["tehran_rate_basis"] and last_tb[0] and row["tehran_rate_basis"] != last_tb[0]:
        f.append("tehran_basis_change")
    if row["tehran_rate_basis"]:
        last_tb[0] = row["tehran_rate_basis"]
    if prev and row["tehran_toman_per_usd"] and prev["tehran_toman_per_usd"]:
        chg = row["tehran_toman_per_usd"] / prev["tehran_toman_per_usd"] - 1
        if abs(chg) > 0.25:
            f.append(f"tehran_rate_step_{chg:+.0%}_suspected_unit_or_basis_break")
    if row["brent_basis"] == "eia-spot":
        f.append("brent_is_eia_spot")
    if row["insurance_multiple"] is None:
        f.append("insurance_missing_or_stale")
    row["dq_flag"] = ";".join(f)
    row["source_file"] = r["_file"]
    row["source_url"] = SITE + "/data/status.csv (daily mirror history: github.com/jasonhjohnson/strait-of-hormuz-data)"
    status_daily.append(row)
    prev = row
# isolated zeros in AIS-derived counts between non-trivial neighbours = collection glitch, not a reading.
# Kept in the clean CSV (flagged); nulled only in the dashboard bundle copy (see status_daily_dash below).
SUSPECT = ("ships_stranded", "ships_transiting", "ais_dark_tankers", "sanctioned_in_window")
for i in range(1, len(status_daily) - 1):
    r = status_daily[i]
    for k in SUSPECT:
        a, b = status_daily[i - 1][k], status_daily[i + 1][k]
        if r[k] == 0 and (a or 0) > 10 and (b or 0) > 10:
            r["dq_flag"] = ";".join(filter(None, [r["dq_flag"], f"suspect_zero_{k}"]))
dq("fact_status_daily", "isolated zero AIS counts flagged suspect (excluded from charts, kept in CSV)",
   sum(r["dq_flag"].count("suspect_zero") for r in status_daily),
   "; ".join(f"{r['date']}:{','.join(x[13:] for x in r['dq_flag'].split(';') if x.startswith('suspect_zero'))}" for r in status_daily if "suspect_zero" in r["dq_flag"]))
status_daily_dash = [{**r, **{k: None for k in SUSPECT if f"suspect_zero_{k}" in r["dq_flag"]}} for r in status_daily]
first_day = date.fromisoformat(status_daily[0]["date"]); last_day = date.fromisoformat(status_daily[-1]["date"])
miss = [(first_day + timedelta(i)).isoformat() for i in range((last_day - first_day).days + 1)
        if (first_day + timedelta(i)).isoformat() not in per_day]
dq("fact_status_daily", "calendar days with no snapshot", len(miss), ",".join(miss[:30]))
CLOSURE_DATE = closure_dates.most_common(1)[0][0]
dq("fact_status_daily", "implied closure date (as_of - days_since_closure), modal", 0,
   f"{CLOSURE_DATE}; distribution={dict(closure_dates)}")
for k in ("ships_basis_missing", "ships_basis_change", "tehran_basis_change", "tehran_rate_step", "brent_is_eia_spot", "insurance_missing_or_stale"):
    dq("fact_status_daily", k, sum(k in r["dq_flag"] for r in status_daily))
write("fact_status_daily", status_daily)

# ============================================================================================
# 6. Events archive: union of every mirrored events.csv snapshot + live CSV + live API
# ============================================================================================
events, ev_seen_files = {}, 0


def ev_key(ts, title, url):
    # key = normalised title + source url; the site sometimes re-timestamps the same headline between
    # snapshots, so the timestamp is NOT part of the key (earliest kept, alternates recorded).
    return (re.sub(r"\W+", " ", (title or "").lower()).strip(), url or "")


RETIMED = [0]


def add_event(rec, first_seen, origin):
    k = ev_key(rec["occurred_at_utc"], rec["title"], rec["source_url"])
    if k in events:
        e = events[k]
        e["n_snapshots_seen"] += 1
        if rec["occurred_at_utc"] and rec["occurred_at_utc"] != e["occurred_at_utc"]:
            alts = set(filter(None, (e.get("alt_occurred_at_utc") or "").split(";"))) | {rec["occurred_at_utc"], e["occurred_at_utc"]}
            e["occurred_at_utc"] = min(alts)
            alts.discard(e["occurred_at_utc"])
            e["alt_occurred_at_utc"] = ";".join(sorted(alts))
        return
    rec.update(first_seen_snapshot=first_seen, origin=origin, n_snapshots_seen=1, alt_occurred_at_utc=None)
    events[k] = rec


for f in sorted(glob.glob(os.path.join(GH, "history", "events", "*.csv"))):
    ev_seen_files += 1
    snap = os.path.basename(f)[:19]
    for r in read_csv(f):
        add_event(dict(occurred_at_utc=iso_utc(r["occurred_at_iso"]), occurred_at_raw=r["occurred_at_iso"], type=r["type"],
                       severity=r.get("severity") or None, title=r["title"], description=r.get("description") or None,
                       lat=num(r.get("lat")), lng=num(r.get("lng")), source_name=r.get("source_name") or None,
                       source_url=r.get("source_url") or None, event_id=None), snap, "github-mirror events.csv history")
for r in read_csv(os.path.join(API, "data_events.csv.csv")):
    add_event(dict(occurred_at_utc=iso_utc(r["occurred_at_iso"]), occurred_at_raw=r["occurred_at_iso"], type=r["type"],
                   severity=r.get("severity") or None, title=r["title"], description=r.get("description") or None,
                   lat=num(r.get("lat")), lng=num(r.get("lng")), source_name=r.get("source_name") or None,
                   source_url=r.get("source_url") or None, event_id=None), "live", "/data/events.csv")
for e in jload("api_v1_events_limit_200.json")["events"]:
    k = ev_key(iso_utc(e["occurredAt"]), e["title"], e["sourceUrl"])
    if k in events:
        events[k]["event_id"] = e["id"]; events[k]["n_snapshots_seen"] += 1
    else:
        add_event(dict(occurred_at_utc=iso_utc(e["occurredAt"]), occurred_at_raw=e["occurredAt"], type=e["type"],
                       severity=e.get("severity"), title=e["title"], description=e.get("description") or None,
                       lat=e.get("lat"), lng=e.get("lng"), source_name=e.get("sourceName"), source_url=e.get("sourceUrl"),
                       event_id=e["id"]), "live", "/api/v1/events")
ev_rows = sorted(events.values(), key=lambda r: r["occurred_at_utc"] or "")
# flag multi-outlet duplicates of one incident: same UTC day + type + >=60% title token overlap
tok = lambda t: set(w for w in re.findall(r"[a-z]+", (t or "").lower()) if len(w) > 3)
group_id = 0
for i, r in enumerate(ev_rows):
    r["date"] = (r["occurred_at_utc"] or "")[:10]
    if "story_group" in r:
        continue
    group_id += 1; r["story_group"] = group_id; ti = tok(r["title"])
    for s in ev_rows[i + 1: i + 80]:
        if "story_group" in s or s["type"] != r["type"] or (s["occurred_at_utc"] or "")[:10] != r["date"]:
            continue
        ts = tok(s["title"])
        if ti and ts and len(ti & ts) / min(len(ti), len(ts)) >= 0.6:
            s["story_group"] = group_id
grp = Counter(r["story_group"] for r in ev_rows)
for r in ev_rows:
    r["is_multi_outlet_story_derived"] = grp[r["story_group"]] > 1
    f = []
    if r["lat"] is None:
        f.append("not_geolocated")
    if not r["severity"]:
        f.append("no_severity")
    if not r["source_url"]:
        f.append("no_source_url")
    if r.get("alt_occurred_at_utc"):
        f.append("retimestamped_by_source")
    r["dq_flag"] = ";".join(f)
dq("fact_events", "mirror snapshots unioned", ev_seen_files)
dq("fact_events", "unique event rows after exact-key dedup", len(ev_rows))
dq("fact_events", "story groups (derived, same day+type+title overlap)", len(grp))
dq("fact_events", "rows not geolocated (lat/lng empty, as documented)", sum("not_geolocated" in r["dq_flag"] for r in ev_rows))
dq("fact_events", "rows without severity", sum("no_severity" in r["dq_flag"] for r in ev_rows))
dq("fact_events", "headlines re-timestamped between snapshots (earliest kept)", sum("retimestamped" in r["dq_flag"] for r in ev_rows))
write("fact_events", ev_rows, ["date", "occurred_at_utc", "occurred_at_raw", "type", "severity", "title", "description",
                               "source_name", "source_url", "lat", "lng", "event_id", "story_group",
                               "is_multi_outlet_story_derived", "alt_occurred_at_utc", "first_seen_snapshot", "n_snapshots_seen", "origin", "dq_flag"])

# ============================================================================================
# 7. Daily AI-assisted briefs (120 days)                                               fact_briefs
# ============================================================================================
briefs = []
for b in jload("api_v1_briefs_limit_120.json")["briefs"]:
    briefs.append(dict(date=b["date"], summary=b.get("summary"), bullets=" || ".join(b.get("bullets") or []),
                       brent_usd_bbl=b.get("brent"), brent_delta_pct=b.get("brentDeltaPct"),
                       transits_reported=b.get("transitsToday"), transits_asof_date=b.get("transitsAsOfDate"),
                       transits_age_days=b.get("transitsAgeDays"), generation=b.get("source"),
                       generated_at_utc=iso_utc(b.get("generatedAt")), source_url=SITE + "/api/v1/briefs?date=" + b["date"]))
briefs.sort(key=lambda r: r["date"])
write("fact_briefs", briefs)

# ============================================================================================
# 8. Hourly AIS presence (720h): stranded rollup ⨝ transiting-by-type            fact_ais_hourly
# ============================================================================================
st = {p["iso"]: p for p in jload("api_v1_stranded_limit_720.json")["points"]}
tt = {p["iso"]: p for p in jload("api_v1_transits-by-type_limit_720.json")["points"]}
ais = []
for k in sorted(set(st) | set(tt)):
    a, b = st.get(k, {}), tt.get(k, {})
    pop = b.get("populationByType") or {}
    f = []
    if a.get("spike") or b.get("spike"):
        f.append("spike_flagged_by_source")
    if not a:
        f.append("no_stranded_row")
    if not b:
        f.append("no_by_type_row")
    ais.append(dict(hour_utc=iso_utc(k), date=iso_utc(k)[:10], total_in_window=a.get("total"), anchored=a.get("anchored"),
                    stranded=a.get("stranded"), transiting=a.get("transit"), stale_fix=a.get("staleFix"),
                    gap_carryover=a.get("gapCarryover"), transiting_tanker=b.get("tanker"), transiting_cargo=b.get("cargo"),
                    transiting_military=b.get("military"), transiting_other=b.get("other"),
                    population_tanker=pop.get("tanker"), population_cargo=pop.get("cargo"),
                    population_military=pop.get("military"), population_other=pop.get("other"),
                    basis=a.get("basis") or b.get("basis"), dq_flag=";".join(f)))
h0 = datetime.fromisoformat(ais[0]["hour_utc"][:-1]); h1 = datetime.fromisoformat(ais[-1]["hour_utc"][:-1])
dq("fact_ais_hourly", "hours missing in 720h window", int((h1 - h0).total_seconds() // 3600 + 1) - len(ais))
dq("fact_ais_hourly", "hours flagged as spike by source", sum("spike" in r["dq_flag"] for r in ais))
write("fact_ais_hourly", ais)

# ============================================================================================
# 9. Snapshot (current-state) tables
# ============================================================================================
ports = jload("api_v1_ports.json")
port_rows = [dict(port_id=p["id"], port=p["name"], context=p.get("context"), lat=p["lat"], lng=p["lng"], total=p["total"],
                  anchored=p["anchored"], transit=p["transit"], tankers=p["tankers"], cargo=p["cargo"],
                  congestion=p.get("congestion"), stale_fix=p.get("staleFix"), degraded=p.get("degraded"),
                  as_of_utc=iso_utc(p["updatedAt"]), source_url=SITE + "/api/v1/ports") for p in ports["ports"]]
write("snap_ports", port_rows)
car = jload("api_v1_carriers.json")
write("snap_carriers", [dict(carrier=c["carrier"], rank=c["rank"], status=c["status"], hormuz_posture=c.get("hormuzPosture"),
                             since=iso_utc(c.get("since")), advisory_date=iso_utc(c.get("advisoryDate")),
                             surcharge_usd_per_teu=c.get("surchargeUsdPerTeu"), vessels_trapped=c.get("vesselsTrapped"),
                             notes=c.get("notes"), cited_source=c.get("sourceName"), cited_url=c.get("sourceUrl"),
                             authored_at=iso_utc(c.get("authoredAt")), source_url=SITE + "/api/v1/carriers")
                        for c in car["carriers"]])
pl = jload("api_v1_pipelines.json")
write("snap_pipelines", [dict(pipeline=p["name"], origin_country=p["originCountry"], terminus=p["terminus"],
                              capacity_bpd=p["capacityBpd"], utilization_pct=p.get("currentUtilizationPct"),
                              implied_flow_bpd_derived=(round(p["capacityBpd"] * p["currentUtilizationPct"] / 100)
                                                        if p.get("currentUtilizationPct") is not None else None),
                              utilization_as_of=p.get("utilizationAsOf"), status=p.get("status"), notes=p.get("notes"),
                              cited_source=p.get("sourceName"), cited_url=p.get("sourceUrl"),
                              source_url=SITE + "/api/v1/pipelines") for p in pl["pipelines"]])
mk = jload("api_v1_markets_limit_50.json")
write("snap_markets", [dict(venue=m["venue"], market_id=m["id"], title=m["title"], probability=m.get("probability"),
                            volume=m.get("volumeUsd"), volume_unit=m.get("volumeUnit"), liquidity_usd=m.get("liquidityUsd"),
                            price_source=m.get("priceSource"), close_at_utc=iso_utc(m.get("closeAt")),
                            excluded_from_index=m.get("excludedFromIndex"), stale=m.get("stale"),
                            market_url=m.get("sourceUrl"), source_url=SITE + "/api/v1/markets") for m in mk["markets"]])
gas = jload("api_v1_gas_states_1.json")
write("snap_gas_states", [dict(state_code=s["stateCode"], state=s["state"], avg_price_cents=s["avgPriceCents"],
                               avg_price_usd_gal=s["avgPriceUsd"], change_7d_cents=s.get("change7dCents"),
                               as_of_utc=iso_utc(s.get("updatedAt")), source_url=SITE + "/api/v1/gas?states=1")
                          for s in gas["states"]])
vs = jload("api_v1_vessels.json"); vf = jload("api_v1_vessels_flagged_1.json")
write("snap_vessels_by_type", [dict(vessel_type=t, live_ais_count=vs["byType"][t], sanctioned_count=vf["byType"].get(t),
                                    as_of_utc=iso_utc(vs["asOf"]), source_url=SITE + "/api/v1/vessels") for t in vs["byType"]])
dim_vtype = [dict(vessel_type=k, parent=p, used_in=u) for k, p, u in [
    ("total", "", "PortWatch"), ("tanker", "total", "PortWatch, AIS"), ("cargo", "total", "PortWatch, AIS"),
    ("container", "cargo", "PortWatch latest only"), ("dry_bulk", "cargo", "PortWatch latest only"),
    ("general_cargo", "cargo", "PortWatch latest only"), ("roro", "cargo", "PortWatch latest only"),
    ("military", "total", "AIS"), ("other", "total", "AIS")]]
write("dim_vessel_type", dim_vtype)
ag = jload("api_v1_ais-gaps.json"); sv = jload("api_v1_sanctioned-vessels.json"); ins = jload("api_v1_insurance.json")
jwc = jload("api_v1_jwc.json"); spr = jload("api_v1_spr.json")["spr"]; cush = jload("api_v1_cushing.json")["cushing"]
ir = jload("api_v1_iran-rate.json"); ti = jload("api_v1_trade-impact.json")
kpis = [  # (metric, value, unit, as_of, source endpoint, kind, note)
    ("verdict", status_json["verdict"]["status"], "", status_json["asOf"], "/status", "computed by site", status_json["verdict"]["short"]),
    ("days_since_closure", per_day[max(per_day)]["days_since_closure"], "days", status_json["asOf"], "/data/status.csv", "computed by site", ""),
    ("transits_latest", latest_tr["nTotal"], "vessels/day", latest_tr["date"], "/api/v1/transits", "IMF PortWatch", "newest PortWatch day"),
    ("transits_ma7", latest_tr["ma7"], "vessels/day", latest_tr["date"], "/api/v1/transits", "computed by site", ""),
    ("precrisis_baseline_median", pub_baseline, "vessels/day", "2026-02-27", "/status", "computed by site", "median 2025-02-28..2026-02-27"),
    ("brent", status_json["brent"], "USD/bbl", status_json["oilAsOf"], "/status", "market feed", "front-month futures"),
    ("wti", status_json["wti"], "USD/bbl", status_json["oilAsOf"], "/status", "market feed", "front-month futures"),
    ("crisis_pressure", ix["indices"]["crisisPressure"]["value"], "0-100", ix["asOf"], "/api/index", "computed by site", ix["indices"]["crisisPressure"]["band"]),
    ("escalation_forecast", ix["indices"]["escalationProbability"]["value"], "0-100", ix["asOf"], "/api/index", "computed by site", ix["indices"]["escalationProbability"]["band"]),
    ("ships_stranded", status_json["stranded"], "vessels", status_json["asOf"], "/status", "AIS-derived", "includes ships at berth"),
    ("ships_stranded_offshore", status_json["strandedOffshore"], "vessels", status_json["asOf"], "/status", "AIS-derived",
     "coverage thin" if status_json.get("strandedOffshoreCoverageThin") else ""),
    ("ships_transiting_ais", status_json["shipsTransiting"], "vessels", status_json["asOf"], "/status", "AIS-derived", "concurrent presence, not crossings"),
    ("ais_dark_tankers", ag["count"], "vessels", ag["asOf"], "/api/v1/ais-gaps", "AIS-derived", f"expected {ag['expectedDarkTankers']} at ambient rate; floor not count of evasions"),
    ("sanctioned_in_window", sv["count"], "vessels", sv["asOf"], "/api/v1/sanctioned-vessels", "OFAC SDN x AIS", ""),
    ("vessels_live_ais", vs["count"], "vessels", vs["asOf"], "/api/v1/vessels", "AIS", ""),
    ("insurance_multiple", ins["insurance"]["multiple"], "x peacetime", ins["insurance"]["authoredAt"], "/api/v1/insurance",
     "hand-authored estimate", "STALE (>14 days)" if ins.get("figuresStale") else ""),
    ("vlcc_premium_low", ins["insurance"]["vlccPremiumLow"], "USD/voyage", ins["insurance"]["authoredAt"], "/api/v1/insurance", "hand-authored estimate", ""),
    ("vlcc_premium_high", ins["insurance"]["vlccPremiumHigh"], "USD/voyage", ins["insurance"]["authoredAt"], "/api/v1/insurance", "hand-authored estimate", ""),
    ("jwc_circular", jwc["jwc"]["circularLabel"], "", jwc["jwc"]["circularDate"], "/api/v1/jwc", "Lloyd's JWC", "Arabian Gulf listed" if jwc["jwc"]["arabianGulfMentioned"] else ""),
    ("us_spr", spr["currentMbbl"], "million bbl", spr["asOfDate"], "/api/v1/spr", "EIA", f"4-week change {spr['change4wMbbl']}"),
    ("cushing_stocks", cush["currentMbbl"], "million bbl", cush["asOfDate"], "/api/v1/cushing", "EIA", f"4-week change {cush['change4wMbbl']}"),
    ("us_gas_avg", gas["nationalAvgUsd"], "USD/gal", gas["asOf"], "/api/v1/gas", "AAA via site (unweighted mean)", ""),
    ("tehran_usd_rate", ir["rate"]["sellToman"], "toman/USD (sell)", ir["rate"]["updatedAt"], "/api/v1/iran-rate", "open market", f"basis {ir['rate']['basis']}"),
    ("world_oil_at_risk", ti["tradeImpact"]["worldOilAtRiskPct"], "% of world oil", ti["tradeImpact"]["fieldAuthoredAt"]["worldOilAtRiskPct"], "/api/v1/trade-impact", "site estimate", "STALE" if ti.get("figuresStale") else ""),
    ("world_lng_at_risk", ti["tradeImpact"]["worldLngAtRiskPct"], "% of world LNG", ti["tradeImpact"]["fieldAuthoredAt"]["worldLngAtRiskPct"], "/api/v1/trade-impact", "site estimate", "STALE" if ti.get("figuresStale") else ""),
    ("daily_economic_cost", ti["tradeImpact"]["dailyEconomicCostUsd"], "USD/day", ti["tradeImpact"]["fieldAuthoredAt"]["dailyEconomicCostUsd"], "/api/v1/trade-impact", "site estimate", "STALE" if ti.get("figuresStale") else ""),
]
kpi_rows = [dict(metric=m, value=v, unit=u, as_of=iso_utc(a) if a and len(str(a)) > 10 else a, source_url=SITE + s,
                 provenance=k, note=n) for m, v, u, a, s, k, n in kpis]
write("snap_kpis", kpi_rows)
retired = [dict(feed=n, as_of=iso_utc(j["asOf"]), note=j["methodology"][:200]) for n, j in
           (("hormuz-snapshot", jload("api_v1_hormuz-snapshot.json")), ("cape-snapshot", jload("api_v1_cape-snapshot.json")))]
dq("snapshots", "retired feeds excluded from KPIs (site marks DO NOT READ AS CURRENT)", len(retired),
   "; ".join(f"{r['feed']} last {r['as_of']}" for r in retired))
dq("snapshots", "hand-authored figures flagged stale by source", sum(1 for x in (ins, ti) if x.get("figuresStale")),
   "insurance (authored 2026-10-07), trade-impact")

# ============================================================================================
# 9b. HTML-page extracts (written by scripts/html_extract.py) + event-page matching
# ============================================================================================
def opt_csv(name):
    p = os.path.join(OUT, name + ".csv")
    return read_csv(p) if os.path.exists(p) else []


vessels = opt_csv("snap_vessel_positions")
for v in vessels:
    for k in ("lat", "lng", "fix_age_min"):
        v[k] = num(v[k])
    v["flag_derived"] = v["flag_derived"] or None
port_part = opt_csv("dim_port_particulars")
for p in port_part:
    for k in ("lat", "lng", "distance_from_hormuz_km", "anchored_now", "transit_now"):
        p[k] = num(p[k])
countries = opt_csv("dim_country_profiles")
for c in countries:
    for k in ("oil_consumption_mbpd", "crude_imports_mbpd", "gulf_crude_share_pct", "hormuz_lng_dependency_pct", "reserve_days", "reserve_volume_mbbl"):
        c[k] = num(c[k])
strait_pt = json.load(open(os.path.join(OUT, "ref_strait_point.json"))) if os.path.exists(os.path.join(OUT, "ref_strait_point.json")) else None
dq("snap_vessel_positions", "vessel positions parsed from /live", len(vessels))
dq("snap_vessel_positions", "vessels with no decodable flag (MID not in table / invalid MMSI)", sum(1 for v in vessels if not v["flag_derived"]))
n_anon = sum(1 for v in vessels if v.get("id_anonymised") == "True")
dq("snap_vessel_positions", "vessel IDs anonymised by the source (no MMSI or name published; flags cannot be derived)", n_anon,
   "the /live page replaced MMSIs with opaque tokens; not reversed" if n_anon else "")
dq("snap_vessel_positions", "positions with stale fix (≥60 min)", sum(1 for v in vessels if (v["fix_age_min"] or 0) >= 60))
dq("dim_port_particulars", "ports without coordinates", sum(1 for p in port_part if p["lat"] is None))
ev_pages = opt_csv("fact_event_pages")
titles = {re.sub(r"\W+", " ", (r["title"] or "").lower()).strip() for r in ev_rows}
for e in ev_pages:
    e["matched_in_archive"] = re.sub(r"\W+", " ", (e["title"] or "").lower()).strip() in titles
if ev_pages:
    write("fact_event_pages", ev_pages)
    dq("fact_event_pages", "event pages whose headline is also in the events archive",
       sum(e["matched_in_archive"] for e in ev_pages), f"of {len(ev_pages)} pages")

# ============================================================================================
# 10. dim_date (shared dimension)
# ============================================================================================
all_dates = set(r["date"] for r in transits) | set(r["date"] for r in oil_daily) | set(r["date"] for r in idx_daily) \
    | set(r["date"] for r in status_daily) | set(r["date"] for r in ev_rows if r["date"]) | set(r["date"] for r in briefs) \
    | set(r["date"] for r in choke_rows)
dmin, dmax = min(all_dates), max(all_dates)
cd = date.fromisoformat(CLOSURE_DATE)
dim_date = []
for i in range((date.fromisoformat(dmax) - date.fromisoformat(dmin)).days + 1):
    d = date.fromisoformat(dmin) + timedelta(i)
    dim_date.append(dict(date=d.isoformat(), year=d.year, month=d.strftime("%Y-%m"), iso_week=f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}",
                         weekday=d.strftime("%a"), crisis_day=(d - cd).days if d >= cd else None,
                         phase=("pre-crisis baseline" if d <= date(2026, 2, 27) else ("pre-closure" if d < cd else "crisis"))))
write("dim_date", dim_date)

# ============================================================================================
# 11. Bundle for the dashboard
# ============================================================================================
pages_index = read_csv(os.path.join(RAW, "pages_index.csv")) if os.path.exists(os.path.join(RAW, "pages_index.csv")) else []
manifest = read_csv(os.path.join(RAW, "crawl_manifest.csv")) if os.path.exists(os.path.join(RAW, "crawl_manifest.csv")) else []
linkgraph = read_csv(os.path.join(RAW, "link_graph.csv")) if os.path.exists(os.path.join(RAW, "link_graph.csv")) else []
external = read_csv(os.path.join(RAW, "external_links.csv")) if os.path.exists(os.path.join(RAW, "external_links.csv")) else []
refresh = json.load(open(os.path.join(RAW, "refresh_status.json"))) if os.path.exists(os.path.join(RAW, "refresh_status.json")) else None
dictionary = read_csv(os.path.join(ROOT, "data", "data_dictionary.csv")) if os.path.exists(os.path.join(ROOT, "data", "data_dictionary.csv")) else []


def compact(rows, cols):
    return {"cols": cols, "rows": [[r.get(c) for c in cols] for r in rows]}


bundle = dict(
    generated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    scraped_at_utc=status_json["asOf"], closure_date=CLOSURE_DATE, baseline=BASELINE, published_baseline=pub_baseline,
    verdict=status_json["verdict"], narrative=status_json.get("narrative"),
    kpis=kpi_rows, latest_transits=latest_tr,
    transits=compact(transits, ["date", "n_total", "n_tanker", "n_cargo", "ma7_derived", "pct_of_precrisis_baseline_derived", "period", "provisional"]),
    chokepoints=compact(sorted(choke_rows, key=lambda r: r["date"]), ["date", "chokepoint_key", "n_total", "pct_of_precrisis_baseline_derived"]),
    dim_chokepoint=dim_choke,
    oil=compact(oil_rows, ["timestamp_utc", "brent_usd_bbl", "wti_usd_bbl", "brent_symbol", "wti_symbol", "dq_flag"]),
    oil_daily=compact(oil_daily, ["date", "brent_close_usd_bbl", "wti_close_usd_bbl", "brent_mean_usd_bbl", "brent_min", "brent_max", "n_samples", "contract_roll_in_day"]),
    index_daily=compact(idx_daily, ["date", "crisis_open", "crisis_close", "crisis_min", "crisis_max", "crisis_mean", "crisis_band",
                                    "forecast_open", "forecast_close", "forecast_min", "forecast_max", "forecast_mean", "forecast_band", "methodology_version"]),
    index_10min=compact(idx10, ["timestamp_utc", "crisis_pressure", "escalation_forecast", "crisis_band", "forecast_band"]),
    index_components=comp_rows,
    status_daily=compact(status_daily_dash, ["date"] + STATUS_NUM + ["verdict_status", "ships_basis", "tehran_rate_basis", "brent_basis", "dq_flag"]),
    events=compact(ev_rows, ["date", "occurred_at_utc", "type", "severity", "title", "source_name", "source_url", "story_group", "is_multi_outlet_story_derived"]),
    briefs=compact(briefs, ["date", "summary", "bullets", "brent_usd_bbl", "transits_reported", "transits_asof_date"]),
    ais_hourly=compact(ais, ["hour_utc", "total_in_window", "anchored", "stranded", "transiting", "stale_fix", "transiting_tanker",
                             "transiting_cargo", "transiting_military", "transiting_other", "population_tanker", "population_cargo",
                             "population_other", "dq_flag"]),
    ports=port_rows, carriers=read_csv(os.path.join(OUT, "snap_carriers.csv")), pipelines=read_csv(os.path.join(OUT, "snap_pipelines.csv")),
    markets=read_csv(os.path.join(OUT, "snap_markets.csv")), gas_states=read_csv(os.path.join(OUT, "snap_gas_states.csv")),
    vessels_by_type=read_csv(os.path.join(OUT, "snap_vessels_by_type.csv")), retired_feeds=retired,
    insurance=ins["insurance"], trade_impact=ti["tradeImpact"], ais_gaps={k: ag[k] for k in ("count", "baseline7d", "eligibleTankers", "ambientDarkRate", "expectedDarkTankers", "stratifiedZ")},
    vessels=vessels, port_particulars=port_part, countries=countries, strait_point=strait_pt,
    refresh=refresh,
    dq=DQ, manifest=manifest, pages=pages_index, linkgraph=linkgraph, external=external, dictionary=dictionary,
)
json.dump(bundle, open(os.path.join(OUT, "dashboard_data.json"), "w"), separators=(",", ":"), default=str)
json.dump(DQ, open(os.path.join(OUT, "dq_findings.json"), "w"), indent=1)
print(f"closure={CLOSURE_DATE} baseline={BASELINE} (published {pub_baseline}) transits={len(transits)} oil={len(oil_rows)} "
      f"status_days={len(status_daily)} events={len(ev_rows)} groups={len(grp)} briefs={len(briefs)} ais={len(ais)}")
for d in DQ:
    print(f"  DQ {d['table']}: {d['check']} = {d['n']} {d['detail'][:160]}")
