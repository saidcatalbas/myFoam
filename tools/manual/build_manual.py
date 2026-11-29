"""Builds the Word user manuals (Turkish and English) from manual_content.py.

    py -3 tools/manual/build_manual.py            -> docs/manual/myFoam-Kilavuz-TR.docx, myFoam-Manual-EN.docx

Body text: Times New Roman 12 pt. Images come from docs/screenshots/*.png (1920x1080 captures of the app).
The table of contents is a Word field; Word fills it when the document is opened (or via the update step in
tools/manual/finish_docx.ps1, which also exports PDFs for checking).
"""
import os
import sys

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401  (kept for readers adapting the layout)
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import manual_content as MC  # noqa: E402

FONT = "Times New Roman"
ACCENT = RGBColor(0x1F, 0x4E, 0x8C)
SHOTS = os.path.join(ROOT, "docs", "screenshots")


def set_font(style_or_run, size=None, bold=None, italic=None, color=None):
    f = style_or_run.font
    f.name = FONT
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if color is not None:
        f.color.rgb = color
    el = style_or_run.element if hasattr(style_or_run, "element") else style_or_run._element
    rpr = el.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(k), FONT)
    # heading/title styles carry theme fonts (asciiTheme…) that override the named font: drop them
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if fonts.get(qn(k)) is not None:
            del fonts.attrib[qn(k)]


def setup_styles(doc):
    st = doc.styles
    # document defaults: Times New Roman 12 pt, no theme fonts
    for rf in st.element.findall(".//" + qn("w:rPrDefault") + "//" + qn("w:rFonts")):
        for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(k)) is not None:
                del rf.attrib[qn(k)]
        for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rf.set(qn(k), FONT)
    normal = st["Normal"]
    set_font(normal, 12)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    for name, size in (("Title", 26), ("Subtitle", 14), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 12)):
        s = st[name]
        set_font(s, size, bold=name.startswith("Heading") or name == "Title", color=ACCENT if name != "Subtitle" else RGBColor(0x44, 0x44, 0x44))
        s.paragraph_format.keep_with_next = True
        s.paragraph_format.space_before = Pt(18 if name == "Heading 1" else 12)
        s.paragraph_format.space_after = Pt(6)
    for name in ("List Bullet", "List Number", "Caption"):
        set_font(st[name], 12, italic=(name == "Caption"))
    st["Caption"].font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    if "Note" not in [s.name for s in st]:
        note = st.add_style("Note", WD_STYLE_TYPE.PARAGRAPH)
        note.base_style = normal
        set_font(note, 12, italic=False)
        note.paragraph_format.left_indent = Cm(0.6)
        note.paragraph_format.space_before = Pt(4)
        note.paragraph_format.space_after = Pt(8)


def shade(paragraph, fill="EAF1FB"):
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)
    bdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    for k, v in (("w:val", "single"), ("w:sz", "18"), ("w:space", "6"), ("w:color", "1F4E8C")):
        left.set(qn(k), v)
    bdr.append(left)
    ppr.append(bdr)


def add_field(paragraph, instr):
    run = paragraph.add_run()
    set_font(run)
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin")
    t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = instr
    s = OxmlElement("w:fldChar"); s.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t"); txt.text = "1"
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end")
    for x in (b, t, s, txt, e):
        run._r.append(x)


def rich(paragraph, text):
    """**bold**, *italic* and `code` inline markup."""
    import re
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**"):
            r = paragraph.add_run(part[2:-2]); set_font(r, bold=True)
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            r = paragraph.add_run(part[1:-1]); set_font(r, italic=True)
        elif part.startswith("`"):
            # file names, values, commands: same font and size as the text (12 pt Times New Roman), shown in bold
            r = paragraph.add_run(part[1:-1]); set_font(r, bold=True)
        else:
            r = paragraph.add_run(part); set_font(r)


def build(lang):
    C = MC.CONTENT[lang]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Cm(2.3))
    sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2.2)
    setup_styles(doc)
    core = doc.core_properties
    core.title = C["title"]
    core.author = MC.AUTHOR
    core.subject = C["subtitle"]
    core.language = "tr-TR" if lang == "tr" else "en-US"

    # footer: "myFoam 1.5.2 — Kullanım Kılavuzu · 3"
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run(f"myFoam {MC.VERSION} — {C['footer']} · "); set_font(r, 12, color=RGBColor(0x66, 0x66, 0x66))
    add_field(fp, "PAGE")
    for run in fp.runs:
        run.font.size = Pt(12)

    # ---- title page
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph(style="Title"); p.add_run("myFoam")
    p = doc.add_paragraph(style="Subtitle"); p.add_run(C["subtitle"])
    p = doc.add_paragraph(); r = p.add_run(C["tagline"]); set_font(r, 12, italic=True)
    doc.add_paragraph()
    if os.path.exists(os.path.join(SHOTS, "06-results.png")):
        doc.add_picture(os.path.join(SHOTS, "06-results.png"), width=Cm(16.4))
    doc.add_paragraph()
    p = doc.add_paragraph(); rich(p, C["version_line"].format(v=MC.VERSION, d=MC.DATE))
    p = doc.add_paragraph(); rich(p, f"{MC.AUTHOR} · {MC.CONTACT}")
    p = doc.add_paragraph(); r = p.add_run(C["license_short"]); set_font(r, 12, italic=True)
    p.add_run().add_break(WD_BREAK.PAGE)

    # ---- contents
    p = doc.add_paragraph()   # not a Heading style: the contents list must not list itself
    r = p.add_run(C["toc"]); set_font(r, 16, bold=True, color=ACCENT)
    p.paragraph_format.space_after = Pt(12)
    add_field(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u')
    p = doc.add_paragraph(); r = p.add_run(C["toc_hint"]); set_font(r, 12, italic=True, color=RGBColor(0x77, 0x77, 0x77))
    p.add_run().add_break(WD_BREAK.PAGE)

    fig = 0
    for blk in C["body"]:
        kind = blk[0]
        if kind == "h1":
            doc.add_paragraph(blk[1], style="Heading 1")
        elif kind == "h2":
            doc.add_paragraph(blk[1], style="Heading 2")
        elif kind == "p":
            rich(doc.add_paragraph(), blk[1])
        elif kind == "bullets":
            for t in blk[1]:
                rich(doc.add_paragraph(style="List Bullet"), t)
        elif kind == "steps":
            # restart numbering per list: python-docx shares one numId, so number manually
            for i, t in enumerate(blk[1], 1):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.9)
                p.paragraph_format.first_line_indent = Cm(-0.6)
                r = p.add_run(f"{i}.  "); set_font(r, bold=True, color=ACCENT)
                rich(p, t)
        elif kind == "note":
            p = doc.add_paragraph(style="Note")
            shade(p)
            rich(p, blk[1])
        elif kind == "img":
            path = os.path.join(SHOTS, blk[1])
            if not os.path.exists(path):
                rich(doc.add_paragraph(), f"[{blk[1]}]")
                continue
            doc.add_picture(path, width=Cm(16.4))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            doc.paragraphs[-1].paragraph_format.keep_with_next = True
            fig += 1
            cap = doc.add_paragraph(style="Caption")
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rich(cap, f"{C['figure']} {fig}: {blk[2]}")
        elif kind == "table":
            rows = blk[1]
            t = doc.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Table Grid"
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            widths = blk[2] if len(blk) > 2 else None
            for i, row in enumerate(rows):
                for j, val in enumerate(row):
                    cell = t.cell(i, j)
                    cell.text = ""
                    para = cell.paragraphs[0]
                    rich(para, ("**" + val + "**") if i == 0 and val else val)
                    para.paragraph_format.space_after = Pt(2)
                    if widths:
                        cell.width = Cm(widths[j])
                    if i == 0:
                        tcpr = cell._tc.get_or_add_tcPr()
                        shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), "DCE6F2")
                        tcpr.append(shd)
            doc.add_paragraph()
        elif kind == "pagebreak":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        else:
            raise ValueError(kind)

    out = os.path.join(ROOT, "docs", "manual", C["file"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    doc.save(out)
    print("written", out, "figures:", fig)
    return out


if __name__ == "__main__":
    for lang in (sys.argv[1:] or ["tr", "en"]):
        build(lang)
