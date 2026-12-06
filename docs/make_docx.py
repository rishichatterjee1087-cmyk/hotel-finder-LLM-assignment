"""Builds an editable docs/report.docx from the same content as the PDF (needs: pip install python-docx).

Running this again overwrites report.docx, so save your edited copy under another name.
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

DOCS = Path(__file__).resolve().parent
OUT = DOCS / "report.docx"


def shade(element, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    element.append(shd)


class DocxReport:
    def __init__(self):
        self.doc = Document()
        section = self.doc.sections[0]
        section.page_width, section.page_height = Mm(210), Mm(297)
        section.left_margin = section.right_margin = Mm(18)
        section.top_margin = section.bottom_margin = Mm(16)
        for name, size, colour in [("Normal", 10.5, None), ("Heading 1", 15, "1D4ED8"), ("Heading 2", 11.5, "000000"),
                                   ("List Bullet", 10.5, None)]:
            style = self.doc.styles[name]
            style.font.name, style.font.size = "Arial", Pt(size)
            fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
            for key in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                fonts.set(qn(key), "Arial")
            for key in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
                fonts.attrib.pop(qn(key), None)
            if colour:
                style.font.color.rgb = RGBColor.from_string(colour)
        section.different_first_page_header_footer = True
        self._footer(section.footer.paragraphs[0])
        self.font, self.colour, self.gap, self.toc, self.headings = ("", 10.5), None, 0, None, []

    def _footer(self, paragraph):
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run("StayScout, an agentic hotel finder  |  Rishi Chatterjee, 2024A7PS0604U  |  page ")
        run.font.size = Pt(8)
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        paragraph._p.append(field)

    # ---- the few drawing calls the generator makes directly (cover and contents title)
    def set_font(self, family, style="", size=10.5):
        self.font = (style, size)

    def set_text_color(self, r, g=None, b=None):
        self.colour = None if g is None else RGBColor(r, g, b)

    def ln(self, height=0):
        self.gap += height

    def cell(self, w, h, text, align="L", **kwargs):
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if align == "C" else WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.space_before = Mm(self.gap)
        paragraph.paragraph_format.space_after = Pt(2)
        self.gap = 0
        run = paragraph.add_run(text)
        run.bold, run.font.size = "B" in self.font[0], Pt(self.font[1])
        if self.colour is not None:
            run.font.color.rgb = self.colour

    multi_cell = cell

    def add_page(self):
        if self.doc.paragraphs:
            self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        self.gap = 0

    # ---- content
    def _rich(self, paragraph, text):
        for i, part in enumerate(re.split(r"\*\*", str(text))):
            if part:
                paragraph.add_run(part).bold = bool(i % 2)

    def h1(self, title):
        self.headings.append(title)
        self.doc.add_heading(title, 1)

    def h2(self, title):
        self.doc.add_heading(title, 2)

    def p(self, text):
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self._rich(paragraph, text)

    def bullets(self, items):
        for item in items:
            self._rich(self.doc.add_paragraph(style="List Bullet"), item)

    def grid(self, rows, widths, size=9):
        table = self.doc.add_table(rows=len(rows), cols=len(widths))
        table.style = "Table Grid"
        table.autofit = False
        scale = 174 / sum(widths)
        for r, (row, cells) in enumerate(zip(rows, (t.cells for t in table.rows))):
            for value, width, cell in zip(row, widths, cells):
                cell.width = Mm(width * scale)
                run = cell.paragraphs[0].add_run(clean(value))
                run.font.size, run.bold = Pt(size), r == 0
                cell.paragraphs[0].paragraph_format.space_after = Pt(0)
                if r == 0:
                    shade(cell._tc.get_or_add_tcPr(), "DBEAFE")
        header = OxmlElement("w:tblHeader")  # repeat the heading row on each page
        table.rows[0]._tr.get_or_add_trPr().append(header)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)

    def mono(self, lines):
        paragraph = self.doc.add_paragraph()
        shade(paragraph._p.get_or_add_pPr(), "F4F5F7")
        run = paragraph.add_run("\n".join(clean(line) for line in lines))
        run.font.name, run.font.size = "Consolas", Pt(8)

    def figure(self, name, caption, width=170):
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.keep_with_next = True
        picture = paragraph.add_run().add_picture(str(DOCS / "assets" / name), width=Mm(min(width, 172)))
        if picture.height > Mm(235):  # keep tall screenshots on one page
            picture.width, picture.height = int(picture.width * Mm(235) / picture.height), Mm(235)
        line = self.doc.add_paragraph()
        line.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = line.add_run(caption)
        run.italic, run.font.size, run.font.color.rgb = True, Pt(9), RGBColor(90, 98, 110)

    def insert_toc_placeholder(self, render, pages=1):
        self.toc = self.doc.add_paragraph()
        self.add_page()

    def output(self, _path):
        self.toc.add_run("\n".join(self.headings)).font.size = Pt(11)
        self.doc.core_properties.title = "StayScout, an agentic hotel finder - technical documentation"
        self.doc.core_properties.author = "Rishi Chatterjee"
        self.doc.save(OUT)

    def page_no(self):
        return "set by Word"

    # page layout settings that only apply to the PDF
    def _ignore(self, *args, **kwargs):
        pass

    set_margins = set_auto_page_break = add_font = set_fallback_fonts = set_title = set_author = _ignore


source = (DOCS / "make_report.py").read_text(encoding="utf-8")
assert source.count('pdf = Report(format="A4")') == 1
source = source.replace('pdf = Report(format="A4")', "pdf = DocxReport()")
space = {"__name__": "report_source", "__file__": str(DOCS / "make_report.py")}
space["DocxReport"] = DocxReport
sys.dont_write_bytecode = True
# the table and trace helpers use clean(), which the generator defines
exec("def clean(text):\n    return str(text).replace('✅', '[have]').replace('❌', '[need]').replace('**', '')", globals())
exec(compile(source, "make_report.py", "exec"), space)
print("written:", OUT)
