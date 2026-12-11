"""Daily headlines for client websites (widget 05 · News hub).
Keeps headline + link + source + date only (no article text), the safe way to show other publishers' news.
Writes publish/news-<region>.json as {"updated": ISO, "items": [{title,url,source,date}]}."""
import json, re, sys, html, datetime as dt, urllib.request
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (DRB-News/1.0; +https://digitalrealtorblueprint.com)"}
HOUSING = re.compile(r"\b(hous\w*|home\w*|real estate|rent\w*|mortgage\w*|condo\w*|property|properties|apartment\w*|"
                     r"develop\w*|construction|zoning|rezon\w*|land use|affordable housing|interest rate\w*|tax\w*|assessment\w*)\b", re.I)

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf-8", "replace")

def clean(s):
    s = re.sub(r"<!\[CDATA\[|\]\]>", "", s); s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

def rss(name, url, keep=None, n=20):
    out = []
    for it in re.findall(r"<item[\s>][\s\S]*?</item>", get(url))[:n]:
        f = lambda t: clean((re.search(rf"<{t}[^>]*>([\s\S]*?)</{t}>", it) or [None, ""])[1])
        title, link = f("title"), f("link")
        try: date = parsedate_to_datetime(f("pubDate")).astimezone(dt.timezone.utc)
        except Exception: continue
        if title and link.startswith("https://") and (keep is None or keep.search(title)):
            out.append(dict(title=title, url=link, source=name, date=date.isoformat()))
    return out

def creb():
    page, out = get("https://www.creb.com/News/CREBNow/"), []
    for d, href, title in re.findall(r'<p class="date">([^<|]+)\|[^<]*</p>\s*<h3><a href="(/News/CREBNow/[^"]+)">([\s\S]*?)</a></h3>', page):
        try: date = dt.datetime.strptime(d.strip().replace(".", ""), "%b %d, %Y").replace(hour=15, tzinfo=dt.timezone.utc)
        except ValueError: continue
        out.append(dict(title=clean(title), url="https://www.creb.com" + href, source="CREB", date=date.isoformat()))
    return out

REGIONS = {
    "calgary": [
        lambda: creb(),
        lambda: rss("LiveWire Calgary", "https://livewirecalgary.com/feed/", HOUSING),
        lambda: rss("CBC Calgary", "https://www.cbc.ca/webfeed/rss/rss-canada-calgary", HOUSING),
        lambda: rss("Better Dwelling", "https://betterdwelling.com/feed/", re.compile(r"Calgary|Alberta|Canad|mortgage|rate", re.I)),
    ],
}

def main(region="calgary"):
    items, seen = [], set()
    for src in REGIONS[region]:
        try: got = src()
        except Exception as e: print("skip a source:", e); got = []
        for n in got:
            k = n["url"].split("?")[0]
            if k not in seen: seen.add(k); items.append(n)
    items.sort(key=lambda n: n["date"], reverse=True)
    if len(items) < 3:
        sys.exit("too few headlines, keeping the last file")
    out = {"region": region, "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "items": items[:30]}
    json.dump(out, open(f"publish/news-{region}.json", "w"), indent=1, ensure_ascii=False)
    print(len(items), "headlines ->", f"publish/news-{region}.json")

if __name__ == "__main__":
    main(*(sys.argv[1:] or ["calgary"]))
