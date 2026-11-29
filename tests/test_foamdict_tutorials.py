"""Round-trip test of foamdict over every dictionary in the OpenFOAM tutorials.

Run inside WSL:  python3 tests/test_foamdict_tutorials.py [--foam]
"""
import json
import os
import random
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import foamdict as fd  # noqa: E402

TUT = os.environ.get("FOAM_TUTORIALS", "/usr/lib/openfoam/openfoam2606/tutorials")


def files():
    for root, _, fs in os.walk(TUT):
        for f in fs:
            p = os.path.join(root, f)
            if f.endswith((".m4", ".template")) or os.path.getsize(p) > 3_000_000:
                continue
            try:
                with open(p, "rb") as fh:
                    head = fh.read(2000)
            except OSError:
                continue
            if b"FoamFile" in head:
                yield p


def main():
    use_foam = "--foam" in sys.argv
    t0 = time.time()
    n = bad = rt_bad = 0
    samples = []
    for p in files():
        n += 1
        try:
            doc = fd.load(p)
        except Exception as e:  # noqa
            bad += 1
            print("EXC ", p, e)
            continue
        if doc.errors:
            bad += 1
            print("ERR ", p.replace(TUT + "/", ""), doc.errors[:2])
            continue
        j = doc.to_json(big=10**12)
        try:
            txt = fd.new_file_text("x", j)
        except Exception as e:
            rt_bad += 1
            print("SER ", p, e)
            continue
        d2 = fd.loads(txt)
        j2 = d2.to_json(big=10**12)
        if json.dumps(j, sort_keys=False) != json.dumps(j2, sort_keys=False):
            rt_bad += 1
            if rt_bad < 15:
                a, b = json.dumps(j), json.dumps(j2)
                k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), 0)
                print("RT  ", p.replace(TUT + "/", ""), "\n   ", a[max(0, k - 80):k + 80], "\n   ", b[max(0, k - 80):k + 80])
        elif use_foam and random.random() < 0.08 and "#" not in json.dumps(j) and "$" not in json.dumps(j):
            samples.append((p, txt))
    print(f"files={n} parseErrors={bad} roundTripMismatch={rt_bad} time={time.time()-t0:.1f}s")
    if use_foam:
        fails = 0
        with tempfile.TemporaryDirectory() as td:
            for p, txt in samples[:250]:
                f = os.path.join(td, "dict")
                with open(f, "w") as fh:
                    fh.write(txt)
                r = subprocess.run(["foamDictionary", f], capture_output=True, text=True)
                if r.returncode != 0:
                    fails += 1
                    print("FOAM", p.replace(TUT + "/", ""), (r.stderr or r.stdout)[-300:])
        print(f"foamDictionary checked={min(250, len(samples))} fails={fails}")


if __name__ == "__main__":
    main()
