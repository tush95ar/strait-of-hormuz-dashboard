#!/usr/bin/env python3
"""Build the shareable (claude.ai Artifact) variant of the dashboard into publish/:
  publish/index.html  page without doctype/html/head/body (the viewer adds its own skeleton),
                      Plotly + base-map assets from cdn.jsdelivr.net (an allowed host), publish mode on
  publish/data.json   the dashboard bundle (+ data dictionary), fetched by relative URL
The local dashboard.html (scripts/build.py) is unchanged."""
import csv, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "publish")
os.makedirs(OUT, exist_ok=True)
b = json.load(open(os.path.join(ROOT, "data", "clean", "dashboard_data.json")))
b["dictionary"] = list(csv.DictReader(open(os.path.join(ROOT, "data", "data_dictionary.csv"), encoding="utf-8")))
json.dump(b, open(os.path.join(OUT, "data.json"), "w", encoding="utf-8"), separators=(",", ":"), default=str)

t = open(os.path.join(ROOT, "scripts", "dashboard_template.html"), encoding="utf-8").read()


def swap(old, new):
    global t
    assert t.count(old) == 1, f"expected exactly one occurrence of: {old[:60]!r}"
    t = t.replace(old, new)


swap('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n', "")
swap("<title>Strait of Hormuz: Crisis Analytics Dashboard (data: straits.live)</title>",
     '<title>Strait of Hormuz Crisis Analytics</title>\n<meta name="claude:viewport-fit-sides" content="cover">')
swap('<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" charset="utf-8"></script>',
     '<script src="https://cdn.jsdelivr.net/npm/plotly.js@2.35.2/dist/plotly.min.js" charset="utf-8"></script>\n'
     '<script src="https://cdn.jsdelivr.net/npm/plotly.js@2.35.2/dist/plotly-geo-assets.js" charset="utf-8"></script>')
swap("</head>\n<body>\n", "")
swap('<main id="main"></main>', '<main id="main"><p class="muted">Loading the data…</p></main>')
swap('<script id="data" type="application/json">/*__DATA__*/</script>\n<script>\n"use strict";\nconst B = JSON.parse(document.getElementById(\'data\').textContent);',
     '<script>window.__PUBLISHED = true;</script>\n<script>\n"use strict";\n'
     "fetch('data.json').then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(B => {")
swap("\n</script>\n</body>\n</html>",
     "\n}).catch(e => { document.getElementById('main').innerHTML = '<p>Could not load the dashboard data (' + String(e.message).replace(/</g,'&lt;') + '). Reload the page to try again.</p>'; });\n</script>\n")
# the viewer cannot download files: drop the local-only download branch (publish mode copies CSV to the clipboard)
import re
t, n = re.subn(r"const a = document\.createElement\('a'\);.*?announce\(`Exported \$\{r\.length\} rows`\);", "", t, flags=re.S)
assert n == 1, "download branch not found"
open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(t)
print("publish/index.html", os.path.getsize(os.path.join(OUT, "index.html")) // 1024, "KB;",
      "publish/data.json", round(os.path.getsize(os.path.join(OUT, "data.json")) / 1e6, 2), "MB")
