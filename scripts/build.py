#!/usr/bin/env python3
"""Embed data/clean/dashboard_data.json (+ the data dictionary) into scripts/dashboard_template.html
-> dashboard.html (single self-contained file; only Plotly + its base-map topojson load from cdn.plot.ly)."""
import csv, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
b = json.load(open(os.path.join(ROOT, "data", "clean", "dashboard_data.json")))
b["dictionary"] = list(csv.DictReader(open(os.path.join(ROOT, "data", "data_dictionary.csv"), encoding="utf-8")))
payload = json.dumps(b, separators=(",", ":"), default=str).replace("</", "<\\/")
tpl = open(os.path.join(ROOT, "scripts", "dashboard_template.html"), encoding="utf-8").read()
assert "/*__DATA__*/" in tpl
out = os.path.join(ROOT, "dashboard.html")
open(out, "w", encoding="utf-8").write(tpl.replace("/*__DATA__*/", payload))
print(f"wrote {out} ({os.path.getsize(out)/1e6:.2f} MB)")
