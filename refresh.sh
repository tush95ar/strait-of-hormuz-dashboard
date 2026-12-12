#!/bin/sh
# Refresh the data and rebuild everything. Stdlib Python 3.8+ and git.
# Usage: sh refresh.sh            full refresh, run by a person (~10 min, ~1 request/second): re-crawls the
#                                 site's data endpoints and pages, then rebuilds
#        sh refresh.sh --no-html  as above but keeps the previously crawled pages (~1 min)
#        sh refresh.sh --auto     unattended daily refresh (used by .github/workflows/refresh.yml): follows
#                                 robots.txt rules for generic crawlers, so it reads the site's official data
#                                 mirror plus crawler-allowed pages and carries the rest forward, labelled
set -eu
cd "$(dirname "$0")"

if [ "${1:-}" = "--auto" ]; then
  python3 -I scripts/auto_refresh.py
else
  if [ "${1:-}" = "--no-html" ]; then python3 -I scripts/crawl.py --skip-html; else python3 -I scripts/crawl.py --max-pages 1500; fi

  # GitHub mirror: current files + every committed version of status.csv / events.csv (daily history)
  R=jasonhjohnson/strait-of-hormuz-data; G=data/raw/github; TMP=$(mktemp -d)
  mkdir -p "$G/history/status" "$G/history/events"
  git clone -q "https://github.com/$R.git" "$TMP/repo"
  for f in README.md datapackage.json LICENSE data/events.csv data/hormuz-index-daily.csv data/status.csv data/status.json data/transits.csv data/oil.csv data/hormuz-index.csv; do
    cp "$TMP/repo/$f" "$G/$(echo "$f" | tr / _)"; done
  for name in status events; do
    git -C "$TMP/repo" log --format='%H %cI' -- "data/$name.csv" | while read -r h d; do
      git -C "$TMP/repo" show "$h:data/$name.csv" > "$G/history/$name/$(echo "$d" | tr ':' '-')_$(echo "$h" | cut -c1-8).csv" 2>/dev/null || true; done
  done
  rm -rf "$TMP"
  rm -f data/raw/refresh_status.json   # a full crawl refreshes every input, so no carried-forward labels
fi

python3 -I scripts/html_extract.py
python3 -I scripts/clean.py
python3 -I scripts/dictionary.py
python3 -I scripts/clean.py > /dev/null     # second pass so the bundle carries the event-page match + dictionary-ready tables
python3 -I scripts/build.py
python3 -I scripts/build_publish.py          # shareable variant in publish/ (index.html + data.json)
python3 -I scripts/qa_reconcile.py > /dev/null && echo "QA: all reconciliation checks pass (see data/qa_reconciliation.md)"
