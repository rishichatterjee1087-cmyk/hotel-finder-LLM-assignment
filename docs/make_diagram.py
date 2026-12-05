"""Draws docs/assets/architecture.png. The edges are checked against the compiled LangGraph first."""
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DOCS = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(os.environ.get("EVAL_ROOT") or DOCS.parent)))
from hotelagent.graph import GRAPH  # noqa: E402

EXPECTED = {("__start__", "intake"), ("__start__", "planner"), ("__start__", "finalise"),
            ("intake", "planner"), ("intake", "__end__"), ("planner", "search"), ("planner", "location"),
            ("planner", "review"), ("planner", "critic"), ("planner", "__end__"), ("search", "planner"),
            ("search", "__end__"), ("location", "planner"), ("location", "__end__"), ("review", "planner"),
            ("review", "__end__"), ("critic", "planner"), ("critic", "stations"), ("critic", "__end__"), ("stations", "advisor"),
            ("advisor", "__end__"), ("finalise", "__end__")}
actual = {(e.source, e.target) for e in GRAPH.get_graph().edges}
assert actual == EXPECTED, f"graph changed: extra {actual - EXPECTED}, missing {EXPECTED - actual}"

W, H = 1800, 1330
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
font = lambda size, bold=False: ImageFont.truetype(f"C:/Windows/Fonts/{'arialbd' if bold else 'arial'}.ttf", size)

INK, LINE = "#1f2933", "#52606d"
AGENT, TOOL, USER, END = ("#dbeafe", "#1d4ed8"), ("#f3f4f6", "#6b7280"), ("#fef3c7", "#b45309"), ("#dcfce7", "#15803d")


def box(x, y, w, h, title, sub=(), style=AGENT):
    d.rounded_rectangle([x, y, x + w, y + h], 14, fill=style[0], outline=style[1], width=3)
    lines = [(title, font(28, True))] + [(s, font(21)) for s in sub]
    total = 34 + 26 * len(sub)
    cy = y + (h - total) / 2
    for i, (text, f) in enumerate(lines):
        d.text((x + w / 2, cy), text, font=f, fill=INK, anchor="ma")
        cy += 34 if i == 0 else 26


def arrow(points, label="", at=None, color=LINE, both=False):
    d.line(points, fill=color, width=3, joint="curve")
    ends = [(points[-2], points[-1])] + ([(points[1], points[0])] if both else [])
    for (x1, y1), (x2, y2) in ends:
        dx, dy = x2 - x1, y2 - y1
        n = (dx * dx + dy * dy) ** 0.5 or 1
        ux, uy = dx / n, dy / n
        d.polygon([(x2, y2), (x2 - 16 * ux - 8 * uy, y2 - 16 * uy + 8 * ux),
                   (x2 - 16 * ux + 8 * uy, y2 - 16 * uy - 8 * ux)], fill=color)
    if label:
        f = font(20)
        left, top, right, bottom = d.textbbox(at, label, font=f, anchor="mm")
        d.rectangle([left - 6, top - 4, right + 6, bottom + 4], fill="white")
        d.text(at, label, font=f, fill=INK, anchor="mm")


box(560, 20, 680, 100, "User (Streamlit interface)", ["message  /  button choice  /  approve or remove"], USER)
box(80, 215, 420, 130, "Intake agent", ["parse request, find gaps,", "ask about budget and priorities"])
box(690, 215, 420, 130, "Planner", ["task list with dependencies,", "decides the next task"])
box(1300, 215, 420, 130, "Finalise step", ["runs only on approval,", "writes the PDF"])
box(60, 520, 360, 120, "Search agent", ["candidate hotels"])
box(480, 520, 360, 120, "Location agent", ["travel time, transport"])
box(900, 520, 360, 120, "Review agent", ["retrieve and judge evidence"])
box(1380, 520, 360, 120, "Critic", ["filter, rank, replan"])
box(1380, 750, 360, 115, "Bus and metro step", ["Location agent, shortlist only"])
box(1380, 960, 360, 115, "Advisor agent", ["written recommendation"])
box(60, 770, 360, 115, "Hotel search tool", ["SerpApi / sample JSON"], TOOL)
box(480, 770, 360, 115, "Maps + transport tools", ["Google / OSM / estimate, Overpass"], TOOL)
box(900, 770, 360, 115, "RAG index (ChromaDB)", ["+ review detail lookup"], TOOL)
box(60, 960, 360, 115, "Price calculator", ["used by Planner and Critic"], TOOL)
box(480, 960, 360, 115, "Gemini API (optional)", ["Intake, Review, Advisor,", "embeddings"], TOOL)
box(900, 960, 360, 115, "PDF export tool", ["used by Finalise only"], TOOL)
box(560, 1135, 680, 100, "Stop and return to the user", ["missing info / preference / trade-off / approval / done"], END)

arrow([(700, 120), (330, 213)], "action = message", (470, 158))
arrow([(900, 120), (900, 213)], "action = replan", (900, 166))
arrow([(1100, 120), (1470, 213)], "action = approve", (1330, 158))
arrow([(500, 280), (688, 280)], "complete", (594, 258))
for x, tx in [(240, 730), (660, 830), (1080, 970), (1560, 1070)]:
    arrow([(tx, 347), (tx, 430), (x, 430), (x, 518)], both=True)
d.rectangle([640, 392, 1160, 420], fill="white")
d.text((900, 406), "dispatch the ready task  /  return the result", font=font(20), fill=INK, anchor="mm")
d.text((1485, 405), "Critic: more hotels, or wider limit", font=font(20), fill=INK, anchor="mm")
arrow([(1560, 642), (1560, 748)], "shortlist ready", (1560, 696))
arrow([(1560, 867), (1560, 958)])
for x in (240, 660, 1080):
    arrow([(x, 642), (x, 768)], color="#9ca3af", both=True)
d.text((900, 1262), "Intake, Planner, Search, Location, Review, Critic, Advisor and Finalise can each end the run here "
       "(arrows omitted for clarity).", font=font(21), fill=LINE, anchor="ma")
d.text((900, 1294), "All agents read and write one shared state object; the next user action starts the graph again with it.",
       font=font(21), fill=LINE, anchor="ma")
(DOCS / "assets").mkdir(exist_ok=True)
img.save(DOCS / "assets" / "architecture.png")
print("diagram written; graph edges verified")
