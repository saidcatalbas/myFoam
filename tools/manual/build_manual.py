"""Builds the Word user manuals (Turkish and English) from manual_content.py.

    py -3 tools/manual/build_manual.py [tr] [en]   -> docs/manual/myFoam-Kilavuz-TR.docx, myFoam-Manual-EN.docx
    powershell -ExecutionPolicy Bypass -File tools/manual/finish_docx.ps1 -Pdf docs/manual/*.docx
                                                   -> fills the table of contents, saves, writes the PDF next to it

Layout: plain academic report. Times New Roman 12 pt for every piece of text (headings are bold 12 pt), black text
only, justified paragraphs with 1.5 line spacing, numbered headings without boxes, rules or shading, three-line
tables, table captions above tables and figure captions below figures. No running header or footer: the only
thing outside the text area is the page number at the bottom right of the body pages (1, 2, 3 …); the title page
and the table of contents carry no number. Figures are screenshots taken at twice the screen resolution and placed
at 600 dpi (an image is never enlarged; one that would be wider than the text area is reduced, which only raises
its resolution). Word is told not to recompress pictures, so the DOCX and the PDF keep the full resolution.

Headings are numbered here (h1 "1.", h2 "1.1"; "h1u" is an unnumbered chapter such as the references), and the
text refers to figures, tables and sections with tokens resolved at build time: {F:<picture file stem>},
{T:<table id>}, {S:<heading id>}. In Turkish a suffix may follow an apostrophe and is put in vowel harmony with the
number as it is read aloud: {F:05-run'da} -> "Şekil 5'te", {T:mesh'da} -> "Tablo 3'te"; figures and tables get their label
("Şekil", "Figure"), sections do not: "Bölüm {S:cht-example'da}" -> "Bölüm 8.2'de".
"""
import os
import re
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import manual_content as MC  # noqa: E402

FONT = "Times New Roman"
SIZE = 12
BLACK = RGBColor(0, 0, 0)
THEME_ATTRS = ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme")
TEXT_WIDTH_CM = 16.0          # A4 (21 cm) minus 2 × 2.5 cm margins
FIG_DPI = 600

REFS = {"F": {}, "T": {}, "S": {}}
LANG = "tr"
TOKEN = re.compile(r"\{([FTS]):([A-Za-z0-9_.-]+)(?:'([a-zçğıöşü]+))?\}")
HEADNUM = re.compile(r"^\d+(\.\d+)*\.?\s+")

# Turkish: how the last number of "6.2" is read ("iki"), for the vowel harmony of the suffix after it
_UNITS = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]


def tr_suffix(num, suf):
    n = int(str(num).split(".")[-1])
    word = _UNITS[n % 10] if n % 10 else _TENS[(n // 10) % 10] if n % 100 else "yüz"
    vowels = [c for c in word if c in "aeıioöuü"]
    v = vowels[-1]
    back = v in "aıou"
    four = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}[v]
    ends_vowel = word[-1] in "aeıioöuü"
    hard = word[-1] in "fstkçşhp"
    two = "a" if back else "e"
    if suf[0] in "dt" and len(suf) == 2:          # locative: -da/-de/-ta/-te
        out = ("t" if hard else "d") + two
    elif suf[0] in "dt":                          # ablative: -dan/-den/-tan/-ten
        out = ("t" if hard else "d") + two + "n"
    elif suf in ("a", "e", "ya", "ye"):           # dative
        out = ("y" if ends_vowel else "") + two
    elif suf.endswith("n"):                       # genitive: -ın/-in/-un/-ün (-nın … after a vowel)
        out = ("n" if ends_vowel else "") + four + "n"
    else:                                         # accusative: -ı/-i/-u/-ü (-yı … after a vowel)
        out = ("y" if ends_vowel else "") + four
    return f"{num}'{out}"


LABELS = {"tr": {"F": "Şekil", "T": "Tablo"}, "en": {"F": "Figure", "T": "Table"}}


def resolve(text):
    def sub(m):
        kind, key, suf = m.groups()
        if key not in REFS[kind]:
            raise SystemExit(f"unknown reference {m.group(0)!r}")
        num = REFS[kind][key]
        txt = tr_suffix(num, suf) if suf and LANG == "tr" else str(num)
        label = LABELS[LANG].get(kind)   # figures and tables carry their label; sections are written "Bölüm {S:x}"
        return f"{label} {txt}" if label else txt
    return TOKEN.sub(sub, text)


def numbering(body):
    """Numbers of headings, figures and tables in order of appearance (for the reference tokens)."""
    refs = {"F": {}, "T": {}, "S": {}}
    f = t = h1 = h2 = 0
    for blk in body:
        k = blk[0]
        if k == "h1":
            h1, h2 = h1 + 1, 0
            if len(blk) > 2 and blk[2]:
                refs["S"][blk[2]] = str(h1)
        elif k == "h2":
            h2 += 1
            if len(blk) > 2 and blk[2]:
                refs["S"][blk[2]] = f"{h1}.{h2}"
        elif k == "fig":
            f += 1
            refs["F"][os.path.splitext(blk[1])[0]] = f
        elif k == "table":
            t += 1
            if len(blk) > 4 and blk[4]:
                refs["T"][blk[4]] = t
    return refs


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


def style_font(st, bold=False, italic=False):
    st.font.name = FONT
    st.font.size = Pt(SIZE)
    st.font.bold = bold
    st.font.italic = italic
    st.font.underline = False
    st.font.color.rgb = BLACK
    fonts(st.element)
    rpr = st.element.get_or_add_rPr()
    for tag in ("w:shd", "w:highlight"):
        for e in rpr.findall(qn(tag)):
            rpr.remove(e)


def plain_paragraph(st):
    """Remove borders and shading a template style may carry (Title and some heading styles have rules)."""
    ppr = st.element.get_or_add_pPr()
    for tag in ("w:pBdr", "w:shd"):
        for b in ppr.findall(qn(tag)):
            ppr.remove(b)


def ensure_style(doc, name, kind=1):
    try:
        return doc.styles[name]
    except KeyError:
        return doc.styles.add_style(name, kind)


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
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for name, before, after, italic in (("Heading 1", 24, 12, False), ("Heading 2", 18, 6, False),
                                        ("Heading 3", 12, 6, True)):
        s = st[name]
        style_font(s, bold=True, italic=italic)
        plain_paragraph(s)
        f = s.paragraph_format
        f.space_before, f.space_after = Pt(before), Pt(after)
        f.keep_with_next = True
        f.line_spacing_rule = WD_LINE_SPACING.SINGLE
        f.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # styles Word uses when it fills the table of contents and the page-number field
    for name in ("Caption", "TOC Heading", "toc 1", "toc 2", "toc 3", "Footer", "Header", "Hyperlink"):
        kind = 2 if name == "Hyperlink" else 1
        s = ensure_style(doc, name, kind)
        style_font(s)
        if kind == 1:
            plain_paragraph(s)
    for name, indent in (("toc 1", 0.0), ("toc 2", 0.6), ("toc 3", 1.2)):
        f = st[name].paragraph_format
        f.left_indent = Cm(indent)
        f.space_after = Pt(3)
        f.line_spacing_rule = WD_LINE_SPACING.SINGLE
        f.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # keep the full picture resolution when Word saves or exports the document
    settings = doc.settings.element
    if settings.find(qn("w:doNotAutoCompressPictures")) is None:
        settings.append(OxmlElement("w:doNotAutoCompressPictures"))


def para(doc, text="", align=WD_ALIGN_PARAGRAPH.JUSTIFY, bold=False, italic=False, before=0, after=6,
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
        inline(p, text, bold=bold, italic=italic)
    return p


def run(p, text, bold=False, italic=False):
    r = p.add_run(text)
    r.font.name = FONT
    r.font.size = Pt(SIZE)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = BLACK
    fonts(r._r)
    return r


def inline(p, text, bold=False, italic=False):
    """*italic* marks interface labels, file names and terms; nothing else is styled."""
    text = resolve(text)
    for part in re.split(r"(\*[^*]+\*)", text):
        if not part:
            continue
        if part.startswith("*") and part.endswith("*") and len(part) > 2:
            run(p, part[1:-1], bold, not italic)
        else:
            run(p, part, bold, italic)


def field(p, instr, placeholder="1"):
    r = p.add_run()
    r.font.name = FONT
    r.font.size = Pt(SIZE)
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
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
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


def figure_width(path):
    """Width at which the picture prints at FIG_DPI, never wider than the text area (that only raises the dpi)."""
    with Image.open(path) as im:
        px = im.size[0]
    w_in = px / FIG_DPI
    return Emu(int(min(w_in * 914400, Cm(TEXT_WIDTH_CM))))


def page_number_footer(section):
    section.footer.is_linked_to_previous = False
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp.paragraph_format.space_before = Pt(0)
    fp.paragraph_format.space_after = Pt(0)
    field(fp, "PAGE")
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:fmt"), "decimal")
    pg.set(qn("w:start"), "1")
    section._sectPr.append(pg)


def build(lang):
    global REFS, LANG
    C = MC.CONTENT[lang]
    REFS, LANG = numbering(C["body"]), lang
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
    cp.comments = ""
    cp.keywords = ""

    # ---- title page (no page number)
    for _ in range(9):
        para(doc, spacing=WD_LINE_SPACING.SINGLE)
    para(doc, C["title"], align=WD_ALIGN_PARAGRAPH.CENTER, bold=True, after=12)
    para(doc, C["subtitle"], align=WD_ALIGN_PARAGRAPH.CENTER, after=24)
    for _ in range(12):
        para(doc, spacing=WD_LINE_SPACING.SINGLE)
    para(doc, C["version_line"].format(v=MC.VERSION), align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    para(doc, MC.AUTHOR, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    para(doc, C["date"], align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---- contents (no page number)
    para(doc, C["toc"], align=WD_ALIGN_PARAGRAPH.LEFT, bold=True, after=12, spacing=WD_LINE_SPACING.SINGLE)
    p = para(doc, align=WD_ALIGN_PARAGRAPH.LEFT, spacing=WD_LINE_SPACING.SINGLE)
    field(p, 'TOC \\o "1-2" \\h \\z \\u', C["toc_empty"])

    # ---- body: own section, page numbers 1, 2, 3 … at the bottom right
    body = doc.add_section(WD_SECTION.NEW_PAGE)
    page_number_footer(body)

    fig = tab = h1 = h2 = 0
    shots = os.path.join(ROOT, "docs", "screenshots", C["shots"])
    for blk in C["body"]:
        kind = blk[0]
        if kind in ("h1", "h1u", "h2", "h3"):
            title = HEADNUM.sub("", blk[1])
            if kind == "h1":
                h1, h2 = h1 + 1, 0
                title = f"{h1}. {title}"
            elif kind == "h2":
                h2 += 1
                title = f"{h1}.{h2} {title}"
            h = doc.add_paragraph(style={"h1": "Heading 1", "h1u": "Heading 1", "h2": "Heading 2", "h3": "Heading 3"}[kind])
            run(h, title, bold=True, italic=(kind == "h3"))
        elif kind == "p":
            para(doc, blk[1])
        elif kind == "steps":
            for i, s in enumerate(blk[1], 1):
                para(doc, f"{i})\t{s}", indent=1.0, hanging=0.7, after=3)
        elif kind == "bullets":
            for s in blk[1]:
                para(doc, f"–\t{s}", indent=1.0, hanging=0.7, after=3)
        elif kind == "fig":
            path = os.path.join(shots, blk[1])
            doc.add_picture(path, width=figure_width(path))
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
                para(doc, r, indent=1.0, hanging=1.0, after=6)
        elif kind == "pagebreak":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        else:
            raise ValueError(kind)

    out = os.path.join(ROOT, "docs", "manual", C["file"])
    doc.save(out)
    print("written", out, "figures:", fig, "tables:", tab)


def figure_files(lang):
    C = MC.CONTENT[lang]
    shots = os.path.join(ROOT, "docs", "screenshots", C["shots"])
    return [os.path.join(shots, b[1]) for b in C["body"] if b[0] == "fig"]


def _put_image(doc, xref, path):
    """Overwrite the image object `xref` with the pixels of `path` (8-bit RGB, Flate). Page.replace_image would
    insert a second copy of the picture that stays referenced from the page resources and doubles the file size."""
    import pymupdf
    pix = pymupdf.Pixmap(path)
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    if pix.n != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    doc.update_stream(xref, pix.samples, compress=True)
    for key, val in (("Width", str(pix.width)), ("Height", str(pix.height)), ("BitsPerComponent", "8"),
                     ("ColorSpace", "/DeviceRGB"), ("SMask", "null"), ("Mask", "null"), ("Decode", "null"),
                     ("DecodeParms", "null")):
        doc.xref_set_key(xref, key, val)


def pdf_fullres(lang):
    """Word's PDF export resamples every picture to about 200 dpi whatever the document settings say. Put the
    original screenshots back into the PDF (same place and size on the page), so the PDF keeps 600 dpi too.
    Needs PyMuPDF; the pictures are matched by order of appearance and checked by aspect ratio."""
    import pymupdf
    C = MC.CONTENT[lang]
    path = os.path.join(ROOT, "docs", "manual", os.path.splitext(C["file"])[0] + ".pdf")
    files = figure_files(lang)
    doc = pymupdf.open(path)
    order = []
    for pg in doc:
        for im in pg.get_images(full=True):
            if im[1] == 0 and im[0] not in [o[0] for o in order]:   # skip soft masks
                order.append((im[0], pg.number, im[2], im[3]))
    if len(order) != len(files):
        raise SystemExit(f"{path}: {len(order)} pictures in the PDF, {len(files)} figures in the text")
    for (xref, pno, w, h), f in zip(order, files):
        with Image.open(f) as im:
            fw, fh = im.size
        if abs(w / h - fw / fh) > 0.02:
            raise SystemExit(f"picture {xref} on page {pno + 1} ({w}x{h}) does not look like {f} ({fw}x{fh})")
        _put_image(doc, xref, f)
    tmp = path + ".tmp"
    doc.save(tmp, garbage=3, deflate=True)
    doc.close()
    os.replace(tmp, path)
    doc = pymupdf.open(path)
    low = []
    for pg in doc:
        for im in pg.get_images(full=True):
            for r in pg.get_image_rects(im[0]):
                dpi = im[2] / (r.width / 72)
                if dpi < FIG_DPI - 5:
                    low.append((pg.number + 1, round(dpi)))
    doc.close()
    print("pdf", path, "pictures:", len(files), "below 600 dpi:", low or "none")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--pdf-fullres":
        for lang in (args[1:] or ["tr", "en"]):
            pdf_fullres(lang)
    else:
        for lang in (args or ["tr", "en"]):
            build(lang)
