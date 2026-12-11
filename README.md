# DRB market stats

Monthly real estate board numbers for Digital Realtor Blueprint client websites. A GitHub Action checks each board every morning from the 1st to the 20th of the month. When a new report is out, it reads the numbers, checks them for anything odd, and publishes them here. Every client site reads its board's file when a visitor opens a page, so sites update by themselves.

| Board | File client sites read | How it's read |
|---|---|---|
| CREB (Calgary, its 8 districts, Airdrie, Chestermere, Okotoks) | `publish/creb.json` | Exact table reading. Okotoks is read with OCR and cross-checked (inventory ÷ months of supply = sales) |
| TRREB (GTA) | `publish/trreb.json` | Exact table reading |
| LSTAR (London) | off | Needs an `ANTHROPIC_API_KEY` secret, switch on in `boards.json` |

Live address for websites: `https://raw.githubusercontent.com/Samdag225657/drb-market-stats/main/publish/<board>.json`

**If a month looks wrong**, the job stops before publishing and the Actions tab shows a red run with the reason. Nothing changes on client sites until it's fixed.

**Run it by hand:** Actions tab > "Market stats update" > Run workflow.

**Add a board:** add an entry to `boards.json` (and a parser in `parsers/` if the board's PDF has clean tables; otherwise use `"parser": "llm"`).

## News headlines
`news.py` collects Calgary real estate headlines (CREB, LiveWire Calgary, CBC Calgary, Better Dwelling) every morning and writes `publish/news-calgary.json`. Headline, link, source and date only. Client sites set `news_endpoint` to its raw URL.
