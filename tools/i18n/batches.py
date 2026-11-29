"""Split strings.json into translation batches, check finished batches, and merge them into web/js/i18n/en.json.

    py -3 tools/i18n/batches.py split 5            -> tools/i18n/work/batch_1.json … batch_5.json
    py -3 tools/i18n/batches.py check work/en_3.json   (validates one translated batch against its source)
    py -3 tools/i18n/batches.py merge              -> web/js/i18n/en.json (+ keeps manual additions from extra.json)
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORK = os.path.join(HERE, "work")
PH = re.compile(r"\{\d+\}")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def split(n):
    items = load(os.path.join(HERE, "strings.json"))
    os.makedirs(WORK, exist_ok=True)
    total = sum(len(e["src"]) for e in items)
    per, batches, cur, size = total / n, [], [], 0
    for e in items:                      # items are grouped by file: keep files together where possible
        cur.append({"src": e["src"], "kind": e["kind"], "file": e["files"][0]})
        size += len(e["src"])
        if size >= per and len(batches) < n - 1:
            batches.append(cur); cur, size = [], 0
    batches.append(cur)
    for i, b in enumerate(batches, 1):
        with open(os.path.join(WORK, f"batch_{i}.json"), "w", encoding="utf-8") as f:
            json.dump(b, f, ensure_ascii=False, indent=0)
        print(f"batch_{i}.json: {len(b)} strings, {sum(len(x['src']) for x in b)} chars")


def check(path):
    path = os.path.join(HERE, path) if not os.path.isabs(path) else path
    k = re.search(r"en_(\d+)\.json$", path).group(1)
    src = load(os.path.join(WORK, f"batch_{k}.json"))
    tr = load(path)
    problems = []
    for e in src:
        s = e["src"]
        if s not in tr:
            problems.append(f"missing: {s[:80]!r}")
            continue
        t = tr[s]
        if not isinstance(t, str) or not t.strip():
            problems.append(f"empty: {s[:80]!r}")
        elif sorted(PH.findall(s)) != sorted(PH.findall(t)):
            problems.append(f"placeholders differ: {s[:60]!r} -> {t[:60]!r}")
        elif re.search(r"[çğıöşüÇĞİÖŞÜ]", t) and not re.search(r"[çğıöşüÇĞİÖŞÜ]", s.split("`")[0][:0] or "x"):
            # Turkish letters left in the English text (allowed only inside quoted/backticked names)
            stripped = re.sub(r"`[^`]*`|'[^']*'|\"[^\"]*\"", "", t)
            if re.search(r"[çğıöşüÇĞİÖŞÜ]", stripped):
                problems.append(f"turkish left: {t[:80]!r}")
    extra = set(tr) - {e["src"] for e in src}
    for x in list(extra)[:5]:
        problems.append(f"unknown key: {x[:60]!r}")
    print(f"{os.path.basename(path)}: {len(src)} source strings, {len(tr)} translated, {len(problems)} problems")
    for p in problems[:60]:
        print("  " + p)
    return not problems


def merge():
    out = {}
    for f in sorted(os.listdir(WORK)):
        if f.startswith("en_") and f.endswith(".json"):
            out.update(load(os.path.join(WORK, f)))
    extra = os.path.join(HERE, "extra.json")
    if os.path.exists(extra):
        out.update(load(extra))
    out = {k: v for k, v in out.items() if isinstance(v, str) and v.strip() and v != k}
    exact = {k: v for k, v in out.items() if not PH.search(k)}
    patterns = [[k, v] for k, v in out.items() if PH.search(k) and re.search(r"[A-Za-zçğıöşüÇĞİÖŞÜ]", PH.sub("", k))]
    patterns.sort(key=lambda kv: -len(PH.sub("", kv[0])))      # most specific (longest literal text) first
    dst = os.path.join(ROOT, "web", "js", "i18n", "en.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"exact": exact, "patterns": patterns}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"en.json: {len(exact)} exact, {len(patterns)} patterns, {os.path.getsize(dst) // 1024} KB")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "split":
        split(int(sys.argv[2]))
    elif cmd == "check":
        sys.exit(0 if check(sys.argv[2]) else 1)
    elif cmd == "merge":
        merge()
