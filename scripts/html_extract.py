#!/usr/bin/env python3
"""Extract structured data embedded in crawled straits.live HTML pages (data/raw/pages/*.html):

  live.html            -> clean/snap_vessel_positions.csv  (AIS positions embedded in the page's RSC payload)
  ports_*.html         -> clean/dim_port_particulars.csv   (Particulars block + JSON-LD geo)
  regions_*.html       -> clean/dim_country_profiles.csv   (Energy profile block)
  events_*.html        -> clean/fact_event_pages.csv       (Article JSON-LD + category/source line)
  strait-of-hormuz     -> clean/ref_strait_point.json      (JSON-LD GeoCoordinates)

Flag state is DERIVED from the MMSI's MID prefix with the ITU MID table below (analyst-supplied reference,
not scraped); unknown prefixes are left blank. Stdlib only.
"""
import csv, glob, html, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = os.path.join(ROOT, "data", "raw", "pages")
OUT = os.path.join(ROOT, "data", "clean")
SITE = "https://straits.live"

MID = {}
for c, ids in {
    "Cyprus": [209, 210, 212], "Malta": [215, 229, 248, 249, 256], "United Kingdom": [232, 233, 234, 235], "Gibraltar": [236],
    "Greece": [237, 239, 240, 241], "Netherlands": [244, 245, 246], "Italy": [247], "Portugal": [255, 263], "Norway": [257, 258, 259],
    "Germany": [211, 218], "Denmark": [219, 220], "Spain": [224, 225], "France": [226, 227, 228], "Finland": [230], "Sweden": [265, 266],
    "Belgium": [205], "Turkey": [271], "Russia": [273], "Ukraine": [272], "United States": [303, 338, 366, 367, 368, 369],
    "Antigua and Barbuda": [304, 305], "Bahamas": [308, 309, 311], "Bermuda": [310], "Belize": [312], "Barbados": [314],
    "Canada": [316], "Cayman Islands": [319], "Jamaica": [339], "Saint Kitts and Nevis": [341],
    "Panama": [351, 352, 353, 354, 355, 356, 357, 370, 371, 372, 373, 374], "Saint Vincent and the Grenadines": [375, 376, 377],
    "British Virgin Islands": [378], "Saudi Arabia": [403], "Bangladesh": [405], "Bahrain": [408], "China": [412, 413, 414],
    "Taiwan": [416], "Sri Lanka": [417], "India": [419], "Iran": [422], "Azerbaijan": [423], "Iraq": [425], "Israel": [428],
    "Japan": [431, 432], "Kazakhstan": [436], "Jordan": [438], "South Korea": [440, 441], "North Korea": [445], "Kuwait": [447],
    "Lebanon": [450], "Maldives": [455], "Oman": [461], "Pakistan": [463], "Qatar": [466], "Syria": [468],
    "United Arab Emirates": [470, 471], "Yemen": [473, 475], "Hong Kong": [477], "Australia": [503], "Indonesia": [525],
    "Malaysia": [533], "Marshall Islands": [538], "Philippines": [548], "Palau": [511], "Cook Islands": [518], "Kiribati": [529],
    "Singapore": [563, 564, 565, 566], "Thailand": [567], "Tuvalu": [572], "Vietnam": [574], "Vanuatu": [576, 577],
    "Comoros": [616, 620], "Egypt": [622], "Gabon": [626], "Liberia": [636, 637], "Mauritius": [645], "Mozambique": [650],
    "Mauritania": [654], "Nigeria": [657], "Seychelles": [664], "Somalia": [666], "Sierra Leone": [667], "Togo": [671],
    "Tanzania": [674, 677], "Cameroon": [613], "Djibouti": [621], "Eritrea": [625], "Sudan": [662], "Kenya": [634],
}.items():
    for i in ids:
        MID[str(i)] = c


def flag(mmsi):
    m = str(mmsi or "")
    return MID.get(m[:3]) if len(m) == 9 and m[0] in "2345677" else None


def text_lines(h):
    b = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S)
    x = html.unescape(re.sub(r"<[^>]+>", "\n", b))
    return [l.strip() for l in x.split("\n") if l.strip()]


def after(lines, label, n=1):
    for i, l in enumerate(lines):
        if l == label and i + n < len(lines):
            return lines[i + n]
    return None


def numval(s):
    if not s:
        return None
    m = re.search(r"-?[\d,]*\.?\d+", s)
    return float(m.group().replace(",", "")) if m else None


def jsonld(path):
    p = path.replace(".html", ".jsonld.txt")
    out = []
    if os.path.exists(p):
        for blk in open(p, encoding="utf-8").read().split("\n\n"):
            try:
                j = json.loads(blk)
                out += j if isinstance(j, list) else [j]
            except ValueError:
                pass
    return out


def write(name, rows):
    if not rows:
        print("no rows for", name); return
    with open(os.path.join(OUT, name + ".csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


# ---- live vessel positions --------------------------------------------------------------------
h = open(os.path.join(PAGES, "live.html"), encoding="utf-8").read()
u = h.replace('\\"', '"')
i = u.find('"positions":[')
vessels = []
if i >= 0:
    j, depth = i + len('"positions":'), 0
    for k in range(j, len(u)):
        depth += {"[": 1, "]": -1}.get(u[k], 0)
        if depth == 0:
            arr = json.loads(u[j:k + 1]); break
    for p in arr:
        vessels.append(dict(mmsi=p.get("mmsi"), name=p.get("name"), type=p.get("type"), status=p.get("status"),
                            lat=p.get("lat"), lng=p.get("lng"), fix_age_min=p.get("fixAgeMin"), status_basis=p.get("statusBasis"),
                            updated_at_utc=p.get("updatedAt"), flag_derived=flag(p.get("mmsi")),
                            id_anonymised=not re.fullmatch(r"\d{9}", str(p.get("mmsi") or "")),
                            source_url=SITE + "/live (embedded positions payload)"))
write("snap_vessel_positions", vessels)

# ---- ports ---------------------------------------------------------------------------------
ports = []
for f in sorted(glob.glob(os.path.join(PAGES, "ports_*.html"))):
    slug = os.path.basename(f)[6:-5]
    L = text_lines(open(f, encoding="utf-8").read())
    place = next((o for o in jsonld(f) if o.get("@type") == "Place"), {})
    geo = place.get("geo", {})
    ports.append(dict(port_id=slug, port=re.sub(r"\s*\(port\)$", "", place.get("name", slug)),
                      country=after(L, "Country") or (place.get("address") or {}).get("addressCountry"),
                      lat=geo.get("latitude"), lng=geo.get("longitude"), port_type=after(L, "Port type"),
                      max_draft=after(L, "Max draft"), max_loa=after(L, "Max LOA"), repair_yard=after(L, "Repair yard"),
                      distance_from_hormuz_km=numval(after(L, "Distance from Hormuz (straight line)")),
                      pipeline_terminus=after(L, "Pipeline terminus"),
                      anchored_now=numval(after(L, "Anchored")), transit_now=numval(after(L, "Transit")),
                      description=place.get("description"), source_url=f"{SITE}/ports/{slug}"))
write("dim_port_particulars", ports)

# ---- country profiles ----------------------------------------------------------------------
countries = []
for f in sorted(glob.glob(os.path.join(PAGES, "regions_*.html"))):
    slug = os.path.basename(f)[8:-5]
    L = text_lines(open(f, encoding="utf-8").read())
    title = next((o.get("name") or o.get("headline") for o in jsonld(f) if o.get("@type") in ("Place", "Country", "Article", "WebPage")), None)
    name = None
    for k, l in enumerate(L):
        if l == "Other regions":
            break
    # country name: the H1 is the line before the description; fall back to slug
    name = {"european-union": "European Union", "south-korea": "South Korea", "southeast-asia": "Southeast Asia",
            "united-states": "United States", "middle-east": "Middle East"}.get(slug, slug.replace("-", " ").title())
    sup = []
    if "Top suppliers" in L:
        k = L.index("Top suppliers") + 1
        while k < len(L) and L[k] not in ("Key facts",):
            if re.fullmatch(r"\d\d", L[k]) and k + 1 < len(L):
                sup.append(L[k + 1])
            k += 1
    # Energy profile block: label/value pairs between "Energy profile" and "Top suppliers"; labels are optional
    prof = {}
    if "Energy profile" in L:
        a = L.index("Energy profile") + 1
        b = L.index("Top suppliers", a) if "Top suppliers" in L[a:] else a + 20
        blk = L[a:b]
        labels = {"Oil consumption", "Crude imports", "Gulf-sourced crude share", "Hormuz LNG dependency",
                  "Reserve days", "Reserve volume"}
        for k, l in enumerate(blk):
            if l in labels:   # value = first value-shaped line within 2 lines; any text line between is a qualifier
                for q in blk[k + 1:k + 3]:
                    if q in labels:
                        break
                    if re.match(r"^[$\d.,]+\s*[%a-zA-Z]*$", q):
                        prof[l] = q; break
                    prof[l + " qualifier"] = q
    countries.append(dict(country=name, slug=slug,
                          oil_consumption_mbpd=numval(prof.get("Oil consumption")), crude_imports_mbpd=numval(prof.get("Crude imports")),
                          gulf_crude_share_pct=numval(prof.get("Gulf-sourced crude share")),
                          hormuz_lng_dependency_pct=numval(prof.get("Hormuz LNG dependency")),
                          reserve_days=numval(prof.get("Reserve days")), reserve_volume_mbbl=numval(prof.get("Reserve volume")),
                          reserve_volume_note=prof.get("Reserve volume qualifier"),
                          daily_gulf_import_value=after(L, "Daily import value tied to Gulf supply"),
                          top_suppliers="; ".join(sup), source_url=f"{SITE}/regions/{slug}"))
write("dim_country_profiles", countries)

# ---- event detail pages --------------------------------------------------------------------
evp = []
for f in sorted(glob.glob(os.path.join(PAGES, "events_*.html"))):
    eid = os.path.basename(f)[7:-5]
    art = next((o for o in jsonld(f) if o.get("@type") == "Article"), {})
    L = text_lines(open(f, encoding="utf-8").read())
    cat = after(L, "Event", 2)
    src = None
    if "Indexed" in L:
        k = L.index("Indexed")
        src = next((x for x in L[k:k + 6] if re.search(r"\.[a-z]{2,}$", x)), None)
    evp.append(dict(event_id=eid, category=cat, title=art.get("headline"), published_utc=art.get("datePublished"),
                    source_domain=src, source_url=f"{SITE}/events/{eid}"))
write("fact_event_pages", evp)

# ---- strait reference point ----------------------------------------------------------------
pt = None
for f in [os.path.join(PAGES, "strait-of-hormuz.html"), os.path.join(PAGES, "index.html")]:
    for o in jsonld(f):
        g = o.get("geo") if isinstance(o, dict) else None
        if g and "latitude" in g:
            pt = dict(lat=g["latitude"], lng=g["longitude"], source_url=SITE + "/" + os.path.basename(f).replace(".html", "").replace("index", ""))
            break
    if pt:
        break
json.dump(pt, open(os.path.join(OUT, "ref_strait_point.json"), "w"))
print("strait point", pt)
