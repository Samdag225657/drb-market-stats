"""CREB (Calgary Real Estate Board) monthly stats parser.

Reads the two PDFs CREB posts every month:
  documents/MM_YYYY_Calgary_Monthly_Stats_Package.pdf   -> City of Calgary, its 8 districts, and each home type
  documents/MM_YYYY_Regional_Monthly_Stats_Package.pdf  -> Airdrie, Chestermere (table) and Okotoks (town page)

Returns the same shape as the TRREB parser, so the website widgets work unchanged:
  {"board", "month", "year", "released", "source", "source_url", "areas": {name: {...}}}

City, districts, home types, Airdrie and Chestermere come from text tables (exact).
Okotoks' town page is drawn as shapes, so it is read with OCR (tesseract) and cross-checked:
months of supply x sales must match inventory, or Okotoks is left out (the site then keeps last month's numbers).
"""
import re
import subprocess
import tempfile
from pathlib import Path

MONTHS = "January February March April May June July August September October November December".split()
DISTRICTS = ["City Centre", "North East", "North", "North West", "West", "South", "South East", "East"]
TYPES = ["detached", "condo_apt", "semi", "townhouse"]          # CREB order: Detached, Apartment, Semi-detached, Row
REGION_ROWS = ["City of Calgary", "Airdrie", "Chestermere", "Rocky View Region", "Foothills Region",
               "Mountain View Region", "Kneehill Region", "Wheatland Region", "Willow Creek Region",
               "Vulcan Region", "Bighorn Region"]
NUM = r"-?\$?[\d,]+(?:\.\d+)?%?"


def _n(s):
    s = s.replace("$", "").replace(",", "").replace("%", "")
    return float(s) if "." in s else int(s)


def _text(pdf, first=None, last=None):
    cmd = ["pdftotext", "-layout"]
    if first:
        cmd += ["-f", str(first), "-l", str(last or first)]
    return subprocess.run(cmd + [str(pdf), "-"], capture_output=True, text=True, check=True).stdout


def _summary_blocks(text):
    """The 'This month last year / this month / Y/Y / YTD last / YTD this / Y/Y' tables (city total, then each type)."""
    blocks, cur = [], {}
    for line in text.splitlines():
        m = re.match(r"\s*(Total Sales Volume|Total Sales|New Listings|Inventory|Months of Supply|Sales to New Listings Ratio|"
                     r"Sales to List Price(?: Ratio)?|Days on Market|Benchmark Price|Median Price|Average Price)\s+(.*)$", line)
        if not m:
            continue
        vals = re.findall(NUM, m.group(2))
        if len(vals) < 6:
            continue
        key = m.group(1).replace(" Ratio", "") if m.group(1).startswith("Sales to List") else m.group(1)
        if key == "Total Sales" and cur:
            blocks.append(cur)
            cur = {}
        cur[key] = [_n(v) for v in vals[:6]]
    if cur:
        blocks.append(cur)
    return blocks


def _area_from_block(b, full=True):
    a = {"sales": b["Total Sales"][1], "new_listings": b["New Listings"][1], "active_listings": b["Inventory"][1],
         "months_inventory": round(b["Months of Supply"][1], 2), "hpi": {"benchmark": b["Benchmark Price"][1],
         "yoy_pct": round(b["Benchmark Price"][2], 1)}}
    if full:
        a.update(avg_price=b["Average Price"][1], median_price=b["Median Price"][1], dom=b["Days on Market"][1],
                 sp_lp=round(b["Sales to List Price"][1], 1), ytd_sales=b["Total Sales"][4],
                 sales_yoy_pct=round(b["Total Sales"][2], 1), avg_price_yoy_pct=round(b["Average Price"][2], 1))
    return a


def _district_tables(text):
    """Four 'district | sales | new listings | SNLR | inventory | MoS | benchmark | Y/Y | M/M' tables: detached, apt, semi, row."""
    tables, cur = [], {}
    for line in text.splitlines():
        m = re.match(r"\s*(City Centre|North East|North West|South East|North|South|East|West|TOTAL CITY)\s+(.*)$", line)
        if not m:
            continue
        vals = re.findall(NUM, m.group(2))
        if len(vals) < 8:
            continue
        v = [_n(x) for x in vals[:8]]
        cur[m.group(1)] = {"sales": v[0], "new_listings": v[1], "active_listings": v[3], "months_inventory": v[4],
                           "benchmark": v[5], "yoy_pct": round(v[6], 1)}
        if m.group(1) == "TOTAL CITY":
            tables.append(cur)
            cur = {}
    return tables


def _regional_table(text):
    """Sales, new listings, SNLR, inventory, MoS, benchmark, average, median for the 11 areas (month, then YTD).
    Some years print the area names as text, others as shapes, so a row is any line with exactly 8 numbers
    after an optional area name."""
    rows = []
    for line in text.splitlines():
        body = re.sub(r"^\s*(?:" + "|".join(re.escape(r) for r in REGION_ROWS) + r")\s", " ", line)
        if re.search(r"[A-Za-z]", body):
            continue
        vals = re.findall(r"[\d,]+(?:\.\d+)?%?", body)
        if len(vals) == 8:
            rows.append([_n(x) for x in vals])
    if len(rows) < 22:
        raise ValueError(f"regional table: expected 22 rows, found {len(rows)}")
    month = dict(zip(REGION_ROWS, rows[:11]))
    out = {}
    for name in ("Airdrie", "Chestermere"):
        s, nl, _snlr, inv, mos, bench, avg, med = month[name]
        out[name] = {"sales": s, "new_listings": nl, "active_listings": inv, "months_inventory": mos,
                     "avg_price": avg, "median_price": med, "hpi": {"benchmark": bench}}
    return out


def _ocr(png, box, scale=2):
    from PIL import Image
    im = Image.open(png)
    W, H = im.size
    c = im.crop((int(W * box[0]), int(H * box[1]), int(W * box[2]), int(H * box[3])))
    c = c.resize((c.width * scale, c.height * scale))
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        c.save(f.name)
        return subprocess.run(["tesseract", f.name, "-", "--psm", "6"], capture_output=True, text=True).stdout


def _town_page(pdf, town):
    """Find the town's page (its name is drawn, so match by page order) and OCR its KPI column and benchmark box."""
    order = {"Airdrie": 6, "Cochrane": 7, "Chestermere": 8, "Okotoks": 9, "High River": 10, "Strathmore": 11, "Canmore": 12}
    page = order[town]
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-r", "200", "-png", "-f", str(page), "-l", str(page), str(pdf), f"{d}/p"], check=True)
        png = next(Path(d).glob("p*.png"))
        kpi = _ocr(png, (0.69, 0.18, 1.0, 0.92), scale=1)
        bench = _ocr(png, (0.05, 0.52, 0.69, 0.60))
    lines = [l.strip() for l in kpi.splitlines() if l.strip()]

    def after(label):
        """First line that is a clean number, after the line holding the label."""
        for i, l in enumerate(lines):
            if label in l.upper():
                for nxt in lines[i + 1:i + 4]:
                    if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", nxt):
                        return _n(nxt)
        return None

    sales, new_l, inv, mos = after("SALES"), after("LISTINGS"), after("INVENTORY"), after("SUPPLY")
    b = re.search(r"\$\s?([\d,]{6,})", bench) or re.search(r"(?<!\d)(\d{3},\d{3})(?!\d)", bench)
    if not (inv and mos and b):
        return None
    derived = round(inv / mos)
    if sales is None or abs(sales - derived) > 1:   # OCR misread the sales figure: trust inventory / months of supply
        sales = derived
    return {"sales": sales, "new_listings": new_l, "active_listings": inv, "months_inventory": mos,
            "hpi": {"benchmark": _n(b.group(1))}, "_ocr": True}


def parse(calgary_pdf, regional_pdf, month, year, regional_last_year=None):
    cal_text = _text(calgary_pdf)
    blocks = _summary_blocks(cal_text)
    if len(blocks) < 5:
        raise ValueError(f"Calgary summary: expected 5 tables (city + 4 types), found {len(blocks)}")
    city = _area_from_block(blocks[0])
    for k, b in zip(TYPES, blocks[1:5]):
        city[k] = {"sales": b["Total Sales"][1], "avg_price": b["Average Price"][1], "median_price": b["Median Price"][1],
                   "benchmark": b["Benchmark Price"][1], "yoy_pct": round(b["Benchmark Price"][2], 1)}
    areas = {"City of Calgary": city}

    dt = _district_tables(cal_text)
    if len(dt) < 4:
        raise ValueError(f"district tables: expected 4, found {len(dt)}")
    for d in DISTRICTS:
        rows = [t[d] for t in dt[:4]]
        a = {"sales": sum(r["sales"] for r in rows), "new_listings": sum(r["new_listings"] for r in rows),
             "active_listings": sum(r["active_listings"] for r in rows)}
        a["months_inventory"] = round(a["active_listings"] / a["sales"], 2) if a["sales"] else None
        for k, r in zip(TYPES, rows):
            a[k] = {"sales": r["sales"], "benchmark": r["benchmark"], "yoy_pct": r["yoy_pct"]}
        a["hpi"] = {"benchmark": a["detached"]["benchmark"], "yoy_pct": a["detached"]["yoy_pct"], "type": "detached"}
        areas[d] = a

    reg_text = _text(regional_pdf)
    towns = _regional_table(reg_text)
    if regional_last_year:
        last = _regional_table(_text(regional_last_year))
        for t in towns:
            old = last[t]["hpi"]["benchmark"]
            towns[t]["hpi"]["yoy_pct"] = round((towns[t]["hpi"]["benchmark"] / old - 1) * 100, 1) if old else None
    areas.update(towns)
    ok = _town_page(regional_pdf, "Okotoks")
    if ok:
        areas["Okotoks"] = ok

    return {"board": "CREB", "month": MONTHS[month - 1], "year": year, "released": "",
            "source": "CREB® monthly statistics", "source_url": "https://www.creb.com/Housing_Statistics/", "areas": areas}


if __name__ == "__main__":
    import json, sys
    print(json.dumps(parse(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]),
                           sys.argv[5] if len(sys.argv) > 5 else None), indent=1))
