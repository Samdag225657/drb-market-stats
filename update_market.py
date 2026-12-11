"""Monthly Market Watch updater.

For each board in boards.json:
  1. open the board's stats page and find the newest report link
  2. skip it if we already have that month
  3. download the PDF, extract the numbers (exact parser or Claude), and sanity-check them
  4. save market/data/<board>-YYYY-MM.json and publish/<board>.json (the file every client website reads)

Run:  python3 market/update_market.py            (all boards, from the internet)
      python3 market/update_market.py --pdf FILE --board trreb   (process a PDF you already have)
Exit code 0 = nothing new or success; 2 = a check failed (a person should look before publishing).
"""
import argparse, json, re, sys, urllib.request
from pathlib import Path
from urllib.parse import urljoin

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "parsers"))
MONTHS = "January February March April May June July August September October November December".split()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (DRB market updater)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def latest_link(board):
    html = fetch(board["page_url"]).decode("utf-8", "ignore")
    links = re.findall(r'href="([^"]+)"', html)
    hits = [urljoin(board["page_url"], l) for l in links if re.search(board["pdf_link_pattern"], l, re.I)]
    return hits[0] if hits else None


def extract(pdf_path, key, board):
    if board["parser"] == "trreb":
        import trreb
        return trreb.parse(pdf_path)
    import llm
    return llm.parse(pdf_path, board)


def check(data, previous):
    """Catch bad extractions before they reach client websites."""
    problems = []
    areas = data.get("areas", {})
    if len(areas) < 3:
        problems.append(f"only {len(areas)} areas found")
    for name, a in areas.items():
        if a.get("avg_price") and not (100_000 <= a["avg_price"] <= 10_000_000):
            problems.append(f"{name}: average price {a['avg_price']} looks wrong")
        if a.get("sp_lp") and not (80 <= a["sp_lp"] <= 130):
            problems.append(f"{name}: sale-to-list {a['sp_lp']}% looks wrong")
        old = (previous or {}).get("areas", {}).get(name)
        if old and old.get("avg_price") and a.get("avg_price") and old["sales"] > 30:
            jump = abs(a["avg_price"] / old["avg_price"] - 1)
            if jump > 0.35:
                problems.append(f"{name}: average price moved {jump:.0%} in a month")
    return problems


def save(key, data):
    stamp = f"{data['year']}-{MONTHS.index(data['month']) + 1:02d}"
    (HERE / "data").mkdir(exist_ok=True)
    (HERE / "publish").mkdir(exist_ok=True)
    (HERE / "data" / f"{key}-{stamp}.json").write_text(json.dumps(data, indent=1))
    (HERE / "publish" / f"{key}.json").write_text(json.dumps(data))
    return stamp


def previous_month(key):
    files = sorted((HERE / "data").glob(f"{key}-*.json"))
    return json.loads(files[-1].read_text()) if files else None


def run_creb(key, board):
    """CREB posts two PDFs a month at predictable addresses, so try last month, then the month before."""
    import creb
    from datetime import date
    prev = previous_month(key)
    today = date.today()
    base = board["base_url"]
    for back in (1, 2):
        m, y = today.month - back, today.year
        if m < 1:
            m, y = m + 12, y - 1
        if prev and (prev["month"], prev["year"]) == (MONTHS[m - 1], y):
            print(f"[{key}] already have {MONTHS[m - 1]} {y}, nothing to do")
            return 0
        rep = HERE / "reports"
        rep.mkdir(exist_ok=True)
        files = {}
        try:
            for name, (mm, yy) in (("calgary", (m, y)), ("regional", (m, y)), ("regional_ly", (m, y - 1))):
                kind = "Calgary" if name == "calgary" else "Regional"
                url = f"{base}{mm:02d}_{yy}_{kind}_Monthly_Stats_Package.pdf"
                path = rep / f"creb-{name}-{yy}-{mm:02d}.pdf"
                path.write_bytes(fetch(url))
                files[name] = path
        except Exception as e:
            print(f"[{key}] {MONTHS[m - 1]} {y} not posted yet ({e})")
            continue
        data = creb.parse(files["calgary"], files["regional"], m, y, files["regional_ly"])
        data["released"] = f"{MONTHS[today.month - 1]} {today.day}, {today.year}"   # the day the robot found it
        problems = check(data, prev)
        if problems:
            print(f"[{key}] NOT published, please review:\n  - " + "\n  - ".join(problems))
            return 2
        stamp = save(key, data)
        print(f"[{key}] published {data['month']} {data['year']} ({len(data['areas'])} areas) -> publish/{key}.json, data/{key}-{stamp}.json")
        return 0
    return 0


def run_board(key, board, pdf_path=None):
    if board.get("enabled") is False:
        print(f"[{key}] switched off in boards.json")
        return 0
    if board["parser"] == "creb" and not pdf_path:
        return run_creb(key, board)
    prev = previous_month(key)
    if not pdf_path:
        url = latest_link(board)
        if not url:
            print(f"[{key}] no report link found on {board['page_url']}")
            return 2
        pdf_path = HERE / "reports" / f"{key}-latest.pdf"
        pdf_path.parent.mkdir(exist_ok=True)
        pdf_path.write_bytes(fetch(url))
    data = extract(str(pdf_path), key, board)
    if prev and (prev["month"], prev["year"]) == (data["month"], data["year"]):
        print(f"[{key}] already have {data['month']} {data['year']}, nothing to do")
        return 0
    problems = check(data, prev)
    if problems:
        print(f"[{key}] NOT published, please review:\n  - " + "\n  - ".join(problems))
        return 2
    stamp = save(key, data)
    print(f"[{key}] published {data['month']} {data['year']} ({len(data['areas'])} areas) -> publish/{key}.json, data/{key}-{stamp}.json")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--board")
    ap.add_argument("--pdf")
    args = ap.parse_args()
    boards = json.loads((HERE / "boards.json").read_text())["boards"]
    keys = [args.board] if args.board else list(boards)
    code = max(run_board(k, boards[k], args.pdf) for k in keys)
    sys.exit(code)

