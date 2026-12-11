"""Board-agnostic extractor: sends the board's PDF to Claude and gets back the same JSON shape the TRREB parser makes.
Used for boards without a hand-written parser. Needs ANTHROPIC_API_KEY. Cost is a few cents per report.
"""
import base64, json, os

SCHEMA_HINT = {
    "month": "September", "year": 2026, "released": "October 6, 2026",
    "areas": {"<area name exactly as in the report>": {
        "sales": 0, "avg_price": 0, "median_price": 0, "new_listings": 0, "active_listings": 0,
        "months_inventory": 0.0, "sp_lp": 0, "dom": 0,
        "detached": {"sales": 0, "avg_price": 0}, "townhouse": {"sales": 0, "avg_price": 0}, "condo_apt": {"sales": 0, "avg_price": 0},
        "hpi": {"benchmark": 0, "yoy_pct": 0.0}}},
}


def parse(path, board):
    import anthropic  # pip install anthropic
    client = anthropic.Anthropic()
    pdf_b64 = base64.standard_b64encode(open(path, "rb").read()).decode()
    wanted = ", ".join(board.get("areas_wanted", [])) or "every area in the report"
    prompt = (
        f"This is the monthly market report from {board['name']}. Extract the figures for: {wanted}. "
        "Use the current month (not year-to-date) unless a field only exists as year-to-date. Copy numbers exactly; "
        "leave out any field the report does not contain rather than estimating. Prices are whole dollars, percentages are numbers. "
        "Return only JSON in this shape:\n" + json.dumps(SCHEMA_HINT)
    )
    msg = client.messages.create(
        model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=8000,
        messages=[{"role": "user", "content": [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": pdf_b64}},
            {"type": "text", "text": prompt}]}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    data["board"] = board["name"]
    data["source"] = board["source_label"]
    for name, a in data["areas"].items():
        a["name"] = name
    return data

