"""Parser for TRREB Market Watch PDFs (PropTx / TRREB layout).

Reads the monthly PDF and returns one dict per area with the numbers the website shows.
Tables used: all home types (p.3-4), year-to-date (p.5), detached / townhouse / condo apartment tables,
and the MLS® Home Price Index table. Pages are found by their titles, not page numbers, so small layout
changes don't break it.
"""
import re
import pdfplumber

N = r"([\d,]+)"
M = r"\$([\d,]+)"
ROW_ALL = re.compile(rf"^(.+?) {N} {M} {M} {M} {N} ([\d.]+)% {N} ([\d.]+) (\d+)% (\d+) (\d+)$")
ROW_TYPE = re.compile(rf"^(.+?) {N} {M} {M} {M} {N} {N} (\d+)% (\d+)$")
ROW_YTD = re.compile(rf"^(.+?) {N} {M} {M} {M} {N} (\d+)% (\d+) (\d+)$")
HPI_CELL = re.compile(r"([\d.]+) \$([\d,]+) (-?[\d.]+)%")
MONTHS = "January February March April May June July August September October November December".split()


def num(s):
    return float(s.replace(",", "")) if "." in s else int(s.replace(",", ""))


def page_text(pdf, title_bits):
    for pg in pdf.pages:
        t = pg.extract_text() or ""
        head = " ".join(t.split("\n")[:3])
        if all(b in head for b in title_bits):
            return t
    return ""


def parse(path):
    pdf = pdfplumber.open(path)
    first = pdf.pages[0].extract_text() or ""
    m = re.search(r"(" + "|".join(MONTHS) + r") (\d{4})", first)
    month, year = m.group(1), int(m.group(2))
    rel = re.search(r"TORONTO, ONTARIO, ([A-Z][a-z]+ \d{1,2}, \d{4})", first)
    areas = {}

    def area(name):
        return areas.setdefault(name, {"name": name})

    t = page_text(pdf, ["ALL TRREB AREAS All Home types", f"{month} {year}"]) + "\n" + page_text(pdf, ["City of Toronto Municipal Breakdown All Home types", f"{month} {year}"])
    for line in t.split("\n"):
        r = ROW_ALL.match(line.strip())
        if r:
            a = area(r.group(1))
            a.update(sales=num(r.group(2)), avg_price=num(r.group(4)), median_price=num(r.group(5)), new_listings=num(r.group(6)),
                     snlr=num(r.group(7)), active_listings=num(r.group(8)), months_inventory=num(r.group(9)),
                     sp_lp=num(r.group(10)), dom=num(r.group(11)), pdom=num(r.group(12)))

    t = page_text(pdf, ["ALL TRREB AREAS All Home types", f"Year-to-Date {year}"])
    for line in t.split("\n"):
        r = ROW_YTD.match(line.strip())
        if r and r.group(1) in areas:
            areas[r.group(1)].update(ytd_sales=num(r.group(2)), ytd_avg_price=num(r.group(4)), ytd_median_price=num(r.group(5)))

    for key, title in [("detached", "Detached,"), ("townhouse", "/Row/Townhouse,"), ("condo_apt", "Condo Apartment,"), ("semi", "Semi-Detached,")]:
        t = page_text(pdf, ["ALL TRREB AREAS", title, f"{month} {year}"])
        for line in t.split("\n"):
            r = ROW_TYPE.match(line.strip())
            if r and r.group(1) in areas:
                areas[r.group(1)][key] = {"sales": num(r.group(2)), "avg_price": num(r.group(4)), "median_price": num(r.group(5))}

    t = page_text(pdf, ["MLS® Home Price Index All TRREB Areas"]) + "\n" + page_text(pdf, ["MLS® Home Price Index City of Toronto"])
    for line in t.split("\n"):
        cells = HPI_CELL.findall(line)
        if not cells:
            continue
        name = line[: line.index(cells[0][0])].strip()
        if name in areas and "hpi" not in areas[name]:
            idx, bench, chg = cells[0]
            areas[name]["hpi"] = {"benchmark": num(bench), "yoy_pct": float(chg)}

    return {"board": "TRREB", "month": month, "year": year, "released": rel.group(1) if rel else "",
            "source": "TRREB Market Watch", "areas": areas}


if __name__ == "__main__":
    import json, sys
    d = parse(sys.argv[1])
    print(json.dumps(d, indent=1)[:1500])
    print(len(d["areas"]), "areas")

