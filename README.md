# StayScout: agentic hotel finder

Tell it where you want to stay, your dates, budget and the places you want to be near.
It plans the work, searches hotels, measures travel times, checks reviews against listing claims,
and asks for your approval before exporting a shortlist. It never books or pays.

## Setup (Windows, PowerShell)

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    copy .env.example .env
    .venv\Scripts\python.exe -m streamlit run app.py

Developed on Python 3.14. The default `.env` runs offline on synthetic data and needs no keys.

For live results set `DATA_MODE=live`, `MAPS_PROVIDER=osm` (or `google`) and fill in `GEMINI_API_KEY`
and `SERPAPI_KEY` (plus `GOOGLE_MAPS_API_KEY` for Google Maps). Never commit `.env`.

Tests (offline): `.venv\Scripts\python.exe -m pytest -q`

## Reproducing the demonstrations (sample mode)

| Scenario | What to type |
|---|---|
| Missing information | `I want to stay in Goa near Baga Beach` |
| Full request | `Goa, 12-15 Jan, 2 people, under 15000, close to Baga Beach and Fort Aguada, need wifi and breakfast, quiet` |
| Described needs | when asked: `my budget is tight and I really care about public transport` |
| Trade-offs | the full request with `under 4000` |
| Changed requirement | afterwards: `raise the budget to 20000` |
| Tool failure | tick a box under "Simulate failures" in the sidebar |

## Modes

| Part | Sample mode | Live mode |
|---|---|---|
| Hotels and prices | synthetic data in `data/` | SerpApi Google Hotels and Reviews |
| Travel time | straight-line estimate | OpenStreetMap/OSRM (tried live), Google Places and Routes (not yet tried) |
| Nearest bus and metro | not available | OpenStreetMap Overpass (straight-line distance) |
| Photos | none (fictional hotels) | from Google Hotels listings |
| Understanding requests | Gemini if a key is set, else rules | Gemini, with rules as backup |
| Retrieval embeddings | Gemini if a key is set, else hashed words, in ChromaDB | same |

All sample hotels, reviews and booking sites are fictional.

## Architecture

    user -> Intake -> Planner <-> Search / Location / Review / Critic -> Advisor
                         |
          stops to ask you: missing info, priorities, trade-off, or approval -> PDF

- **Planner** keeps a task list with dependencies, checks the most promising hotels first and never drops one already checked.
- **Critic** rejects unsuitable hotels, sends the plan back for more candidates, or proposes trade-offs.
- **Advisor** writes a recommendation from the shortlist facts.
- **Tools:** hotel search, maps, public transport, price calculator, PDF export (only after approval).
- **RAG:** descriptions, policies and reviews are indexed per hotel; findings cite chunk ids.
- **Ranking:** location (always at least 35%), price, rating and transport, with penalties for review complaints,
  missing requested features and ratings below 3.5. See `hotelagent/ranking.py`.
- **Distance:** hotels within 30 minutes' drive; widened to 60 only if nothing qualifies.
- **Groups:** live prices compare one booking for everyone with separate two-person rooms.

## Known limitations

- The offline parser only handles common phrasings.
- Room availability and capacity are not confirmed; check the booking page.
- Only the first page of each hotel search is read, and about 10 hotels are checked in detail.
- Sample mode covers Goa only.
- Transport points mostly use listing data on travel time to the airport, not to your places.
- Prices are only those the data source returns, may exclude taxes, and can change.

## Acknowledgements

LangGraph, ChromaDB, Streamlit, fpdf2, google-genai, requests. APIs: SerpApi, Google Maps Platform,
Gemini, OpenStreetMap Nominatim, OSRM. Built with help from Claude Code.
