"""Builds the Word user manuals (Turkish and English) from manual_content.py.

    py -3 tools/manual/build_manual.py            -> docs/manual/myFoam-Kilavuz-TR.docx, myFoam-Manual-EN.docx

Layout: plain academic report. Times New Roman 12 pt throughout, black text only, justified body text with 1.5 line
spacing, numbered headings in bold, three-line tables, figure captions below figures and table captions above
tables, page numbers in the footer, no colour, shading or decorative rules. The table of contents is a Word field;
tools/manual/finish_docx.ps1 fills it (or Word asks to update it on opening).
"""
import os
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import manual_content as MC  # noqa: E402

FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)
THEME_ATTRS = ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme")


def fonts(el):
    rpr = el.get_or_add_rPr()
    f = rpr.find(qn("w:rFonts"))
    if f is None:
        f = OxmlElement("w:rFonts")
        rpr.insert(0, f)
    for k in THEME_ATTRS:
        if f.get(qn(k)) is not None:
            del f.attrib[qn(k)]
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        f.set(qn(k), FONT)


def style_font(st, size=12, bold=False, italic=False):
    st.font.name = FONT
    st.font.size = Pt(size)
    st.font.bold = bold
    st.font.italic = italic
    st.font.color.rgb = BLACK
    fonts(st.element)


def no_borders(st):
    """Remove paragraph borders a template style may carry (the Title style has a rule under it)."""
    ppr = st.element.get_or_add_pPr()
    for b in ppr.findall(qn("w:pBdr")):
        ppr.remove(b)


def setup(doc):
    st = doc.styles
    for rf in st.element.findall(".//" + qn("w:rPrDefault") + "//" + qn("w:rFonts")):
        for k in THEME_ATTRS:
            if rf.get(qn(k)) is not None:
                del rf.attrib[qn(k)]
        for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rf.set(qn(k), FONT)
    normal = st["Normal"]
    style_font(normal)
    pf = normal.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_after = Pt(6)
    pf.space_before = Pt(0)
    for name, size, before, after in (("Heading 1", 14, 24, 12), ("Heading 2", 12, 18, 6), ("Heading 3", 12, 12, 6)):
        s = st[name]
        style_font(s, size, bold=True, italic=(name == "Heading 3"))
        no_borders(s)
        f = s.paragraph_format
        f.space_before, f.space_after = Pt(before), Pt(after)
        f.keep_with_next = True
        f.line_spacing_rule = WD_LINE_SPACING.SINGLE
        f.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for name in ("Caption", "TOC Heading"):
        if name in [x.name for x in st]:
            style_font(st[name])
            no_borders(st[name])


def para(doc, text="", align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=12, bold=False, italic=False, before=0, after=6,
         spacing=WD_LINE_SPACING.ONE_POINT_FIVE, indent=None, hanging=None, keep=False):
    p = doc.add_paragraph()
    f = p.paragraph_format
    f.alignment = align
    f.space_before, f.space_after = Pt(before), Pt(after)
    f.line_spacing_rule = spacing
    if indent is not None:
        f.left_indent = Cm(indent)
    if hanging is not None:
        f.first_line_indent = Cm(-hanging)
    f.keep_with_next = keep
    if text:
        inline(p, text, size=size, bold=bold, italic=italic)
    return p


def run(p, text, size=12, bold=False, italic=False):
    r = p.add_run(text)
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = BLACK
    fonts(r._r)
    return r


def inline(p, text, size=12, bold=False, italic=False):
    """*italic* marks interface labels, file names and terms; nothing else is styled."""
    for part in re.split(r"(\*[^*]+\*)", text):
        if not part:
            continue
        if part.startswith("*") and part.endswith("*") and len(part) > 2:
            run(p, part[1:-1], size, bold, not italic)
        else:
            run(p, part, size, bold, italic)


def field(p, instr, placeholder="1"):
    r = p.add_run()
    r.font.name = FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    fonts(r._r)
    for kind, val in (("begin", None), ("instr", instr), ("separate", None), ("text", placeholder), ("end", None)):
        if kind == "instr":
            el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = val
        elif kind == "text":
            el = OxmlElement("w:t"); el.text = val
        else:
            el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), kind)
        r._r.append(el)


def rule(cell, edge, sz):
    tcpr = cell._tc.get_or_add_tcPr()
    b = tcpr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders"); tcpr.append(b)
    e = OxmlElement(f"w:{edge}")
    for k, v in (("w:val", "single"), ("w:sz", str(sz)), ("w:space", "0"), ("w:color", "000000")):
        e.set(qn(k), v)
    b.append(e)


def table(doc, caption, rows, widths):
    para(doc, caption, align=WD_ALIGN_PARAGRAPH.LEFT, before=6, after=4, spacing=WD_LINE_SPACING.SINGLE, keep=True)
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    tblpr = t._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}"); e.set(qn("w:val"), "nil"); borders.append(e)
    tblpr.append(borders)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.width = Cm(widths[j])
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.keep_with_next = i < len(rows) - 1
            inline(p, val, bold=(i == 0))
            if i == 0:
                rule(c, "top", 12)
                rule(c, "bottom", 6)
            if i == len(rows) - 1:
                rule(c, "bottom", 12)
    para(doc, "", after=6, spacing=WD_LINE_SPACING.SINGLE)


def build(lang):
    C = MC.CONTENT[lang]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.5)
    sec.top_margin = sec.bottom_margin = Cm(2.5)
    setup(doc)
    cp = doc.core_properties
    cp.title, cp.author, cp.subject = C["title"], MC.AUTHOR, C["subtitle"]
    cp.language = "tr-TR" if lang == "tr" else "en-US"
    cp.last_modified_by = MC.AUTHOR
    sec.different_first_page_header_footer = True
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field(fp, "PAGE")

    # ---- title page
    for _ in range(7):
        para(doc, spacing=WD_LINE_SPACING.SINGLE)
    para(doc, "myFoam", align=WD_ALIGN_PARAGRAPH.CENTER, size=20, bold=True, after=12)
    para(doc, C["subtitle"], align=WD_ALIGN_PARAGRAPH.CENTER, size=14, after=6)
    para(doc, C["doc_kind"], align=WD_ALIGN_PARAGRAPH.CENTER, size=14, after=48)
    for _ in range(6):
        para(doc, spacing=WD_LINE_SPACING.SINGLE)
    para(doc, C["version_line"].format(v=MC.VERSION), align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    para(doc, MC.AUTHOR, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    para(doc, C["date"], align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---- contents
    para(doc, C["toc"], align=WD_ALIGN_PARAGRAPH.LEFT, size=14, bold=True, after=12, spacing=WD_LINE_SPACING.SINGLE)
    p = para(doc, align=WD_ALIGN_PARAGRAPH.LEFT, spacing=WD_LINE_SPACING.SINGLE)
    field(p, 'TOC \\o "1-2" \\h \\z \\u', C["toc_empty"])
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    fig = tab = 0
    shots = os.path.join(ROOT, "docs", "screenshots", C["shots"])
    for blk in C["body"]:
        kind = blk[0]
        if kind in ("h1", "h2"):
            h = doc.add_paragraph(style="Heading 1" if kind == "h1" else "Heading 2")
            run(h, blk[1], size=14 if kind == "h1" else 12, bold=True)
        elif kind == "p":
            para(doc, blk[1])
        elif kind == "steps":
            for i, s in enumerate(blk[1], 1):
                para(doc, f"{i})\t{s}", indent=1.0, hanging=0.7, after=3)
        elif kind == "fig":
            path = os.path.join(shots, blk[1])
            doc.add_picture(path, width=Cm(16.0))
            pic = doc.paragraphs[-1]
            pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic.paragraph_format.keep_with_next = True
            pic.paragraph_format.space_before = Pt(6)
            pic.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            fig += 1
            cap = para(doc, align=WD_ALIGN_PARAGRAPH.CENTER, before=4, after=12, spacing=WD_LINE_SPACING.SINGLE)
            run(cap, f"{C['figure']} {fig}. ", bold=True)
            inline(cap, blk[2])
        elif kind == "table":
            tab += 1
            table(doc, f"{C['table']} {tab}. {blk[1]}", blk[2], blk[3])
        elif kind == "refs":
            for r in blk[1]:
                para(doc, r, align=WD_ALIGN_PARAGRAPH.LEFT, indent=1.0, hanging=1.0, after=6)
        elif kind == "pagebreak":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        else:
            raise ValueError(kind)

    out = os.path.join(ROOT, "docs", "manual", C["file"])
    doc.save(out)
    print("written", out, "figures:", fig, "tables:", tab)


if __name__ == "__main__":
    for lang in (sys.argv[1:] or ["tr", "en"]):
        build(lang)
