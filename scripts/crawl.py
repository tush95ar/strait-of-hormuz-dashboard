#!/usr/bin/env python3
"""Polite BFS crawler for straits.live.

- Identifies as Claude-User (user-initiated fetch) and obeys the Claude-User group in robots.txt.
- ~1 request/second, retries with exponential backoff on 429/5xx/network errors.
- Saves every response untouched to data/raw/, and writes data/raw/crawl_manifest.csv.

Usage:  python3 -I scripts/crawl.py [--max-pages N] [--skip-html]
Stdlib only (Python 3.8+).
"""
import csv, gzip, hashlib, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import deque
from datetime import datetime, timezone
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
BASE = "https://straits.live"
UA = "Claude-User (user-requested research fetch; respects robots.txt)"
DELAY = 1.1
MAX_PAGES = int(sys.argv[sys.argv.index("--max-pages") + 1]) if "--max-pages" in sys.argv else 1500
SKIP_HTML = "--skip-html" in sys.argv

# ---- Data endpoints (fetched first, with max free-tier parameters) -------------------------
DATA_ENDPOINTS = [
    "/data/transits.csv", "/data/hormuz-index.csv", "/data/hormuz-index.csv?granularity=daily",
    "/data/oil.csv", "/data/status.csv", "/data/events.csv",
    "/status", "/api/index?history=30d", "/api/index?history=7d",
    "/api/v1/transits?history=1&limit=365", "/api/v1/chokepoints?history=1",
    "/api/v1/hormuz-snapshot", "/api/v1/cape-snapshot", "/api/v1/ports",
    "/api/v1/stranded?limit=720", "/api/v1/transits-by-type?limit=720",
    "/api/v1/ais-gaps", "/api/v1/sanctioned-vessels", "/api/v1/vessels", "/api/v1/vessels?flagged=1",
    "/api/v1/insurance", "/api/v1/trade-impact", "/api/v1/jwc", "/api/v1/carriers",
    "/api/v1/pipelines", "/api/v1/iran-rate", "/api/v1/briefs?limit=120", "/api/v1/tick",
    "/api/v1/spr", "/api/v1/cushing", "/api/v1/events?limit=200",
    "/api/v1/oil?limit=2000", "/api/v1/markets?limit=50", "/api/v1/gas?states=1",
    "/openapi.json",
]
# Paid (x402 / USDC) endpoints: never fetched, logged as blocked.
PAYWALLED = ["/api/premium/snapshot", "/api/premium/vessels", "/api/premium/history/{feed}",
             "/api/premium/brief", "/api/premium/vessel/{imo}", "/api/premium/export",
             "/api/premium/hormuz/flags", "/api/premium/hormuz/risk-screen", "/api/premium/bunker",
             "/api/premium/risk-premium", "/api/premium/stream", "/api/premium/webhooks"]
SKIP_PREFIX = ("/_next/", "/js/", "/ko/", "/ja/")          # static assets + translated duplicates
SKIP_EXT = (".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff", ".woff2", ".webmanifest")


# ---- robots.txt (Claude-User group) --------------------------------------------------------
def parse_robots(text, agent="claude-user"):
    groups, cur, agents = {}, None, []
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if ":" not in line:
            continue
        k, v = [s.strip() for s in line.split(":", 1)]
        k = k.lower()
        if k == "user-agent":
            if cur is not None:
                agents, cur = [], None
            agents.append(v.lower())
        elif k in ("allow", "disallow"):
            if cur is None:
                cur = []
                for a in agents:
                    groups[a] = cur
            cur.append((k, v))
    return groups.get(agent) or groups.get("*") or []


def allowed(path, rules):
    best = ("allow", "")                         # longest match wins; allow wins ties
    for kind, pat in rules:
        if pat and path.startswith(pat):
            if len(pat) > len(best[1]) or (len(pat) == len(best[1]) and kind == "allow"):
                best = (kind, pat)
    return best[0] == "allow"


# ---- HTTP ----------------------------------------------------------------------------------
_last = [0.0]


def fetch(url, tries=4):
    for attempt in range(tries):
        wait = DELAY - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return r.status, r.headers.get("Content-Type", ""), body, r.geturl(), None
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                ra = e.headers.get("Retry-After")
                time.sleep(float(ra) if ra and ra.isdigit() else 2 ** (attempt + 1))
                continue
            return e.code, e.headers.get("Content-Type", ""), e.read() or b"", url, f"HTTP {e.code}"
        except Exception as e:  # network error
            if attempt < tries - 1:
                time.sleep(2 ** (attempt + 1))
                continue
            return 0, "", b"", url, repr(e)


def fname_for(path):
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", path.strip("/")) or "index"
    if len(safe) > 120:
        safe = safe[:100] + "_" + hashlib.md5(path.encode()).hexdigest()[:10]
    return safe


# ---- HTML parsing --------------------------------------------------------------------------
class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.tables, self.scripts = [], [], []
        self.title, self._in_title, self._tbl, self._row, self._cell = "", False, None, None, None
        self._script = None
        self.times = []

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "title":
            self._in_title = True
        elif tag == "table":
            self._tbl = []
        elif tag == "tr" and self._tbl is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "script" and a.get("type") in ("application/ld+json", "application/json"):
            self._script = [a.get("type"), a.get("id", "")]
            self._buf = []
        elif tag == "time" and a.get("datetime"):
            self.times.append(a["datetime"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._tbl is not None:
            if self._row:
                self._tbl.append(self._row)
            self._row = None
        elif tag == "table" and self._tbl is not None:
            if self._tbl:
                self.tables.append(self._tbl)
            self._tbl = None
        elif tag == "script" and self._script is not None:
            self.scripts.append({"type": self._script[0], "id": self._script[1], "text": "".join(self._buf)})
            self._script = None

    def handle_data(self, d):
        if self._in_title:
            self.title += d
        if self._cell is not None:
            self._cell.append(d)
        if self._script is not None:
            self._buf.append(d)


def norm_link(href, cur):
    href = html.unescape(href).strip()
    if href.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None, None
    u = urllib.parse.urljoin(cur, href)
    p = urllib.parse.urlparse(u)
    if p.netloc not in ("straits.live", "www.straits.live"):
        return None, u
    path = p.path.rstrip("/") or "/"
    return path + (("?" + p.query) if p.query else ""), None


# ---- main ----------------------------------------------------------------------------------
def main():
    os.makedirs(os.path.join(RAW, "pages"), exist_ok=True)
    os.makedirs(os.path.join(RAW, "api"), exist_ok=True)
    manifest, external, linkgraph, page_meta = [], {}, [], []
    now = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    st, ct, body, _, err = fetch(BASE + "/robots.txt")
    open(os.path.join(RAW, "robots.txt"), "wb").write(body)
    rules = parse_robots(body.decode("utf-8", "replace"))
    manifest.append(dict(url=BASE + "/robots.txt", status=st, content_type=ct, bytes=len(body), rows_extracted="",
                         kind="robots", file="robots.txt", fetched_at_utc=now(), note=err or ""))

    def record(path, kind, st, ct, body, err, rows, fn, note=""):
        manifest.append(dict(url=BASE + path, status=st, content_type=ct.split(";")[0], bytes=len(body),
                             rows_extracted=rows, kind=kind, file=fn, fetched_at_utc=now(), note=note or err or ""))

    # 1) data endpoints
    for path in DATA_ENDPOINTS:
        if not allowed(urllib.parse.urlparse(path).path, rules):
            record(path, "data", "", "", b"", None, "", "", "skipped: disallowed by robots.txt (Claude-User)")
            continue
        st, ct, body, _, err = fetch(BASE + path)
        ext = ".csv" if "csv" in ct or path.split("?")[0].endswith(".csv") else ".json"
        fn = os.path.join("api", fname_for(path) + ext)
        open(os.path.join(RAW, fn), "wb").write(body)
        rows = ""
        if st == 200 and ext == ".csv":
            rows = max(0, len(list(csv.reader(body.decode("utf-8", "replace").splitlines()))) - 1)
        elif st == 200:
            try:
                j = json.loads(body)
                lists = [len(v) for v in (j.values() if isinstance(j, dict) else []) if isinstance(v, list)]
                rows = max(lists) if lists else 1
            except Exception:
                rows = ""
        record(path, "data", st, ct, body, err, rows, fn)
        print(f"[data] {st} {path} rows={rows}", flush=True)
    for p in PAYWALLED:
        record(p, "data", "", "", b"", None, "", "", "not fetched: paid x402/USDC endpoint (paywall)")

    # 2) BFS HTML crawl
    if not SKIP_HTML:
        st, ct, sm, _, err = fetch(BASE + "/sitemap.xml")
        open(os.path.join(RAW, "sitemap.xml"), "wb").write(sm)
        record("/sitemap.xml", "sitemap", st, ct, sm, err, "", "sitemap.xml")
        seeds = ["/data"] + [urllib.parse.urlparse(u).path.rstrip("/") or "/"
                             for u in re.findall(r"<loc>([^<]+)</loc>", sm.decode("utf-8", "replace"))]
        q, seen = deque(), set()
        for s in seeds:
            if s not in seen:
                seen.add(s); q.append((s, "sitemap" if s != "/data" else "seed", 0))
        n = 0
        while q and n < MAX_PAGES:
            path, parent, depth = q.popleft()
            bare = path.split("?")[0]
            if bare.startswith(SKIP_PREFIX) or bare.lower().endswith(SKIP_EXT):
                continue
            if not allowed(bare, rules):
                record(path, "page", "", "", b"", None, "", "", "skipped: disallowed by robots.txt (Claude-User)")
                continue
            if bare.endswith((".csv", ".json", ".xml")) or bare.startswith("/api/"):
                continue  # data/feeds handled above
            st, ct, body, final, err = fetch(BASE + path)
            n += 1
            fn = os.path.join("pages", fname_for(path) + ".html")
            if "html" not in ct:
                record(path, "page", st, ct, body, err, "", "", "non-html")
                continue
            open(os.path.join(RAW, fn), "wb").write(body)
            pp = PageParser()
            try:
                pp.feed(body.decode("utf-8", "replace"))
            except Exception as e:
                err = f"parse error {e!r}"
            ntab_rows = sum(len(t) - 1 for t in pp.tables)
            upd = re.search(r'"dateModified"\s*:\s*"([^"]+)"', body.decode("utf-8", "replace"))
            page_meta.append(dict(url=BASE + path, title=" ".join(pp.title.split()), depth=depth, parent=parent,
                                  last_updated=(upd.group(1) if upd else (pp.times[0] if pp.times else "")),
                                  n_tables=len(pp.tables), table_rows=ntab_rows,
                                  n_jsonld=sum(1 for s in pp.scripts if s["type"] == "application/ld+json"),
                                  file=fn))
            if pp.tables:
                json.dump(pp.tables, open(os.path.join(RAW, "pages", fname_for(path) + ".tables.json"), "w"))
            ld = [s["text"] for s in pp.scripts if s["type"] == "application/ld+json"]
            if ld:
                open(os.path.join(RAW, "pages", fname_for(path) + ".jsonld.txt"), "w").write("\n\n".join(ld))
            record(path, "page", st, ct, body, err, ntab_rows, fn)
            for h in pp.links:
                lp, ext = norm_link(h, BASE + path)
                if ext:
                    external.setdefault(ext, set()).add(path)
                if lp:
                    linkgraph.append((path, lp))
                    if lp not in seen:
                        seen.add(lp); q.append((lp, path, depth + 1))
            if n % 25 == 0:
                print(f"[html] {n} pages, queue {len(q)}", flush=True)
        if q:
            for path, parent, depth in q:
                record(path, "page", "", "", b"", None, "", "", f"not fetched: max-pages cap {MAX_PAGES}")

    # outputs
    with open(os.path.join(RAW, "crawl_manifest.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0].keys()))
        w.writeheader(); w.writerows(manifest)
    if page_meta:
        with open(os.path.join(RAW, "pages_index.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(page_meta[0].keys())); w.writeheader(); w.writerows(page_meta)
        with open(os.path.join(RAW, "link_graph.csv"), "w", newline="") as f:
            w = csv.writer(f); w.writerow(["from_path", "to_path"]); w.writerows(sorted(set(linkgraph)))
        with open(os.path.join(RAW, "external_links.csv"), "w", newline="") as f:
            w = csv.writer(f); w.writerow(["url", "n_linking_pages", "example_page"])
            for u, s in sorted(external.items(), key=lambda kv: -len(kv[1])):
                w.writerow([u, len(s), sorted(s)[0]])
    print("done", len(manifest), "manifest rows", flush=True)


if __name__ == "__main__":
    main()
