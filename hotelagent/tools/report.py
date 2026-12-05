"""Tool 4: PDF export. Only the graph's finalise step calls it, after the user approves."""
import re

from fpdf import FPDF
from .. import config


def _safe(text):
    # the built-in PDF font only covers Latin text: label other scripts instead of printing question marks
    text = re.sub(r"[Ͱ-῿⺀-﫿](?:[Ͱ-῿⺀-﫿 ]*[Ͱ-῿⺀-﫿])?",
                  "(local-language name)", str(text))
    return text.replace("₹", "Rs ").encode("latin-1", "replace").decode("latin-1")


def write_pdf(req, picks):
    pdf = FPDF()
    pdf.add_page()

    def line(text, size=11, bold=False):
        pdf.set_font("Helvetica", "B" if bold else "", size)
        pdf.multi_cell(0, 6, _safe(text), new_x="LMARGIN", new_y="NEXT")

    line("Hotel shortlist", 16, True)
    line(f"{req['city'].title()}, {req['check_in']} to {req['check_out']}, {req['guests']} guest(s)")
    if config.get("DATA_MODE", "sample") != "live":
        line("SAMPLE DATA: these hotels, prices and reviews are fictional.", bold=True)
    for number, p in enumerate(picks, 1):
        pdf.ln(3)
        line(f"{number}. {p['name']}", 16, True)
        line(f"Price: Rs {p['per_night']} per night, Rs {p['best']['total']} for {p['nights']} nights, on {p['best']['site']}", 11, True)
        line("Score: " + str(p["score"]) + " / 100")
        for place, t in p["travel"].items():
            line(f"{place.title()}: {t['km']} km, {t['minutes']} min ({t['source']})")
        for text in p.get("stop_lines", []):
            line(text)
        for name, has in p.get("features", {}).items():
            line(f"{name.capitalize()}: {'yes' if has else 'not confirmed'}")
        for e in p["evidence"]:
            line(f"[{e['ref']}] {e['text']}")
        line(f"Link: {p['best']['link']}")
    out = config.ROOT / "output"
    out.mkdir(exist_ok=True)
    path = out / "shortlist.pdf"
    pdf.output(str(path))
    return str(path)
