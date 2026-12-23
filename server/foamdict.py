"""
OpenFOAM dictionary tokenizer / parser / serializer.

Design goals
------------
* Lossless *surgical* editing: every node keeps its character span in the
  source text, so setting / deleting / renaming one entry rewrites only that
  part of the file. Comments and formatting elsewhere are preserved.
* JSON view for the UI: dict -> object, primitive -> raw string,
  list containing dictionaries -> array.  Very large values (mesh-sized
  nonuniform lists, binary blobs) are replaced by {"$big": summary}.
* Binary-safe: files written with `format binary;` are decoded as latin-1 so
  raw byte blobs inside `List<T> N(...)` can be skipped by byte count.

Path syntax (list of elements):
    str  -> key in a dictionary (exact text of the key, quotes included)
    int  -> index in a list
    "@name" -> named item `name { ... }` inside a list
"""

from __future__ import annotations

import gzip
import io
import os
import re

__all__ = [
    "FoamParseError", "Doc", "load", "loads", "dumps_value", "new_file_text",
    "header_banner", "read_text", "write_text", "BIG_LIMIT",
]

BIG_LIMIT = 12000          # characters; values larger than this are summarised
WS = " \t\r\n\f\v"
WORD_STOP = set(WS) | set(';{}"[]')

ELEM_SIZE = {               # bytes per element in binary List<T> (double precision)
    "scalar": 8, "vector": 24, "tensor": 72, "symmTensor": 48,
    "sphericalTensor": 8, "label": 4, "bool": 1, "vector2D": 16,
}
N_COMP = {"scalar": 1, "vector": 3, "tensor": 9, "symmTensor": 6,
          "sphericalTensor": 1, "label": 1, "vector2D": 2}


class FoamParseError(Exception):
    def __init__(self, msg, line=None):
        super().__init__(msg if line is None else f"{msg} (satır {line})")
        self.msg = msg
        self.line = line


# --------------------------------------------------------------------------
# I/O helpers
# --------------------------------------------------------------------------

def read_bytes(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            return f.read()
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rb") as f:
            return f.read()
    with open(path, "rb") as f:
        return f.read()


def detect_binary(data: bytes) -> bool:
    head = data[:3000]
    m = re.search(rb"format\s+(\w+)\s*;", head)
    return bool(m and m.group(1) == b"binary")


def decode(data: bytes):
    """Return (text, codec). Binary-format files use latin-1 (1 byte == 1 char)."""
    if detect_binary(data):
        return data.decode("latin-1"), "latin-1"
    return data.decode("utf-8", errors="surrogateescape"), "utf-8"


def encode(text: str, codec: str) -> bytes:
    if codec == "latin-1":
        return text.encode("latin-1")
    return text.encode("utf-8", errors="surrogateescape")


def read_text(path):
    return decode(read_bytes(path))


def write_text(path, text, codec="utf-8"):
    data = encode(text, codec)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if path.endswith(".gz"):
        with gzip.open(path, "wb") as f:
            f.write(data)
        return
    tmp = path + ".~tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# Tokenizer
# --------------------------------------------------------------------------

class Tok:
    __slots__ = ("kind", "text", "start", "end", "line")

    def __init__(self, kind, text, start, end, line):
        self.kind = kind      # word | string | punct | verbatim | blob
        self.text = text
        self.start = start
        self.end = end
        self.line = line

    def __repr__(self):
        return f"Tok({self.kind},{self.text[:30]!r},{self.line})"


_RE_CLOSE_COMPOUND = re.compile(r"\)\s*\)")


def _list_elem_type(word):
    m = re.match(r"List<(\w+)>$", word)
    return m.group(1) if m else None


def tokenize(s: str, binary=False, arch_label=4, arch_scalar=8):
    toks = []
    i, n, line = 0, len(s), 1
    append = toks.append
    while i < n:
        c = s[i]
        if c in WS:
            if c == "\n":
                line += 1
            i += 1
            continue
        if c == "/" and i + 1 < n:
            c2 = s[i + 1]
            if c2 == "/":
                j = s.find("\n", i)
                i = n if j < 0 else j
                continue
            if c2 == "*":
                j = s.find("*/", i + 2)
                j = n if j < 0 else j + 2
                line += s.count("\n", i, j)
                i = j
                continue
        if c == '"':
            j = i + 1
            while j < n:
                cj = s[j]
                if cj == "\\":
                    j += 2
                    continue
                if cj == '"':
                    break
                j += 1
            j = min(j + 1, n)
            append(Tok("string", s[i:j], i, j, line))
            line += s.count("\n", i, j)
            i = j
            continue
        if c == "#" and i + 1 < n and s[i + 1] == "{":
            j = s.find("#}", i + 2)
            j = n if j < 0 else j + 2
            append(Tok("verbatim", s[i:j], i, j, line))
            line += s.count("\n", i, j)
            i = j
            continue
        if c == "(":
            # fast path for counted lists: <N>( ... ) possibly preceded by List<T>
            if len(toks) >= 1 and toks[-1].kind == "word" and toks[-1].text.isdigit():
                count = int(toks[-1].text)
                etype = _list_elem_type(toks[-2].text) if len(toks) >= 2 and toks[-2].kind == "word" else None
                j = None
                if binary and etype:
                    size = ELEM_SIZE.get(etype, 8)
                    if etype == "label":
                        size = arch_label
                    elif etype in N_COMP:
                        size = N_COMP[etype] * arch_scalar
                    j = i + 1 + count * size
                    if j < n and s[j] == ")":
                        j += 1
                    else:
                        j = None
                elif count > 500:
                    if count == 0:
                        k = s.find(")", i)
                        j = k + 1 if k >= 0 else None
                    elif etype in ("scalar", "label", "bool") or etype is None and _looks_flat(s, i):
                        k = s.find(")", i + 1)
                        j = k + 1 if k >= 0 else None
                    else:
                        m = _RE_CLOSE_COMPOUND.search(s, i + 1)
                        j = m.end() if m else None
                if j is not None and not binary and s.find("/", i, j) >= 0:
                    j = None     # comments inside: fall back to full tokenisation
                if j is not None:
                    append(Tok("blob", s[i:j] if not binary else "", i, j, line))
                    if not binary:
                        line += s.count("\n", i, j)
                    i = j
                    continue
            append(Tok("punct", "(", i, i + 1, line))
            i += 1
            continue
        if c in ")[]{};":
            append(Tok("punct", c, i, i + 1, line))
            i += 1
            continue
        # number immediately followed by '(' / '{' => separate number token (e.g. 2(a b))
        if c.isdigit() or (c in "+-." and i + 1 < n and (s[i + 1].isdigit() or s[i + 1] == ".")):
            j = i + 1
            while j < n and (s[j].isdigit() or s[j] in ".eE+-"):
                j += 1
            if j >= n or s[j] in WORD_STOP or s[j] in "()":
                append(Tok("word", s[i:j], i, j, line))
                i = j
                continue
        # #eval{ ... } / #eval { ... } expression => single token
        if c == "#" and s.startswith("#eval", i):
            k = i + 5
            while k < n and s[k] in WS:
                k += 1
            if k < n and s[k] == "{":
                j = _match_brace(s, k)
                append(Tok("word", s[i:j], i, j, line))
                line += s.count("\n", i, j)
                i = j
                continue
        # word (may contain balanced parentheses, e.g. div(phi,U))
        j = i
        depth = 0
        while j < n:
            ch = s[j]
            if ch == "$" and j + 1 < n and s[j + 1] == "{":
                j = _match_brace(s, j + 1)
                continue
            if ch in WORD_STOP:
                break
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "/" and j + 1 < n and s[j + 1] in "/*" and depth == 0:
                break
            j += 1
        if j == i:  # safety: unknown char
            j = i + 1
        append(Tok("word", s[i:j], i, j, line))
        i = j
    return toks


def _match_brace(s, k):
    """s[k] == '{' ; return index after the matching '}'."""
    depth = 0
    n = len(s)
    while k < n:
        ch = s[k]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k + 1
        k += 1
    return n


def _looks_flat(s, i):
    """Peek after '(' : True if the first element is not a nested '('."""
    k = i + 1
    n = len(s)
    while k < n and s[k] in WS:
        k += 1
    return k < n and s[k] != "("


# --------------------------------------------------------------------------
# Node structures
# --------------------------------------------------------------------------

class Node:
    __slots__ = ("start", "end")


class DictNode(Node):
    __slots__ = ("entries", "open", "close")

    def __init__(self, open_, close, entries):
        self.open = open_          # index of '{' (or -1 for root)
        self.close = close         # index of '}' (or len(text) for root)
        self.entries = entries
        self.start = open_
        self.end = close + 1 if open_ >= 0 else close

    def find(self, key):
        for e in self.entries:
            if e.key == key and e.kind in ("dict", "value"):
                return e
        return None


class Entry(Node):
    __slots__ = ("key", "kind", "value", "kstart", "kend", "line", "text")

    def __init__(self, key, kind, value, start, end, kstart, kend, line, text=None):
        self.key = key            # str
        self.kind = kind          # dict | value | directive | macro
        self.value = value        # DictNode | ValueNode | None
        self.start = start
        self.end = end
        self.kstart = kstart
        self.kend = kend
        self.line = line
        self.text = text          # directive/macro raw text


class ValueNode(Node):
    """A primitive value: token range. May hold structured children (lists with dicts)."""
    __slots__ = ("toks", "struct")

    def __init__(self, toks, start, end, struct=None):
        self.toks = toks
        self.start = start
        self.end = end
        self.struct = struct      # ListNode / SeqNode when braces present


class ListNode(Node):
    __slots__ = ("items",)

    def __init__(self, items, start, end):
        self.items = items        # Entry (named dict), DictNode, ListNode, ValueNode
        self.start = start
        self.end = end


class SeqNode(Node):
    __slots__ = ("items",)

    def __init__(self, items, start, end):
        self.items = items
        self.start = start
        self.end = end


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------

class Parser:
    def __init__(self, text, toks):
        self.s = text
        self.t = toks
        self.n = len(toks)
        self.errors = []

    def err(self, msg, tok=None):
        line = tok.line if tok is not None else None
        self.errors.append({"message": msg, "line": line})

    # entry-list parsing ---------------------------------------------------
    def parse_entries(self, i, closing):
        """Parse entries until '}' (closing=True) or EOF. Returns (entries, i)."""
        t, n = self.t, self.n
        entries = []
        while i < n:
            tok = t[i]
            if tok.kind == "punct" and tok.text == "}":
                if closing:
                    return entries, i
                self.err("Fazladan '}' bulundu", tok)
                i += 1
                continue
            if tok.kind == "punct" and tok.text == ";":
                i += 1     # stray semicolon
                continue
            if tok.kind == "word" and tok.text.startswith("#") and len(tok.text) > 1:
                # directive: consume rest of the line (and a trailing ';')
                j = i + 1
                while j < n and t[j].line == tok.line and not (t[j].kind == "punct" and t[j].text in "{}"):
                    j += 1
                last = t[j - 1]
                end = last.end
                if j < n and t[j].kind == "punct" and t[j].text == "{":
                    # block directive, e.g. #codeStream { ... }
                    _, k = self.parse_entries(j + 1, True)
                    if k < n:
                        end = t[k].end
                        j = k + 1
                    else:
                        end = len(self.s)
                        j = n
                if j < n and t[j].kind == "punct" and t[j].text == ";" and t[j].line == t[j - 1].line:
                    end = t[j].end
                    j += 1
                entries.append(Entry(tok.text, "directive", None, tok.start, end,
                                     tok.start, tok.end, tok.line, self.s[tok.start:end]))
                i = j
                continue
            if tok.kind == "word" and tok.text.startswith("$"):
                j = i + 1
                end = tok.end
                if j < n and t[j].kind == "punct" and t[j].text == ";":
                    end = t[j].end
                    j += 1
                entries.append(Entry(tok.text, "macro", None, tok.start, end,
                                     tok.start, tok.end, tok.line, self.s[tok.start:end]))
                i = j
                continue
            # A counted list at entry level (e.g. polyMesh/boundary: N ( ... ))
            if tok.kind == "word" and tok.text.isdigit() and i + 1 < n and t[i + 1].kind == "punct" and t[i + 1].text == "(":
                lst, k = self.parse_list(i + 1)
                entries.append(Entry("__list__", "value", ValueNode(t[i:k], tok.start, lst.end, lst),
                                     tok.start, lst.end, tok.start, tok.start, tok.line))
                i = k
                continue
            if tok.kind in ("word", "string"):
                key = tok.text
                j = i + 1
                if j < n and t[j].kind == "punct" and t[j].text == "{":
                    entries_c, k = self.parse_entries(j + 1, True)
                    if k >= n:
                        self.err(f"'{key}' sözlüğü kapanmamış ('}}' eksik)", tok)
                        d = DictNode(t[j].start, len(self.s), entries_c)
                        entries.append(Entry(key, "dict", d, tok.start, len(self.s), tok.start, tok.end, tok.line))
                        return entries, n
                    d = DictNode(t[j].start, t[k].start, entries_c)
                    entries.append(Entry(key, "dict", d, tok.start, t[k].end, tok.start, tok.end, tok.line))
                    i = k + 1
                    continue
                # primitive entry: tokens until ';' at depth 0
                depth = 0
                k = j
                while k < n:
                    tk = t[k]
                    if tk.kind == "punct":
                        if tk.text in "([{":
                            depth += 1
                        elif tk.text in ")]}":
                            if depth == 0:
                                break
                            depth -= 1
                        elif tk.text == ";" and depth == 0:
                            break
                    k += 1
                if k >= n or t[k].text != ";":
                    self.err(f"'{key}' girdisi ';' ile bitmiyor (eksik noktalı virgül?)", tok)
                    vend_tok = k if k < n else n
                    vtoks = t[j:vend_tok]
                    vstart = vtoks[0].start if vtoks else tok.end
                    vend = vtoks[-1].end if vtoks else tok.end
                    entries.append(Entry(key, "value", self.make_value(j, vend_tok, vstart, vend),
                                         tok.start, vend, tok.start, tok.end, tok.line))
                    i = vend_tok
                    if k < n and t[k].text == "}" and not closing:
                        i += 1
                    continue
                vtoks = t[j:k]
                vstart = vtoks[0].start if vtoks else tok.end
                vend = vtoks[-1].end if vtoks else tok.end
                entries.append(Entry(key, "value", self.make_value(j, k, vstart, vend),
                                     tok.start, t[k].end, tok.start, tok.end, tok.line))
                i = k + 1
                continue
            # A bare list at entry level
            if tok.kind == "punct" and tok.text == "(":
                lst, k = self.parse_list(i)
                entries.append(Entry("__list__", "value", ValueNode(t[i:k], lst.start, lst.end, lst),
                                     lst.start, lst.end, lst.start, lst.start, tok.line))
                i = k
                continue
            self.err(f"Beklenmeyen simge '{tok.text[:20]}'", tok)
            i += 1
        if closing:
            return entries, n
        return entries, i

    def make_value(self, a, b, vstart, vend):
        toks = self.t[a:b]
        if any(tk.kind == "punct" and tk.text == "{" for tk in toks):
            items, _ = self.parse_seq(a, b)
            if len(items) == 1 and isinstance(items[0], ListNode):
                struct = items[0]
            else:
                struct = SeqNode(items, vstart, vend)
            return ValueNode(toks, vstart, vend, struct)
        return ValueNode(toks, vstart, vend)

    def parse_seq(self, a, b):
        """Parse tokens [a,b) into items (used for values containing braces)."""
        t = self.t
        items = []
        i = a
        while i < b:
            tk = t[i]
            if tk.kind == "punct" and tk.text == "(":
                lst, i = self.parse_list(i)
                items.append(lst)
                continue
            if tk.kind == "punct" and tk.text == "{":
                entries, k = self.parse_entries(i + 1, True)
                close = t[k].start if k < self.n else len(self.s)
                items.append(DictNode(tk.start, close, entries))
                i = k + 1
                continue
            if tk.kind == "punct" and tk.text == "[":
                k = i
                while k < b and not (t[k].kind == "punct" and t[k].text == "]"):
                    k += 1
                k = min(k, b - 1)
                items.append(ValueNode(t[i:k + 1], tk.start, t[k].end))
                i = k + 1
                continue
            items.append(ValueNode([tk], tk.start, tk.end))
            i += 1
        return items, i

    def parse_list(self, i):
        """t[i] is '('. Returns (ListNode, index after ')')."""
        t, n = self.t, self.n
        start = t[i].start
        items = []
        i += 1
        while i < n:
            tk = t[i]
            if tk.kind == "punct" and tk.text == ")":
                return ListNode(items, start, tk.end), i + 1
            if tk.kind == "punct" and tk.text == "(":
                lst, i = self.parse_list(i)
                items.append(lst)
                continue
            if tk.kind == "punct" and tk.text == "{":
                entries, k = self.parse_entries(i + 1, True)
                close = t[k].start if k < n else len(self.s)
                items.append(DictNode(tk.start, close, entries))
                i = k + 1
                continue
            if tk.kind in ("word", "string") and i + 1 < n and t[i + 1].kind == "punct" and t[i + 1].text == "{":
                entries, k = self.parse_entries(i + 2, True)
                close = t[k].start if k < n else len(self.s)
                d = DictNode(t[i + 1].start, close, entries)
                end = t[k].end if k < n else len(self.s)
                items.append(Entry(tk.text, "dict", d, tk.start, end, tk.start, tk.end, tk.line))
                i = k + 1
                continue
            if tk.kind == "punct" and tk.text == ";":
                i += 1
                continue
            items.append(ValueNode([tk], tk.start, tk.end))
            i += 1
        self.err("Liste kapanmamış (')' eksik)", t[min(i, n - 1)] if n else None)
        return ListNode(items, start, len(self.s)), n


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------

def _norm_tokens(toks, s):
    """Rebuild a compact single-line text from tokens."""
    out = []
    prev = None
    prev_end = -1
    for tk in toks:
        txt = tk.text if tk.kind != "blob" else s[tk.start:tk.end]
        if prev is not None:
            if tk.start > prev_end and not (prev in ("(", "[") or txt in (")", "]")):
                out.append(" ")
        out.append(txt)
        prev = txt if tk.kind == "punct" else "w"
        prev_end = tk.end
    return "".join(out)


class Doc:
    """A parsed OpenFOAM file supporting JSON export and surgical edits."""

    def __init__(self, text, codec="utf-8", path=None):
        self.path = path
        self.codec = codec
        self.text = text
        self._parse()

    # -- parsing ------------------------------------------------------------
    def _parse(self):
        s = self.text
        binary = codec_binary = self.codec == "latin-1"
        arch_label, arch_scalar = 4, 8
        if codec_binary:
            m = re.search(r'arch\s+"[^"]*label=(\d+)[^"]*"', s[:3000])
            if m:
                arch_label = int(m.group(1)) // 8
            m = re.search(r'arch\s+"[^"]*scalar=(\d+)[^"]*"', s[:3000])
            if m:
                arch_scalar = int(m.group(1)) // 8
        self.toks = tokenize(s, binary=binary, arch_label=arch_label, arch_scalar=arch_scalar)
        p = Parser(s, self.toks)
        entries, _ = p.parse_entries(0, False)
        self.root = DictNode(-1, len(s), entries)
        self.errors = p.errors

    def reparse(self):
        self._parse()

    @property
    def header(self):
        e = self.root.find("FoamFile")
        if e and e.kind == "dict":
            return {x.key: self.value_text(x.value) for x in e.value.entries if x.kind == "value"}
        return {}

    # -- JSON export --------------------------------------------------------
    def value_text(self, v):
        if v is None:
            return None
        return _norm_tokens(v.toks, self.text)

    def to_json(self, node=None, big=BIG_LIMIT, skip_header=True):
        node = self.root if node is None else node
        return self._json(node, big, skip_header)

    def _json(self, node, big, skip_header=False):
        s = self.text
        if isinstance(node, DictNode):
            out = {}
            counts = {}
            for e in node.entries:
                if skip_header and e.key == "FoamFile":
                    continue
                if e.kind in ("directive", "macro"):
                    k = e.key
                    counts[k] = counts.get(k, 0) + 1
                    if counts[k] > 1:
                        k = f"{k}@{counts[k]}"
                    rest = e.text[len(e.key):].strip()
                    if rest.endswith(";"):
                        rest = rest[:-1].strip()
                    out[k] = rest
                    continue
                k = e.key
                if k in out:   # duplicate key: OpenFOAM uses the last one
                    counts[k] = counts.get(k, 1) + 1
                    k = f"{k}@{counts[k]}"
                out[k] = self._json(e.value, big)
            return out
        if isinstance(node, ValueNode):
            if node.struct is not None:
                return self._json(node.struct, big)
            if node.end - node.start > big or any(tk.kind == "blob" and (tk.end - tk.start) > big for tk in node.toks):
                return {"$big": self._summary(node)}
            return _norm_tokens(node.toks, s)
        if isinstance(node, ListNode):
            items = []
            for it in node.items:
                if isinstance(it, Entry):
                    d = self._json(it.value, big)
                    obj = {"__name__": it.key}
                    obj.update(d if isinstance(d, dict) else {"__value__": d})
                    items.append(obj)
                else:
                    items.append(self._json(it, big))
            return items
        if isinstance(node, SeqNode):
            return {"__seq__": [self._json(it, big) for it in node.items]}
        if isinstance(node, Entry):
            return self._json(node.value, big)
        return None

    def _summary(self, node):
        toks = node.toks
        head = []
        for tk in toks:
            if tk.kind == "blob":
                break
            head.append(tk.text)
            if len(head) > 4:
                break
        return " ".join(head) + " (...)"

    # -- navigation ---------------------------------------------------------
    def resolve(self, path):
        """Return (node, parent, entry) for a path. node is DictNode/ValueNode/ListNode."""
        node = self.root
        parent = None
        entry = None
        for el in path:
            parent = node
            if isinstance(node, ValueNode) and node.struct is not None:
                node = node.struct
            if isinstance(node, Entry):
                node = node.value
            if isinstance(node, DictNode):
                e = self._find_entry(node, el)
                if e is None:
                    return None, parent, None
                entry = e
                node = e.value if e.kind in ("dict", "value") else e
            elif isinstance(node, ListNode):
                it = self._find_item(node, el)
                if it is None:
                    return None, parent, None
                entry = it if isinstance(it, Entry) else None
                node = it.value if isinstance(it, Entry) else it
            else:
                return None, parent, None
        return node, parent, entry

    @staticmethod
    def _find_entry(d, key):
        base, _, nth = key.partition("@") if (isinstance(key, str) and "@" in key[1:] and key[0] != "@") else (key, "", "")
        if nth and nth.isdigit():
            nth = int(nth)
            c = 0
            for e in d.entries:
                if e.key == base:
                    c += 1
                    if c == nth:
                        return e
            return None
        found = None
        for e in d.entries:
            if e.key == key:
                found = e      # last one wins (OpenFOAM semantics)
        return found

    @staticmethod
    def _find_item(lst, el):
        if isinstance(el, int):
            return lst.items[el] if 0 <= el < len(lst.items) else None
        if isinstance(el, str) and el.startswith("@"):
            name = el[1:]
            for it in lst.items:
                if isinstance(it, Entry) and it.key == name:
                    return it
        return None

    def get(self, path, default=None, big=BIG_LIMIT):
        node, _, entry = self.resolve(path)
        if node is None:
            return default
        j = self._json(node, big)
        last = path[-1] if path else None
        if entry is not None and isinstance(j, dict) and (
                isinstance(last, int) or (isinstance(last, str) and last.startswith("@"))):
            j = {"__name__": entry.key, **j}
        return j

    def get_text(self, path, default=None):
        node, _, _ = self.resolve(path)
        if isinstance(node, ValueNode):
            return _norm_tokens(node.toks, self.text)
        return default

    def value_head(self, path, maxlen=200):
        """Cheap prefix of a primitive value (avoids materialising huge lists)."""
        node, _, _ = self.resolve(path)
        if not isinstance(node, ValueNode):
            return None
        out = []
        n = 0
        for tk in node.toks:
            if tk.kind == "blob":
                out.append("(...)")
                break
            out.append(tk.text)
            n += len(tk.text)
            if n > maxlen:
                break
        return " ".join(out)

    def has(self, path):
        node, _, _ = self.resolve(path)
        return node is not None

    def line_of(self, path):
        node, _, entry = self.resolve(path)
        if entry is not None:
            return entry.line
        return None

    # -- editing ------------------------------------------------------------
    def _indent_at(self, pos):
        s = self.text
        ls = s.rfind("\n", 0, pos) + 1
        k = ls
        while k < pos and s[k] in " \t":
            k += 1
        return s[ls:k]

    def _replace(self, a, b, new):
        self.text = self.text[:a] + new + self.text[b:]
        self._parse()

    def replace_span(self, start, end, new):
        """Replace raw character range [start, end) and re-parse (lossless targeted edits)."""
        self._replace(start, end, new)

    def set(self, path, value):
        """Set value at path (creating intermediate dictionaries)."""
        if not path:
            raise ValueError("empty path")
        node, parent, entry = self.resolve(path)
        if node is not None and entry is not None and entry.kind in ("dict", "value") and entry.key == _last_key(path):
            ind = self._indent_at(entry.kstart)
            if isinstance(value, dict) and not _is_special(value):
                new = _entry_text(entry.key, value, ind)
                self._replace(entry.start, entry.end, new.lstrip(" \t"))
            elif entry.kind == "dict":
                new = _entry_text(entry.key, value, ind)
                self._replace(entry.start, entry.end, new.lstrip(" \t"))
            else:
                v = entry.value
                self._replace(v.start, v.end, dumps_value(value, ind))
            return
        last = path[-1]
        is_list_el = isinstance(last, int) or (isinstance(last, str) and last.startswith("@"))
        if node is not None and is_list_el:
            # list item replacement
            if entry is not None and isinstance(last, str):
                ind = self._indent_at(entry.kstart)
                body = value
                if isinstance(value, dict) and "__name__" in value:
                    body = {k: v for k, v in value.items() if k != "__name__"}
                txt = _entry_text(value.get("__name__", entry.key) if isinstance(value, dict) else entry.key, body, ind)
                self._replace(entry.start, entry.end, txt.lstrip(" \t"))
            else:
                ind = self._indent_at(node.start)
                tgt = entry if entry is not None else node
                if isinstance(value, dict) and "__name__" in value:
                    body = {k: v for k, v in value.items() if k != "__name__"}
                    self._replace(tgt.start, tgt.end, _entry_text(value["__name__"], body, ind).lstrip(" \t"))
                else:
                    self._replace(tgt.start, tgt.end, dumps_value(value, ind))
            return
        # create: ensure parent exists
        parent_path = path[:-1]
        key = path[-1]
        pnode, _, pentry = self.resolve(parent_path) if parent_path else (self.root, None, None)
        if pnode is None:
            self.set(parent_path, {})
            pnode, _, pentry = self.resolve(parent_path)
        if isinstance(pnode, ValueNode) and pnode.struct is not None:
            pnode = pnode.struct
        if isinstance(pnode, ListNode) and isinstance(key, str) and key.startswith("@"):
            self._append_list_item(pnode, key[1:], value)
            return
        if not isinstance(pnode, DictNode):
            # parent is a primitive: replace it by a dict
            self.set(parent_path, {})
            pnode, _, pentry = self.resolve(parent_path)
        self._insert_entry(pnode, key, value)

    def _insert_entry(self, d, key, value):
        s = self.text
        if d.entries:
            last = d.entries[-1]
            ind = self._indent_at(last.kstart)
            pos = last.end
            txt = "\n" + ("\n" if isinstance(value, dict) and not _is_special(value) else "") + _entry_text(key, value, ind)
            self._replace(pos, pos, txt)
            return
        if d.open < 0:   # empty root
            pos = len(s)
            m = re.search(r"\n// \*{10,}[^\n]*\s*$", s)
            if m:
                pos = m.start()
            self._replace(pos, pos, "\n" + _entry_text(key, value, "") + "\n")
            return
        ind = self._indent_at(d.open) + "    "
        closing_ind = self._indent_at(d.open)
        inner = s[d.open + 1:d.close]
        if inner.strip() == "":
            self._replace(d.open + 1, d.close, "\n" + _entry_text(key, value, ind) + "\n" + closing_ind)
        else:
            self._replace(d.close, d.close, _entry_text(key, value, ind) + "\n" + closing_ind)

    def _append_list_item(self, lst, name, value):
        base = self._indent_at(lst.start)
        if isinstance(value, dict) and "__name__" in value:
            value = {k: v for k, v in value.items() if k != "__name__"}
        close = lst.end - 1
        if not lst.items:
            txt = _entry_text(name, value, base + "    ")
            self._replace(lst.start + 1, close, "\n" + txt + "\n" + base)
            return
        lastit = lst.items[-1]
        ind = self._indent_at(lastit.start)
        self._replace(lastit.end, lastit.end, "\n" + _entry_text(name, value, ind))

    def append_list(self, path, value):
        """Append an item to the list at path."""
        node, _, _ = self.resolve(path)
        if isinstance(node, ValueNode) and node.struct is not None:
            node = node.struct
        if not isinstance(node, ListNode):
            raise ValueError("not a list")
        if isinstance(value, dict) and "__name__" in value:
            self._append_list_item(node, value["__name__"], value)
            return
        close = node.end - 1
        base = self._indent_at(node.start)
        if not node.items:
            self._replace(node.start + 1, close, "\n" + base + "    " + dumps_value(value, base + "    ") + "\n" + base)
            return
        lastit = node.items[-1]
        ind = self._indent_at(lastit.start)
        self._replace(lastit.end, lastit.end, "\n" + ind + dumps_value(value, ind))

    def delete(self, path):
        node, parent, entry = self.resolve(path)
        if entry is None and node is None:
            return False
        target = entry if entry is not None else node
        if isinstance(path[-1], int) and entry is None:
            target = node
        a, b = target.start, target.end
        s = self.text
        ls = s.rfind("\n", 0, a) + 1
        if s[ls:a].strip() == "":
            a = ls
            # also swallow one preceding blank line
            if a >= 1:
                pl = s.rfind("\n", 0, a - 1) + 1
                if s[pl:a].strip() == "" and pl < a:
                    a = pl
        e = b
        while e < len(s) and s[e] in " \t":
            e += 1
        if e < len(s) and s[e] == "\n":
            b = e + 1
        self._replace(a, b, "")
        return True

    def rename(self, path, new_key):
        node, parent, entry = self.resolve(path)
        if entry is None:
            raise KeyError("/".join(map(str, path)))
        self._replace(entry.kstart, entry.kend, new_key)

    def apply(self, ops):
        for op in ops:
            kind = op.get("op")
            path = op.get("path") or []
            if kind == "set":
                self.set(path, op.get("value"))
            elif kind == "delete":
                self.delete(path)
            elif kind == "rename":
                self.rename(path, op["to"])
            elif kind == "append":
                self.append_list(path, op.get("value"))
            elif kind == "replaceText":
                self.text = op["text"]
                self._parse()
            else:
                raise ValueError(f"unknown op {kind}")

    def entry_keys(self, path=()):
        node, _, _ = self.resolve(list(path)) if path else (self.root, None, None)
        if isinstance(node, DictNode):
            return [e.key for e in node.entries if e.kind in ("dict", "value")]
        return []


def _last_key(path):
    k = path[-1]
    if isinstance(k, str) and "@" in k[1:] and not k.startswith("@"):
        return k.split("@")[0]
    return k


def _is_special(v):
    return isinstance(v, dict) and ("$big" in v or "__seq__" in v)


# --------------------------------------------------------------------------
# Serialisation (JSON -> OpenFOAM text)
# --------------------------------------------------------------------------

def _strip_suffix(k):
    if isinstance(k, str) and "@" in k[1:] and not k.startswith("@"):
        base, _, nth = k.rpartition("@")
        if nth.isdigit():
            return base
    return k


def _entry_text(key, value, ind):
    key = _strip_suffix(key)
    if key == "__list__":
        return ind + dumps_value(value, ind)
    if key.startswith("#"):
        return f"{ind}{key} {value}".rstrip()
    if key.startswith("$") and (value is None or value == "" or value == {}):
        return f"{ind}{key};"
    if isinstance(value, dict) and not _is_special(value):
        return f"{ind}{key}\n{ind}{{\n{_dict_body(value, ind + '    ')}{ind}}}"
    v = dumps_value(value, ind)
    pad = " " * max(1, 16 - len(key))
    return f"{ind}{key}{pad}{v};"


def _dict_body(d, ind):
    out = []
    prev_dict = False
    for i, (k, v) in enumerate(d.items()):
        if k == "__name__":
            continue
        is_d = isinstance(v, dict) and not _is_special(v)
        if i > 0 and (is_d or prev_dict):
            out.append("")
        out.append(_entry_text(k, v, ind))
        prev_dict = is_d
    return "\n".join(out) + ("\n" if out else "")


def dumps_value(value, ind=""):
    """Serialise a JSON value to OpenFOAM text (without trailing ';')."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _num(value)
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "$big" in value:
            raise ValueError("cannot serialise summarised big value")
        if "__seq__" in value:
            return " ".join(dumps_value(x, ind) for x in value["__seq__"])
        return "{\n" + _dict_body(value, ind + "    ") + ind + "}"
    if isinstance(value, (list, tuple)):
        if all(isinstance(x, (str, int, float)) for x in value):
            parts = [dumps_value(x) for x in value]
            line = "(" + " ".join(parts) + ")"
            if len(line) < 100:
                return line
            return "(\n" + "".join(f"{ind}    {p}\n" for p in parts) + ind + ")"
        lines = []
        for x in value:
            if isinstance(x, dict) and "__name__" in x and not _is_special(x):
                body = {k: v for k, v in x.items() if k != "__name__"}
                lines.append(_entry_text(x["__name__"], body, ind + "    "))
            elif isinstance(x, dict) and not _is_special(x):
                lines.append(f"{ind}    {{\n{_dict_body(x, ind + '        ')}{ind}    }}")
            else:
                lines.append(f"{ind}    {dumps_value(x, ind + '    ')}")
        return "(\n" + "\n".join(lines) + "\n" + ind + ")"
    return str(value)


def _num(x):
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    r = repr(float(x))
    return r


def header_banner(version="v2606"):
    return (
        "/*--------------------------------*- C++ -*----------------------------------*\\\n"
        "| =========                 |                                                 |\n"
        "| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |\n"
        f"|  \\\\    /   O peration     | Version:  {version:<38}|\n"
        "|   \\\\  /    A nd           | Website:  www.openfoam.com                      |\n"
        "|    \\\\/     M anipulation  |                                                 |\n"
        "\\*---------------------------------------------------------------------------*/\n"
    )


def new_file_text(obj_name, content, cls="dictionary", location=None, version="v2606", fmt="ascii"):
    """Full file text for a new dictionary. content: dict (JSON tree) or raw str."""
    hdr = {"version": "2.0", "format": fmt, "class": cls}
    if location:
        hdr["location"] = f'"{location}"'
    hdr["object"] = obj_name
    out = [header_banner(version), "FoamFile\n{\n"]
    for k, v in hdr.items():
        out.append(f"    {k:<12}{v};\n")
    out.append("}\n// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n\n")
    if isinstance(content, str):
        out.append(content.rstrip() + "\n")
    else:
        out.append(_dict_body_top(content))
    out.append("\n\n// ************************************************************************* //\n")
    return "".join(out)


def _dict_body_top(d):
    out = []
    for k, v in d.items():
        is_d = isinstance(v, dict) and not _is_special(v)
        if out and (is_d or (isinstance(v, list) and any(isinstance(x, dict) for x in v))):
            out.append("")
        out.append(_entry_text(k, v, ""))
        if is_d:
            out.append("")
    txt = "\n".join(out)
    return txt + "\n"


# --------------------------------------------------------------------------
# convenience
# --------------------------------------------------------------------------

def load(path):
    text, codec = read_text(path)
    return Doc(text, codec, path)


def loads(text):
    return Doc(text, "utf-8")


def save(doc, path=None):
    write_text(path or doc.path, doc.text, doc.codec)


# simple macro resolution for validation ------------------------------------

def resolve_macros(value, scope_chain, depth=0):
    """Replace $name tokens in a raw value string using dicts in scope_chain (innermost first)."""
    if not isinstance(value, str) or "$" not in value or depth > 8:
        return value

    def rep(m):
        name = m.group(1).strip("{}")
        for sc in scope_chain:
            if isinstance(sc, dict) and name in sc and isinstance(sc[name], str):
                return resolve_macros(sc[name], scope_chain, depth + 1)
        return m.group(0)
    return re.sub(r"\$(\{[^}]+\}|[A-Za-z_][\w.:]*)", rep, value)


def unquote(s):
    if isinstance(s, str) and len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    return s


def key_matches(key, name):
    """OpenFOAM key matching: quoted keys are regular expressions."""
    if key == name:
        return True
    if isinstance(key, str) and len(key) >= 2 and key[0] == '"' and key[-1] == '"':
        try:
            return re.fullmatch(key[1:-1], name) is not None
        except re.error:
            return False
    return False


def lookup(d, name):
    """Lookup with regex keys (last matching regex wins, exact match first)."""
    if not isinstance(d, dict):
        return None
    if name in d:
        return d[name]
    hit = None
    for k, v in d.items():
        if k.startswith('"') and key_matches(k, name):
            hit = v
    return hit
