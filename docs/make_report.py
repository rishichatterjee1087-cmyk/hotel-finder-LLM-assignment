"""Builds docs/report.pdf.

    python docs/eval.py && python docs/eval.py live && python docs/screenshots.py && python docs/screenshots.py live
    python docs/make_diagram.py && python docs/make_report.py

Result tables and traces are read from the evaluation output; the surrounding commentary is typed and must be
rechecked after a rerun.
"""
import json
import sys
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

DOCS = Path(__file__).resolve().parent
ASSETS = DOCS / "assets"
RESULTS = json.loads((ASSETS / "results.json").read_text(encoding="utf-8"))
LIVE = json.loads((ASSETS / "live.json").read_text(encoding="utf-8"))
SC = RESULTS["scenarios"]
REPO = "https://github.com/rishichatterjee1087-cmyk/hotel-finder-LLM-assignment"
BLUE, GREY = (29, 78, 216), (90, 98, 110)
sys.dont_write_bytecode = True
sys.path.insert(0, str(DOCS.parent))
from hotelagent import ranking  # noqa: E402  (the weight table is computed by the real code)


def clean(text):
    return str(text).replace("✅", "[have]").replace("❌", "[need]").replace("**", "")


class Report(FPDF):
    def footer(self):
        if self.page_no() > 1:
            self.set_y(-14)
            self.set_font("body", "", 8)
            self.set_text_color(*GREY)
            self.cell(0, 8, f"StayScout, an agentic hotel finder  |  Rishi Chatterjee, 2024A7PS0604U  |  page {self.page_no()}", align="C")
            self.set_text_color(0)

    def h1(self, title):
        if self.get_y() > 220:
            self.add_page()
        self.ln(3)
        self.start_section(title)
        self.set_font("body", "B", 15)
        self.set_text_color(*BLUE)
        self.multi_cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        self.ln(1)

    def h2(self, title):
        if self.get_y() > 245:
            self.add_page()
        self.ln(1.5)
        self.set_font("body", "B", 11.5)
        self.multi_cell(0, 6.5, title, new_x="LMARGIN", new_y="NEXT")

    def p(self, text):
        self.set_font("body", "", 10.5)
        self.multi_cell(0, 5.3, text, markdown=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def bullets(self, items):
        self.set_font("body", "", 10.5)
        for item in items:
            if self.get_y() > 265:
                self.add_page()
            self.set_x(self.l_margin + 2)
            self.cell(4, 5.3, "•")
            self.multi_cell(0, 5.3, item, markdown=True, new_x="LMARGIN", new_y="NEXT")
            self.ln(0.5)
        self.ln(1)

    def grid(self, rows, widths, size=9):
        self.set_font("body", "", size)
        with self.table(col_widths=widths, text_align="LEFT", line_height=size * 0.5, padding=1.2, markdown=False,
                        headings_style=FontFace(emphasis="BOLD", fill_color=(219, 234, 254))) as table:
            for row in rows:
                table.row([clean(c) for c in row])
        self.ln(3)

    def mono(self, lines):
        self.set_font("mono", "", 8)
        self.set_fill_color(244, 245, 247)
        for line in lines:
            if self.get_y() > 270:
                self.add_page()
                self.set_font("mono", "", 8)
            self.multi_cell(0, 4, clean(line), fill=True, new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")
        self.ln(3)

    def figure(self, name, caption, width=170):
        from PIL import Image
        image = Image.open(ASSETS / name)
        w, h = image.size
        height = width * h / w
        if self.get_y() + height + 10 > 280:
            self.add_page()
        self.image(image, x=(210 - width) / 2, w=width)
        self.set_font("body", "I", 9)
        self.set_text_color(*GREY)
        self.multi_cell(0, 5, caption, align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        self.ln(3)


def trace(steps, limit=None, keep=None):
    lines = []
    for step in steps:
        lines.append(f">>> {step['step']}")
        entries = step["new_trace"]
        if keep:
            entries = [t for t in entries if t["agent"] in keep]
        for t in entries[:limit]:
            message = " ".join(clean(t["message"]).split())
            if message.startswith("Asking before ranking"):
                message = "Asking before ranking: explains the five factors, then asks whether the budget is tight."
            lines.append(f"[{t['agent']}] {message[:330]}{'...' if len(message) > 330 else ''}")
        if limit and len(entries) > limit:
            lines.append(f"    ... {len(entries) - limit} more entries")
        lines.append(f"    status: {step['status']}   ({step['seconds']} s)")
    return lines


def shortlist(step):
    return [["Rank", "Hotel", "Total (Rs)", "Score", "Drive (min)"]] + [
        [i, r["name"], r["total"], r["score"], ", ".join(f"{p.title()} {m}" for p, m in r["travel"].items())]
        for i, r in enumerate(step["results"], 1)]


def reused(step):
    return sum(t["note"].startswith("reused") for t in step["tasks"])


pdf = Report(format="A4")
pdf.set_margins(18, 16, 18)
pdf.set_auto_page_break(True, 18)
fonts = "C:/Windows/Fonts/"
pdf.add_font("body", "", fonts + "arial.ttf")
pdf.add_font("body", "B", fonts + "arialbd.ttf")
pdf.add_font("body", "I", fonts + "ariali.ttf")
pdf.add_font("body", "BI", fonts + "arialbi.ttf")
pdf.add_font("mono", "", fonts + "consola.ttf")
pdf.set_fallback_fonts(["body"], exact_match=False)
pdf.set_title("StayScout, an agentic hotel finder - technical documentation")
pdf.set_author("Rishi Chatterjee")

# ---------------------------------------------------------------- cover
pdf.add_page()
pdf.ln(55)
for text, style, size, height in [
        ("THA 3: Design and Development of an Agentic AI Application", "", 12, 8),
        ("StayScout: an Agentic Hotel Finder", "B", 24, 16),
        ("A multi-agent assistant that understands a trip, checks hotels against it,", "", 12, 6),
        ("and recommends a shortlist for the user to approve", "", 12, 6)]:
    pdf.set_font("body", style, size)
    pdf.multi_cell(0, height, text, align="C", new_x="LMARGIN", new_y="NEXT")
pdf.ln(35)
for text, style, size in [("Technical documentation", "B", 12), ("Rishi Chatterjee", "", 14),
                          ("ID: 2024A7PS0604U", "", 12), ("December 2026", "", 12)]:
    pdf.set_font("body", style, size)
    pdf.cell(0, 8, text, align="C", new_x="LMARGIN", new_y="NEXT")
pdf.ln(20)
pdf.set_font("body", "", 10)
pdf.cell(0, 6, "Source code repository:", align="C", new_x="LMARGIN", new_y="NEXT")
pdf.set_text_color(*BLUE)
pdf.cell(0, 6, REPO, align="C", link=REPO, new_x="LMARGIN", new_y="NEXT")
pdf.set_text_color(0)

# ---------------------------------------------------------------- contents
pdf.add_page()
pdf.set_font("body", "B", 15)
pdf.cell(0, 10, "Contents", new_x="LMARGIN", new_y="NEXT")


def contents(doc, outline):
    doc.set_font("body", "", 11)
    for section in outline:
        doc.set_x(doc.l_margin)
        link = doc.add_link(page=section.page_number)
        doc.cell(155, 7.5, section.name, link=link)
        doc.cell(0, 7.5, str(section.page_number), align="R", link=link, new_x="LMARGIN", new_y="NEXT")


pdf.insert_toc_placeholder(contents, pages=1)

# ---------------------------------------------------------------- 1
pdf.h1("1. Problem, motivation and users")
pdf.p("Choosing where to stay is not one search. A traveller has dates, a group size and a budget, wants to be near "
      "particular places, may or may not have a car, and has to decide whether a listing's claims can be trusted. "
      "In practice this means comparing several booking sites, checking each hotel on a map, reading reviews, and "
      "starting again when the budget or plan changes.")
pdf.p("The aim of this project is an application that takes that goal in natural language, works out what is still "
      "unknown, gathers prices, travel times, transport information and review evidence, rejects hotels that do not "
      "fit, explains its ranking, and leaves the final decision to the user. It does not book or pay for anything.")
pdf.h2("Intended users")
pdf.bullets([
    "Students and budget travellers visiting a campus, venue or exam centre, often without a car.",
    "Families or groups who must stay close to specific places and care about cleanliness or noise.",
    "Anyone who wants a short, explained list instead of dozens of search results.",
])

# ---------------------------------------------------------------- 2

pdf.h1("2. Proposed solution and why it is useful")
pdf.p("The user describes the trip to StayScout. It asks for missing details as a checklist, asks what matters "
      "(budget and priorities, in the user's own words if they wish), then plans and runs the work with specialised "
      "agents. The result is about five ranked hotels (more if hotels near a requested place rank lower), each with "
      "photos when the listing has them, the price per night and for the stay, how the group is booked, travel time "
      "to every requested place, the nearest bus stop and metro station (live mode), which requested features the "
      "listing shows, review evidence with citation ids, a score breakdown and a written recommendation. Over-budget "
      "hotels within about 7 km of a requested place are shown separately with the amount by which they exceed the budget.")
pdf.bullets([
    "**Saves manual comparison:** prices, distance, transport and reviews are brought into one view.",
    "**Checks claims:** a listing that says \"quiet\" is rejected when reviews report noise and the user wants quiet.",
    "**Marks gaps openly:** a missing requested feature is flagged on the card and costs points.",
    "**Adapts:** changing the budget or priorities reuses earlier work; changing dates or places discards stale work.",
    "**Keeps the user in control:** trade-offs, priorities, removals and the final export are the user's decisions.",
])

# ---------------------------------------------------------------- 3
pdf.add_page()
pdf.h1("3. System architecture")
pdf.figure("architecture.png", "Figure 1. The LangGraph structure. The diagram script checks its edge list "
           "against the compiled graph before drawing.", width=174)
pdf.p("StayScout is a LangGraph state graph behind a Streamlit interface. All agents communicate through one "
      "shared state object (request, plan, candidate pool, travel times, review analyses, results and trace). A user "
      "action starts the graph at one of three entry points: a **message** goes to Intake, a **button choice or "
      "removal** goes straight to the Planner, and an **approval** goes to the Finalise step. The graph stops "
      "whenever it needs the user, and the next action resumes from the saved state.")

# ---------------------------------------------------------------- 4

pdf.h1("4. Agents and collaboration")
pdf.grid([
    ["Agent", "Responsibility", "Reads", "Produces", "Uses a language model?"],
    ["Intake", "Turns text into a structured request, handles nightly budgets and length of stay, finds missing or implausible details, asks about priorities, discards stale cached work", "Message, current request", "Request, question or go-ahead", "Gemini; rule parser as fallback; rules check its output"],
    ["Planner", "Builds the task list with dependencies, chooses which hotels to examine, picks the next ready task, reuses or skips tasks", "Request, pool, caches", "Plan, current task", "No (rules)"],
    ["Search", "Gets candidate hotels, retries, escalates failure to the user, locates the requested places", "Request", "Hotel pool, coordinates", "No"],
    ["Location", "Travel time from one hotel to each place with provider fallback; after ranking, nearest bus stop and metro station for the shortlist", "Hotel, places, shortlist", "Travel times, transport data", "No"],
    ["Review", "Chooses topics to check, retrieves evidence, judges complaints, fetches live details", "Hotel text, needs", "Cited complaints and positives", "Gemini; keyword rules as fallback"],
    ["Critic", "Applies hard filters, scores, rejects with reasons, asks for more hotels, widens the travel limit or proposes trade-offs", "Travel, reviews, prices", "Shortlist, rejections, options", "No (rules)"],
    ["Advisor", "Writes the recommendation and trade-offs from the shortlist facts", "Shortlist, stated needs", "Advice text", "Gemini; template as fallback"],
], [19, 55, 31, 33, 32], size=8.5)
pdf.p("The agents are not just different prompts. Planner, Search, Location and Critic use no language model, and "
      "each agent depends on another's output: a review is scheduled after the travel time and skipped if the hotel "
      "is too far, the Critic can only judge what Review found, it can send work back to the Planner, and the "
      "Advisor runs only on a finished shortlist.")

# ---------------------------------------------------------------- 5
pdf.h1("5. Retrieval-augmented generation")
pdf.h2("Knowledge base and chunking")
pdf.p("The knowledge base is built per hotel from its description, its policy text and each guest review. Every item "
      "is one chunk with a citation id such as Blue Lagoon Residency#review2. In sample mode the text is synthetic. "
      "In live mode, descriptions come from Google Hotels results and up to 15 review snippets from the Google Hotels "
      "reviews engine; no policy text is collected live.")
pdf.h2("Embedding, storage and retrieval")
pdf.p("Chunks are stored in an in-memory ChromaDB collection with cosine distance. With a Gemini key, embeddings come "
      "from gemini-embedding-001; without one, a hashed bag-of-words vector is used, which matches shared words rather "
      "than meaning. For each hotel the Review agent selects topics (cleanliness and refunds always; noise if the user "
      "wants quiet or the listing claims it; wifi if requested), queries the index with k = 4 and drops matches beyond "
      "a distance threshold (0.45 Gemini, 0.92 hashed).")
pdf.h2("Grounding and references")
pdf.bullets([
    "A complaint is accepted only if it points to a retrieved review chunk. Citations of anything else are discarded.",
    "Rejection reasons and warnings quote the chunk ids, and each hotel card shows the cited text.",
    "A hotel that passes with no review text is labelled \"claims are unverified\".",
    "The Advisor receives only computed shortlist facts and is told to add nothing else. The code check on its reply "
    "is weak: it only confirms that the top-ranked hotel is mentioned. Its wording should be compared with the cards.",
])

# ---------------------------------------------------------------- 6

pdf.h1("6. Tools")
pdf.grid([
    ["Tool", "What it does", "When it is used"],
    ["Hotel search (tools/hotels.py)", "Sample JSON, or SerpApi Google Hotels: searches near up to two requested places and city-wide, with photos. For groups it also prices 2-guest rooms. Saved responses reused for 12 hours", "Search agent when there is no valid pool; Review agent fetches prices and reviews for examined hotels in live mode"],
    ["Maps (tools/maps.py)", "Geocoding and driving time: Google Places and Routes, OpenStreetMap Nominatim and OSRM, or a straight-line estimate", "Search and Location agents; falls back along the chain on failure"],
    ["Public transport (tools/transit.py)", "Rates connectivity from Google Hotels listing data (else OpenStreetMap Overpass); finds the nearest bus stop (2 km) and metro station (8 km), straight line", "Rating during location tasks; nearest stops for the shortlist only; live mode only"],
    ["Price calculator (tools/costs.py)", "Price for the stay. Live prices already cover the booking setup; sample prices are per room, 2 guests per room unless stated", "Planner (eligibility) and Critic (ranking, trade-offs)"],
    ["PDF export (tools/report.py)", "Writes the approved shortlist with prices, score, travel, stops, features, evidence and links", "Finalise step, only after approval"],
], [40, 78, 52], size=8.5)
pdf.p("Agents decide whether to call a tool from the state: cached travel times, review analyses and stop lookups are "
      "not repeated, reviews are not read for hotels beyond the travel limit, and a map provider that has failed is "
      "not retried for later hotels. These decisions are programmed policies, not tool choices made by the language "
      "model.")
pdf.h2("Pricing a group")
pdf.p("Live search results are priced for the number of guests searched. For more than two guests (and no room "
      "preference) StayScout compares **one booking for everyone** with **separate rooms priced for 2 guests each**, "
      "keeps the cheapest, and shows which it is. A card warns the user to confirm that the setup is available; room "
      "availability and capacity are not verified.")

# ---------------------------------------------------------------- 7

pdf.h1("7. Planning, execution and adaptation")
pdf.p("A task has an id, a kind, dependencies, a status (pending, done, skipped or failed) and a note. A new plan "
      "contains search and critic. When search finishes, the Planner adds a locate and a review task for six hotels "
      "within budget: the two nearest first, then the best by an estimated score, plus any hotel already checked "
      "earlier, so that re-ranking does not lose it. It repeatedly runs the first pending task whose dependencies are "
      "met. The Critic then does one of four things: finishes; adds more hotels (until five pass or about ten have "
      "been examined); widens the travel limit from 30 to 60 minutes if nothing passes and the user set no limit, "
      "and says so; or stops and offers trade-offs computed from the data.")
pdf.figure("07_plan.png", "Figure 2. Plan and task status in the running application (sample mode).", width=118)
pdf.h2("Replanning when requirements change")
pdf.grid([
    ["What changes", "What is discarded", "What is reused"],
    ["City, dates or guests", "Hotel pool, travel times, review analyses, removals", "Coordinates (unless the city changed)"],
    ["Places", "Pool, travel times, coordinates, transport", "Review analyses"],
    ["Quiet or amenities", "Review analyses", "Pool, travel times"],
    ["Budget, priorities, travel limit", "Nothing", "Cached work; filtering and ranking are redone"],
], [45, 65, 60])
pdf.h2("Ranking")
pdf.p("Hard filters: budget, the travel limit, two or more noise complaints when quiet is wanted, and hotels the user "
      "removed. Requested features are **not** a filter. Survivors are scored on location (average drive; 40 minutes "
      "or more scores zero), price (margin under budget), guest rating and public transport (Good 100%, Fair 60%, "
      "Weak 20%, unknown 50%). Then 5 points are taken off per review complaint (at most 15), 3 per requested feature "
      "the listing does not show, and 3 for a rating below 3.5. Location never weighs less than 35%, and transport "
      "weighs nothing for a user with their own car.")
cases = [("Budget not stated, balanced", None, None, False), ("Budget tight", "balanced", True, False),
         ("Budget flexible", "balanced", False, False), ("Price ranked first", "price", None, False),
         ("Location then rating", "location>rating", None, False),
         ("Location then rating, own car", "location>rating", None, True)]
pdf.grid([["Weights (%), from ranking.py", "Location", "Price", "Rating", "Transport"]] + [
    [label] + [f"{ranking.weights(order, tight, car)[f]:g}" for f in ranking.FACTORS]
    for label, order, tight, car in cases], [62, 27, 27, 27, 27])
pdf.p("An order named by the user overrides the budget defaults. Hotels within about 7 km (estimated road distance) "
      "of a requested place that pass the filters but rank below the top five are appended (at most three).")

# ---------------------------------------------------------------- 8
pdf.h1("8. Human-in-the-loop")
pdf.grid([
    ["Point", "What the user decides", "Effect"],
    ["Missing or implausible details", "Fills the checklist, corrects dates or budget", "Planning does not start until complete"],
    ["Preferences", "Describes needs, picks budget and priority buttons, or re-ranks later", "Changes ranking weights"],
    ["No hotel qualifies", "Raise budget, allow longer travel, accept noise, or type a change", "Plan is rebuilt with that choice"],
    ["Search failure", "Retry", "Search runs again"],
    ["Shortlist", "Removes a hotel, re-ranks, ticks which to keep", "A removed hotel is replaced if another qualifies"],
    ["Approval", "Presses Approve and export PDF", "Only then is the file written"],
], [43, 72, 55])
pdf.p("The only action with an effect outside the session is writing the PDF, and the Finalise step refuses to run "
      "unless the state is awaiting approval and at least one hotel is selected. There is no booking or payment "
      "function. Two things happen without asking: SerpApi calls use the user's search quota, and the 30 minute "
      "default limit widens to 60 when nothing qualifies (this is announced).")
pdf.figure("08_approved.png", "Figure 3. After approval the PDF can be downloaded.", width=115)

# ---------------------------------------------------------------- 9
pdf.h1("9. Failure handling")
pdf.grid([
    ["Failure", "Behaviour"],
    ["Hotel search", "Tried twice, then the user is asked. Nothing is substituted silently."],
    ["Map provider", "Each provider tried twice, then the next: Google, OpenStreetMap, estimate. The source is recorded with every travel time and printed in the exported PDF."],
    ["Review or price detail lookup", "Noted in the trace; the text already held is used."],
    ["Public transport rating lookup", "Shown as unavailable and scored as neutral (50%)."],
    ["Nearest bus and metro lookup", "Shown as \"could not be checked\", never as \"none nearby\"; tried again on a later run."],
    ["Gemini busy, retired or erroring", "Backup models are tried, then offline rules, keyword judging and a template recommendation."],
    ["Unknown place", "The user is asked for a different place."],
], [48, 122])

# ---------------------------------------------------------------- 10
pdf.h1("10. Technologies and implementation")
pdf.grid([
    ["Component", "Technology"],
    ["Language", "Python 3.14"],
    ["Agent graph", "LangGraph 1.2.25"],
    ["Vector store", "ChromaDB 1.5.9"],
    ["Language model and embeddings", "Google Gemini through google-genai 3.7.0 (gemini-3.8-flash; backups gemini-3.5-flash and gemini-3.5-flash-lite; gemini-embedding-001)"],
    ["Interface", "Streamlit 1.68.0"],
    ["Data and services", "SerpApi (Google Hotels, including listing photos), OpenStreetMap Nominatim, OSRM, Overpass; Google Maps Platform (code written, not tested)"],
    ["Other", "requests 2.34.2, python-dotenv 1.2.4, fpdf2 2.9.0, pytest 9.2.0"],
], [48, 122])
pdf.h2("Interface")
pdf.p("The page opens with the list of required details. The conversation stays on screen; the sidebar shows the trip "
      "and the current weights. Each hotel is a card (photos, price per night and total, rating, match score, "
      "distances, bus and metro, requested features, booking setup, warnings, and expandable prices, reviews and score "
      "breakdown). Over-budget hotels appear as smaller cards. The plan, task status and agent trace are visible, and "
      "developer tools can simulate failures.")
pdf.h2("Code layout")
pdf.mono([
    "app.py                 StayScout interface: chat, hotel cards, plan, trace, approval",
    ".streamlit/            interface theme",
    "hotelagent/graph.py    graph wiring and the four user actions",
    "hotelagent/agents/     intake, planner, search, location, review, critic, advisor",
    "hotelagent/tools/      hotels, maps, transit, costs, report",
    "hotelagent/rag.py      per-hotel ChromaDB index and embeddings",
    "hotelagent/ranking.py  factor weights and scoring",
    "hotelagent/llm.py      Gemini wrapper with backup models",
    "data/                  synthetic sample hotels (scripts/make_sample_data.py)",
    "tests/                 scenario tests",
])
pdf.h2("Running it locally (the project is not deployed)")
pdf.mono([
    "python -m venv .venv",
    ".venv\\Scripts\\python.exe -m pip install -r requirements.txt",
    "copy .env.example .env",
    ".venv\\Scripts\\python.exe -m streamlit run app.py",
    ".venv\\Scripts\\python.exe -m pytest -q",
])
pdf.p("The default settings use synthetic data and need no keys. Live results need DATA_MODE=live, "
      "MAPS_PROVIDER=osm and Gemini and SerpApi keys in .env, which is excluded from the repository.")

# ---------------------------------------------------------------- 11

pdf.h1("11. Screenshots")
pdf.p("All screenshots are of the running application. Figures 4 to 9 and 13 use **sample mode** with offline rules: "
      "every hotel, price, review and booking site in them is fictional, so there are no photos or stop data. Figures "
      "10 to 12 use **live mode** (Gemini, OpenStreetMap) with hotel data from previously saved SerpApi responses; "
      "names and photos there come from Google Hotels listings.")
pdf.figure("01_welcome.png", "Figure 4. The opening screen states what is required.", width=130)
pdf.figure("02_checklist.png", "Figure 5. Incomplete request: what is known and what is still needed.", width=112)
pdf.figure("03_preferences.png", "Figure 6. The ranking factors are explained before the user is asked what matters.", width=112)
pdf.figure("05_card.png", "Figure 7. A sample hotel card: a requested gym is not shown by the listing and is flagged.", width=108)
pdf.figure("06_rejected.png", "Figure 8. Conflicting information: the listing claims quiet, the reviews report noise.", width=130)
pdf.figure("09_tradeoffs.png", "Figure 9. A budget of 2000 produces a trade-off and shows over-budget hotels nearby.", width=100)
pdf.figure("live_overview.png", "Figure 10. Live mode: trip summary, weights for a user with a car, and the recommendation.", width=150)
pdf.figure("live_card.png", "Figure 11. Live hotel card: photos, group booking setup, nearest stops and warnings.", width=108)
pdf.figure("live_filtered.png", "Figure 12. Live cards for nearby hotels filtered out on budget.", width=95)
pdf.figure("10_search_failure.png", "Figure 13. Simulated search outage (sample mode): the system stops and asks.", width=112)

# ---------------------------------------------------------------- 12

pdf.h1("12. Execution traces")
pdf.p("These are copied from evaluation runs by the report script. Long entries are shortened.")
pdf.h2("12.1 Full request with conflicting information (sample mode)")
pdf.mono(trace(SC["full"]))
pdf.h2("12.2 Changed budget, then changed dates (sample mode)")
pdf.p("First request omitted here (same as 12.1).")
pdf.mono(trace(SC["changing"][1:], limit=8))
pdf.h2("12.3 Impossible budget: trade-off, widened limit, second trade-off (sample mode)")
pdf.mono(trace(SC["impossible"]))
pdf.h2("12.4 Map providers failing (sample mode, simulated)")
pdf.mono(trace(SC["maps_fail"], limit=9, keep={"Planner", "Search", "Location"}))
pdf.h2("12.5 Live conversation: Dubai")
pdf.p("Gemini and OpenStreetMap services were called live. Hotel, price and review data came only from saved SerpApi "
      f"responses; no new SerpApi call was made, so {LIVE['blocked_in_dubai']} detail lookups with no saved response "
      "failed. A real bus and metro lookup failure also occurred.")
last = LIVE["steps"][-1]
pdf.mono(trace(LIVE["steps"][:2], limit=4))
pdf.mono(trace(LIVE["steps"][2:], limit=14))
pdf.p("Later entries of the same step:")
pdf.mono([f"[{t['agent']}] {t['message']}" for t in last["new_trace"]
          if any(w in t["message"] for w in ("Sending", "Shortlist of", "Bus and metro", "recommendation using"))])
pdf.grid(shortlist(last), [12, 78, 22, 16, 42], size=8.5)
pdf.p("Recommendation written by the Advisor, verbatim apart from formatting:")
pdf.mono([line for line in last["advice"].split("\n") if line.strip()])
pdf.h2("12.6 Live request: a group of four in Goa")
pdf.mono(trace(LIVE["goa"], limit=40))
pdf.grid([["Rank", "Hotel", "Total (Rs)", "Score", "Booking setup priced"]] + [
    [i, r["name"], r["total"], r["score"], r["setup"]] for i, r in enumerate(LIVE["goa"][-1]["results"], 1)],
    [12, 60, 20, 14, 64], size=8.5)

# ---------------------------------------------------------------- 13

pdf.h1("13. Evaluation")
pdf.h2("13.1 Method")
pdf.p("Three kinds of check were run: the automated tests (41 passed, offline), a scripted evaluation of the "
      "scenarios below (docs/eval.py, offline on synthetic data), and two live conversations. The synthetic data was "
      "written for this project with deliberately planted problems, so offline results show that the mechanisms work, "
      "not how accurate the system is on real hotels.")
full, changing, imposs, approval = SC["full"][0], SC["changing"], SC["impossible"], SC["approval"]
widen, car, rerank = SC["widen"][-1], SC["own_car"][-1], SC["rerank"]
located = lambda step: sum(t["kind"] == "locate" for t in step["tasks"])
pdf.h2("13.2 Scenario results")
pdf.grid([
    ["Scenario", "Expected", "Observed", "Verdict"],
    ["Listing contradicts reviews", "Reject the false quiet claim", f"{len(full['results'])} ranked; {full['rejected'][0]['name']} rejected citing three noise reviews", "Pass"],
    ["Incomplete information over six turns", "Ask for each gap, then continue", f"Checklist shrank turn by turn, then asked about preferences; ended with {len(SC['incomplete'][-1]['results'])} ranked hotels", "Pass"],
    ["Budget raised to 20000", "Reuse earlier work", f"{reused(changing[1])} tasks reused", "Pass"],
    ["Dates changed", "Discard stale results", f"{reused(changing[2])} tasks reused; all redone" + (". A stay-length note appeared" if changing[2]["request"].get("note") else "; no stray stay-length note"), "Partial" if changing[2]["request"].get("note") else "Pass"],
    ["Nightly budget, stay length given later", "Keep the nightly amount", f"Total became Rs {SC['nightly'][-1]['request']['budget']} for 4 nights at Rs 8000", "Pass"],
    ["Stated 4 days, dates give 3 nights", "Point out the conflict", "Used the dates and showed a note", "Pass"],
    ["User has own car", "Ignore transport", f"Transport weight set to 0; {len(car['results'])} ranked", "Pass"],
    ["Requested pool and gym", "Flag, do not filter", f"{len(SC['missing_features'][0]['results'])} ranked; missing features flagged", "Pass"],
    ["Nothing within 30 minutes", "Widen and say so", f"Widened to 60 minutes: {widen['results'][0]['name']}, {list(widen['results'][0]['travel'].values())[0]} min", "Pass"],
    ["Budget of 2000 (too low)", "Offer a way forward", f"Offered: {'; '.join(imposs[0]['options'])}. After choosing it the limit widened, the hotel was rejected for noise and a second question followed", "Partial"],
    ["Re-rank three times", "Keep checked hotels", f"Hotels compared grew from {located(rerank[0])} to {located(rerank[-1])}; none was dropped", "Pass"],
    ["Search outage", "Retry, then ask", "Failed twice, asked, succeeded after retry", "Pass"],
    ["Google and OSM maps down", "Fall back", "Fell back to the estimate and still produced the shortlist", "Pass"],
    ["Review detail lookup down", "Continue and say so", "Noted per hotel. In sample mode held text is complete, so results were unchanged", "Pass (limited)"],
    ["Unknown place", "Ask, then recover", "Asked for another place and completed", "Pass"],
    ["City without sample data", "Say so", "Reported no hotels and asked for another city", "Pass"],
    ["Remove top hotel, then approve", "Replace, export only on approval", f"{reused(approval[1])} tasks reused, a replacement shown, PDF written after approval", "Pass"],
], [42, 35, 74, 19], size=8.5)
pdf.h2("13.3 Preferences change the outcome")
pdf.p("The same request (Goa, near Baga Beach, budget 12000) with the two budget answers:")
pdf.grid([["Rank", "Budget tight", "Score", "Budget flexible", "Score"]] + [
    [i + 1, a["name"], a["score"], b["name"], b["score"]]
    for i, (a, b) in enumerate(zip(SC["tight"][0]["results"], SC["flexible"][0]["results"]))], [14, 62, 16, 62, 16])
pdf.p("With a tight budget the first four scores are within one point of each other, so that order is fragile. "
      "Sample mode has no public transport data, so transport scores are neutral there.")
pdf.h2("13.4 Review evidence and request parsing")
ret = RESULTS["retrieval"]
passed = sum(r["ok"] for r in RESULTS["parser"])
pdf.p(f"**Planted complaints:** across all {ret['hotels']} synthetic hotels the offline Review agent found "
      f"{ret['found']} of {ret['planted']} planted complaints with {ret['false_positives']} false positives. This is "
      "an optimistic figure: the keyword rules and the data were written together, and with at most four reviews per "
      "hotel it hardly tests retrieval.")
pdf.p(f"**Offline Intake:** {passed} of {len(RESULTS['parser'])} casual phrasings were understood. This shows why a "
      "language model is used when available.")
pdf.grid([["Input", "Offline result"]] + [[r["text"], "correct" if r["ok"] else "missed"] for r in RESULTS["parser"]],
         [120, 50], size=8.5)
pdf.p("**Guards on interpretation.** A priority, budget tightness, requested feature or quiet wish returned by the "
      "model is accepted only if the message contains related words; \"own car\" phrases set the transport weight to "
      "zero unless negated. The priority and car guards were probed directly:")
pdf.grid([["Message", "Model's priority", "Model's tight budget"]] + [
    [r["text"], "kept" if r["priority_kept"] else "dropped", "kept" if r["tight_kept"] else "dropped"]
    for r in RESULTS["probe"]["kept"]], [110, 30, 30], size=8.5)
pdf.grid([["Message", "Transport ignored?", "Correct?"]] + [
    [r["text"], "yes" if r["transport_zeroed"] else "no", "yes" if r["transport_zeroed"] == r["expected"] else "no"]
    for r in RESULTS["probe"]["car"]], [110, 30, 30], size=8.5)
pdf.p("The first guard errs on the side of caution: it can drop a real preference (the student message), after which "
      "the user is asked. In the second table, a negation cancels a car phrase only when it applies to it directly. "
      "Unusual phrasings outside these may still be misread.")
pdf.h2("13.5 Live runs")
times = [s["seconds"] for s in LIVE["steps"]]
goa = LIVE["goa"][-1]
rooms = sum("rooms x" in r["setup"] for r in goa["results"])
pdf.grid([
    ["Observation", "Detail"],
    ["Latency", f"Dubai: {times[0]:.0f} s, {times[1]:.0f} s and {times[2]:.0f} s for the three messages. Goa: {goa['seconds']:.0f} s. Slow steps were not profiled."],
    ["Invented preferences (earlier defect)", "The second Dubai message, which previously made Gemini invent a priority, now leads to the budget question. Verified in this run."],
    ["Described needs", "\"Student, no car, saving money\" set price then transport and a tight budget."],
    ["Saved responses only", f"{LIVE['blocked_serpapi_calls']} detail lookups had no saved response, so those hotels show no reviews and are labelled unverified. In normal use they would be requested."],
    ["Transport failure", "In Dubai the bus and metro lookup failed with an HTTP error and the results said it could not be checked. It succeeded in Goa."],
    ["Flag, not filter", f"The Dubai top pick ({last['results'][0]['name']}) does not list the requested wifi and had no review text. Both were flagged."],
    ["Group pricing", f"In Goa, {rooms} of {len(goa['results'])} shortlisted hotels were cheapest as separate rooms, the rest as one booking for four. Availability is unconfirmed."],
    ["Thin ratings", f"{goa['results'][0]['name']} ranked first with a 5/5 rating and only 3 review snippets."],
    ["Filtered-out list", f"All hotels listed were within 7 km: {len(last['nearby'])} in Dubai ({min(last['nearby'][0]['km'].values())} km) and {len(goa['nearby'])} in Goa (furthest {max(min(n['km'].values()) for n in goa['nearby'])} km). An earlier run had listed Dubai hotels up to 19 km away."],
    ["Requested features", f"The Goa run kept exactly the features asked for: {', '.join(goa['request']['amenities'])}. An earlier screenshot run had added parking."],
    ["Unverified data", "Whether taxes are included was unknown for the live offers, and was flagged."],
], [48, 122], size=8.5)
pdf.h2("13.6 Defects reported by the user during use, now fixed")
pdf.grid([
    ["Defect", "Fix", "Checked by"],
    ["Far-away hotels were recommended", "Default limit of 30 minutes, widened to 60 only if nothing qualifies; location weight at least 35%", "Automated tests"],
    ["Group prices were doubled", "Prices already covering the party are no longer multiplied by rooms", "Automated test"],
    ["Only a single unit for four guests was priced", "Separate 2-guest rooms are priced too and compared", "Automated test and live run"],
    ["Preferences the user never stated skipped the questions", "Model-supplied preferences need supporting words", "Automated test and live run"],
    ["The app crashed on chat history stored in an older form", "Old entries are converted when the page loads", "Code reading only"],
], [62, 76, 32], size=8.5)
pdf.h2("13.7 Defects found while preparing this report, now fixed")
pdf.grid([
    ["Defect", "Fix", "Checked by"],
    ["\"I don't have my own car\" was read as having a car", "Negated car phrases keep transport in the ranking", "Automated test and probe (13.4)"],
    ["After a date change the app claimed the user had mentioned a number of nights", "Only a stay length actually typed is compared", "Automated test and scenario run"],
    ["The filtered-out list included distant hotels", "Only hotels within about 7 km of a requested place are listed (at most 12)", "Automated test and live run"],
    ["An unrelated earlier negation cancelled \"we have our own car\"", "Negation must apply directly to the car phrase", "Automated test and probe (13.4)"],
    ["The model added features the user had not asked for", "A feature changes only if the message names it", "Automated test and direct probe with a stubbed model"],
], [62, 70, 38], size=8.5)
pdf.h2("13.8 Other defects fixed during development")
pdf.bullets([
    "The Planner could stop without running the Critic when all remaining tasks were cached or skipped.",
    "Dates and amounts typed next to place names were read as part of the place.",
    "The live search asked only for hotels in the city and missed a hotel inside the requested area.",
    "Saved search responses failed to load on Windows because of a text encoding mismatch.",
])
# ---------------------------------------------------------------- 14
pdf.h1("14. Why this is more than a chatbot or a fixed workflow")
pdf.grid([
    ["Need", "Single chatbot", "Fixed pipeline", "This system (evidence)"],
    ["Missing details", "May guess", "Fails or uses defaults", "Asks with a checklist (13.2)"],
    ["Prices and distances", "May invent them", "Fetches once", "Computed by tools, not by the model"],
    ["Too few good hotels", "Answers anyway", "Returns short list", "Critic adds tasks, widens the limit or offers trade-offs"],
    ["Changed requirement", "Re-answers from chat text", "Reruns everything", "Invalidates only stale work"],
    ["Tool failure", "No tools", "Stops", "Retries, falls back or asks"],
    ["Unsupported claims", "Often repeated", "Not checked", "Checked against cited reviews"],
    ["External action", "None or unchecked", "Automatic", "Gated by approval"],
], [36, 36, 36, 62], size=8.5)
pdf.p("The order of work is not fixed: the number of hotels examined, whether reviews are read, whether the Critic "
      "sends the plan back, and whether the run ends in a question, trade-off or shortlist all depend on intermediate "
      "results. It should also be said plainly that this control logic is rule-based. The language model interprets "
      "language, judges review text and writes advice; it does not invent plans or choose tools freely. This makes "
      "behaviour predictable and testable, at the cost of flexibility.")

# ---------------------------------------------------------------- 15

pdf.h1("15. Limitations and possible improvements")
pdf.grid([
    ["Limitation", "Possible improvement"],
    ["Car ownership is read with text patterns, so unusual phrasings may be misread", "Confirm with the user when unsure"],
    ["Live transport points mostly use public transport time to the airport; bus and metro distances are straight lines and do not affect the score", "Transit routes to the user's places"],
    ["The free OpenStreetMap transport servers can fail", "A paid or self-hosted service"],
    ["Google Maps integration is written but has never been run with a key", "Test with a restricted key"],
    ["Driving times ignore live traffic; the offline estimate ignores roads", "Traffic-aware routing"],
    ["Room availability and capacity are not confirmed; the separate-rooms price assumes enough such rooms can be booked", "Room-level availability"],
    ["Only the first page of each search is read and about ten hotels are examined", "Pagination within a request budget"],
    ["Missing requested features only lower the score, so a top pick may lack one", "Let the user mark features as essential"],
    ["Ratings are not weighted by the number of reviews", "Use review counts"],
    ["Guards on model output rely on keywords and do not cover every field", "Validate or confirm all extracted fields"],
    ["Trade-off suggestions ignore the other filters, so a first choice may not be enough", "Suggest only changes that yield a result"],
    ["Several scores can be almost identical", "Show ties and what separates them"],
    ["Advisor output is only weakly verified", "Check every number and name against the shortlist"],
    ["Live searches can take minutes and use a limited quota; taxes are unknown and prices change", "Parallel lookups, price re-check before approval"],
    ["Offline parser handles only common phrasings; sample data covers Goa only", "Broader data and parser tests"],
    ["No question answering about a shortlisted hotel; state is lost on restart", "A question-answering agent and persistent state"],
    ["Evaluation is scripted and small, with no user study", "Real queries, labelled review data and user feedback"],
], [100, 70], size=7.8)
pdf.p("**Responsible use:** requests are sent to third-party services (Gemini, SerpApi, OpenStreetMap). Free-tier "
      "model inputs may be used by the provider, so personal details should not be entered. The public "
      "OpenStreetMap servers are suitable only for light use. Prices and availability must be checked on the booking "
      "site.")

# ---------------------------------------------------------------- 16
pdf.h1("16. Acknowledgements")
pdf.bullets([
    "**Libraries:** LangGraph and LangChain core, ChromaDB, Streamlit, google-genai, requests, python-dotenv, fpdf2, pytest; Pillow, Playwright and pypdfium2 for this report.",
    "**Models:** Google Gemini (generation) and gemini-embedding-001 (embeddings).",
    "**Services:** SerpApi Google Hotels and Google Hotels Reviews; Google Maps Platform (Places and Routes APIs, untested); OpenStreetMap data (ODbL) through Nominatim, the OSRM demo server and Overpass API servers.",
    "**Data:** the sample hotels, reviews and booking sites are synthetic and generated by scripts/make_sample_data.py. Live hotel names, prices, photos and review text come from Google Hotels listings through SerpApi and belong to their respective owners.",
    "**AI assistance:** the code, tests, evaluation scripts and this report were developed with Claude Code (Anthropic) working at the author's direction.",
])

pdf.output(str(DOCS / "report.pdf"))
print("pages:", pdf.page_no())
