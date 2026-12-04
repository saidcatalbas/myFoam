"""More interface languages (de, es, zh …) built on top of the English dictionary.

  py -3 tools/i18n/ml.py split <lang> [--size 300]   chunks of entries <lang>.json doesn't have yet:
                                                      work/ml/<lang>_src_NN.json  [{"k": turkish, "en": english}, …]
  py -3 tools/i18n/ml.py check <lang>                 checks every work/ml/<lang>_NN.json against its source chunk
  py -3 tools/i18n/ml.py merge <lang>                 web/js/i18n/<lang>.json from the existing file + work/ml/<lang>_NN.json

A translated chunk work/ml/<lang>_NN.json is an object {turkish: translation} for every "k" of the source chunk.
Placeholders {0} {1} … must be kept exactly; OpenFOAM names (solvers, utilities, BC types, keywords, field names,
file paths) stay as they are.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
I18N = os.path.join(ROOT, "web", "js", "i18n")
WORK = os.path.join(HERE, "work", "ml")
PH = re.compile(r"\{\d+\}")


def load(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def entries():
    en = load(os.path.join(I18N, "en.json"))
    out = [{"k": k, "en": v} for k, v in en["exact"].items()]
    out += [{"k": k, "en": v, "pattern": True} for k, v in en["patterns"]]
    return out


def have(lang):
    d = load(os.path.join(I18N, f"{lang}.json"), {"exact": {}, "patterns": []})
    return set(d["exact"]) | {k for k, _ in d["patterns"]}


def split(lang, size=300):
    done = have(lang)
    todo = [e for e in entries() if e["k"] not in done]
    os.makedirs(WORK, exist_ok=True)
    start = 1 + max([int(m.group(1)) for f in os.listdir(WORK) for m in [re.match(rf"{lang}_src_(\d+)\.json$", f)] if m] or [0])
    n = 0
    for i in range(0, len(todo), size):
        save(os.path.join(WORK, f"{lang}_src_{start + n:02d}.json"), todo[i:i + size])
        n += 1
    print(f"{lang}: {len(todo)} entries to translate in {n} chunk(s) from {lang}_src_{start:02d}")


def chunks(lang):
    for f in sorted(os.listdir(WORK)):
        m = re.match(rf"{lang}_src_(\d+)\.json$", f)
        if m:
            yield m.group(1), os.path.join(WORK, f), os.path.join(WORK, f"{lang}_{m.group(1)}.json")


def check(lang):
    bad = 0
    for nn, src, dst in chunks(lang):
        s = load(src)
        d = load(dst)
        if d is None:
            print(f"{lang}_{nn}: not translated yet")
            continue
        for e in s:
            v = d.get(e["k"])
            if not isinstance(v, str) or not v.strip():
                print(f"{lang}_{nn}: missing: {e['k'][:70]!r}")
                bad += 1
            elif sorted(PH.findall(v)) != sorted(PH.findall(e["k"])):
                print(f"{lang}_{nn}: placeholders differ: {e['k'][:50]!r} -> {v[:50]!r}")
                bad += 1
    print(f"{lang}: {bad} problem(s)")
    return bad


def merge(lang):
    cur = load(os.path.join(I18N, f"{lang}.json"), {"exact": {}, "patterns": []})
    tr = {k: v for k, v in cur["exact"].items()}
    trp = {k: v for k, v in cur["patterns"]}
    for nn, src, dst in chunks(lang):
        d = load(dst)
        if d is None:
            continue
        for e in load(src):
            v = d.get(e["k"])
            if not isinstance(v, str) or not v.strip() or sorted(PH.findall(v)) != sorted(PH.findall(e["k"])):
                continue
            (trp if e.get("pattern") else tr)[e["k"]] = v
    en = load(os.path.join(I18N, "en.json"))
    out = {"exact": {k: tr[k] for k in en["exact"] if k in tr},
           "patterns": [[k, trp[k]] for k, _ in en["patterns"] if k in trp]}
    save(os.path.join(I18N, f"{lang}.json"), out)
    print(f"{lang}.json: {len(out['exact'])} exact, {len(out['patterns'])} patterns "
          f"(English has {len(en['exact'])} / {len(en['patterns'])})")


if __name__ == "__main__":
    cmd, lang = sys.argv[1], sys.argv[2]
    if cmd == "split":
        size = int(sys.argv[sys.argv.index("--size") + 1]) if "--size" in sys.argv else 300
        split(lang, size)
    elif cmd == "check":
        sys.exit(1 if check(lang) else 0)
    elif cmd == "merge":
        merge(lang)
    else:
        sys.exit(__doc__)
