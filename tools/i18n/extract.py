"""Collect the user-visible Turkish strings of myFoam for translation.

    py -3 tools/i18n/extract.py        -> tools/i18n/strings.json  [{"src": ..., "kind": "exact"|"pattern", "files": [...]}]

JavaScript (web/**/*.js, web/index.html) is scanned with a small tokenizer (strings, template literals with
${...} turned into {0},{1}…, comments and regex literals skipped). Python (server/*.py) is read with `ast`
(f-strings become patterns, implicit concatenation is already merged). Only strings that look like Turkish UI
text are kept: Turkish letters, or a word from a small Turkish word list.
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TR_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜâî]")
TR_WORDS = set("""
ve ile bir yok var veya ya da de olarak gibi daha kadar sonra en bu su ne mi hic hem ise ama tum her sadece yalniz
alan hucre yama vaka kutu nokta yuzey kenar sayi oran hiz girdi hata uyari ac kapat kaydet sil ekle calistir durdur
goster gizle sec yenile hesapla olustur yaz oku iptal tamam evet hayir yeni eski adi ad tip yon konum kesit
cikis giris duvar zaman adim dosya klasor seviye deger ayar ayarlar paralel seri islem bolge bolgeler sema
semalar kontrol fizik baslangic sonuclar grafikler dosyalar derleyici teshis geometri kaydedildi bulunamadi
yukleniyor bekleniyor tamamlandi durduruldu hazir bos tumu hepsi geri ileri uygula kopyala tasi yeniden boyut
maks ort toplam net disa ice aktar gonder baslat bitir devam temiz otomatik elle varsayilan ozel diger
proje projeler kutuphane kutuphaneler kod derle sonuc gorunum yok
kavitasyonlu kaydedilemedi tebrikler denetleniyor giderme
""".split())
ASCII_TR = str.maketrans("çğıöşüÇĞİÖŞÜâî", "cgiosuCGIOSUai")
CODE_LIKE = re.compile(r"^(?:[a-z][\w-]*(?:[.#][\w-]+)+|[\w./\\-]+\.(?:js|py|json|css|html|stl|obj|vtk|vtp|txt|dll|so|exe)|https?://\S+)$")
ASCII_IDENT = re.compile(r"^[A-Za-z0-9_$]+$")   # code identifiers; Turkish words with ç/ğ/ı… are NOT identifiers


def _learned_words():
    """Turkish words without special letters ("ortalama", "katman"), learned from an existing dictionary:
    words of the Turkish sources that never occur in the English translations."""
    p = os.path.join(ROOT, "web", "js", "i18n", "en.json")
    if not os.path.exists(p):
        return set()
    d = json.load(open(p, encoding="utf-8"))
    aw = lambda s: re.findall(r"[a-z]{4,}", s.lower())  # noqa: E731
    en = {w for v in list(d["exact"].values()) + [x[1] for x in d["patterns"]] for w in aw(v)}
    return {w for k in list(d["exact"]) + [x[0] for x in d["patterns"]] for w in aw(k) if w not in en}


LEARNED = _learned_words()


def looks_turkish(s):
    if not re.search(r"[A-Za-zçğıöşüÇĞİÖŞÜ]", s):
        return False
    if TR_CHARS.search(s):
        return True
    if " " in s and any(w in LEARNED for w in re.findall(r"[a-z]{4,}", s.lower())):
        return True
    if ASCII_IDENT.match(s):
        # single ASCII word: keep capitalised words (labels such as "Kesit", "Konum"); lowercase ones are keywords
        return bool(re.match(r"^[A-Z][a-z]{2,}$", s))
    words = re.findall(r"[A-Za-z]+", s.translate(ASCII_TR).lower())
    return any(w in TR_WORDS for w in words)


# ---------------------------------------------------------------- JavaScript
JS_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def js_unescape(raw):
    out, i = [], 0
    while i < len(raw):
        c = raw[i]
        if c != "\\" or i + 1 >= len(raw):
            out.append(c); i += 1; continue
        n = raw[i + 1]
        if n in JS_ESC:
            out.append(JS_ESC[n]); i += 2
        elif n == "u":
            if raw[i + 2:i + 3] == "{":
                j = raw.index("}", i)
                out.append(chr(int(raw[i + 3:j], 16))); i = j + 1
            else:
                out.append(chr(int(raw[i + 2:i + 6], 16))); i += 6
        elif n == "x":
            out.append(chr(int(raw[i + 2:i + 4], 16))); i += 4
        elif n == "\n":
            i += 2
        else:
            out.append(n); i += 2
    return "".join(out)


REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^") | {"", "return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "=>"}


def scan_js(src, found, fname):
    n, i, prev = len(src), 0, ""

    def read_string(i, q):
        j = i + 1
        while j < n and src[j] != q:
            j += 2 if src[j] == "\\" else 1
        return j + 1, src[i + 1:j]

    def skip_regex(j):
        """j at the opening slash of a regex literal -> index after its flags."""
        j, in_class = j + 1, False
        while j < n:
            ch = src[j]
            if ch == "\\":
                j += 2; continue
            if ch == "[":
                in_class = True
            elif ch == "]":
                in_class = False
            elif (ch == "/" and not in_class) or ch == "\n":
                break
            j += 1
        j += 1
        while j < n and src[j].isalpha():
            j += 1
        return j

    def read_template(i):
        """i at the opening backtick -> (end, text with {k} placeholders, [expression sources])."""
        parts, exprs, j, buf = [], [], i + 1, []
        while j < n and src[j] != "`":
            if src[j] == "\\":
                buf.append(src[j:j + 2]); j += 2; continue
            if src.startswith("${", j):
                depth, k, last = 1, j + 2, "("
                while k < n and depth:
                    ch = src[k]
                    if ch in "'\"":
                        k, _ = read_string(k, ch); last = "s"; continue
                    if ch == "`":
                        k, _, _ = read_template(k); last = "s"; continue
                    if ch == "/" and last in "(,=:[!&|?{};+-*%<>~^":
                        k = skip_regex(k); last = "s"; continue        # e.g. key.replace(/"/g, '')
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    if not ch.isspace():
                        last = ch if not (ch.isalnum() or ch in "_$)]") else "w"
                    k += 1
                parts.append(js_unescape("".join(buf))); buf = []
                exprs.append(src[j + 2:k - 1])
                parts.append("{%d}" % (len(exprs) - 1))
                j = k
                continue
            buf.append(src[j]); j += 1
        parts.append(js_unescape("".join(buf)))
        return j + 1, "".join(parts), exprs

    while i < n:
        c = src[i]
        if src.startswith("//", i):
            i = src.find("\n", i); i = n if i < 0 else i; continue
        if src.startswith("/*", i):
            i = src.find("*/", i + 2); i = n if i < 0 else i + 2; continue
        if c in "'\"":
            i, raw = read_string(i, c)
            add(found, js_unescape(raw), fname); prev = "str"; continue
        if c == "`":
            i, text, exprs = read_template(i)
            add(found, text, fname)
            for e in exprs:
                scan_js(e, found, fname)
            prev = "str"; continue
        if c == "/" and prev in REGEX_PREV:
            j, in_class = i + 1, False
            while j < n:
                ch = src[j]
                if ch == "\\":
                    j += 2; continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                elif ch == "\n":
                    break
                j += 1
            j += 1
            while j < n and src[j].isalpha():
                j += 1
            i = j; prev = "re"; continue
        if c.isspace():
            i += 1; continue
        if c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            prev = src[i:j]; i = j; continue
        if src.startswith("=>", i):
            prev = "=>"; i += 2; continue
        prev = c; i += 1


def add(found, text, fname):
    t = text.strip()
    if len(t) < 2 or not looks_turkish(t) or CODE_LIKE.match(t):
        return
    if " " not in t and ("/" in t or "_" in t) and not TR_CHARS.search(t):   # API routes, file names, identifiers
        return
    if "#include" in t or ";\n" in t or "{\n" in t or len(t) > 1500:   # code templates (C++ snippets…)
        return
    kind = "pattern" if re.search(r"\{\d+\}", t) else "exact"
    e = found.setdefault(t, {"src": t, "kind": kind, "files": []})
    if fname not in e["files"]:
        e["files"].append(fname)


# ---------------------------------------------------------------- Python
def scan_py(src, found, fname):
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts, k = [], 0
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value.replace("{", "{{").replace("}", "}}") if False else v.value)
                else:
                    parts.append("{%d}" % k); k += 1
            add(found, "".join(parts), fname)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            add(found, node.value, fname)


def main():
    found = {}
    for base, _, files in os.walk(os.path.join(ROOT, "web")):
        for f in files:
            p = os.path.join(base, f)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if rel.startswith("web/dev/") or rel.startswith("web/js/i18n"):
                continue
            if f.endswith(".js"):
                scan_js(open(p, encoding="utf-8").read(), found, rel)
            elif f.endswith(".html"):
                html = open(p, encoding="utf-8").read()
                for m in re.finditer(r">([^<>]+)<", html):
                    add(found, m.group(1), rel)
                for m in re.finditer(r'(?:title|placeholder|aria-label)="([^"]+)"', html):
                    add(found, m.group(1), rel)
    for f in sorted(os.listdir(os.path.join(ROOT, "server"))):
        if f.endswith(".py"):
            scan_py(open(os.path.join(ROOT, "server", f), encoding="utf-8").read(), found, "server/" + f)
    items = sorted(found.values(), key=lambda e: (e["files"][0], e["src"]))
    out = os.path.join(ROOT, "tools", "i18n", "strings.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=0)
    pat = sum(1 for e in items if e["kind"] == "pattern")
    print(f"{len(items)} strings ({pat} patterns) -> {out}")
    by = {}
    for e in items:
        by[e["files"][0].split("/")[0] + "/" + e["files"][0].split("/")[-1]] = by.get(e["files"][0].split("/")[0] + "/" + e["files"][0].split("/")[-1], 0) + 1
    for k, v in sorted(by.items(), key=lambda x: -x[1])[:40]:
        print(f"  {v:5d} {k}")


if __name__ == "__main__":
    main()
