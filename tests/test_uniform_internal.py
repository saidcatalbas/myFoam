"""The "uniformInternal" fix of the diagnostics panel (and the "Uniform yap" button of the initial-conditions panel):
a field whose internal list was written for another mesh gets a uniform internal value — the value of a fixed-value
boundary (inlet velocity, outlet pressure) or zero of the field's type — and the previous file is backed up.

    py -3 tests/test_uniform_internal.py      (or through tools/test-native.ps1)
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import app  # noqa: E402
import foamdict as fd  # noqa: E402

HEAD = "FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class {cls};\n    object {obj};\n}}\n"

FIELDS = {
    "U": ("volVectorField", "[0 1 -1 0 0 0 0]", "nonuniform List<vector> 3 ((1 0 0) (2 0 0) (3 0 0))",
          "    inlet { type fixedValue; value uniform (40 0 0); }\n"
          "    outlet { type inletOutlet; inletValue uniform (0 0 0); value nonuniform List<vector> 1 ((5 0 0)); }\n"
          "    walls { type noSlip; }\n"),
    "p": ("volScalarField", "[0 2 -2 0 0 0 0]", "nonuniform List<scalar> 3 (1 2 3)",
          "    inlet { type zeroGradient; }\n    outlet { type fixedValue; value uniform 0; }\n"
          "    walls { type zeroGradient; }\n"),
    "T": ("volScalarField", "[0 0 0 1 0 0 0]", "nonuniform List<scalar> 3 (300 301 302)",
          "    inlet { type fixedValue; value uniform 300; }\n    walls { type zeroGradient; }\n"),
    "V": ("volVectorField", "[0 1 -1 0 0 0 0]", "nonuniform List<vector> 2 ((1 1 1) (2 2 2))",
          "    walls { type slip; }\n"),
}


def write_case(root):
    c = os.path.join(root, "uni")
    os.makedirs(os.path.join(c, "0"))
    os.makedirs(os.path.join(c, "system"))
    with open(os.path.join(c, "system", "controlDict"), "w") as f:
        f.write(HEAD.format(cls="dictionary", obj="controlDict") + "application simpleFoam;\n")
    for name, (cls, dims, internal, bf) in FIELDS.items():
        with open(os.path.join(c, "0", name), "w") as f:
            f.write(HEAD.format(cls=cls, obj=name) + f"dimensions {dims};\ninternalField {internal};\n"
                    f"boundaryField\n{{\n{bf}}}\n")
    return c


def internal(c, name):
    """internalField as written in the file (whitespace normalised)"""
    import re
    txt = open(os.path.join(c, "0", name)).read()
    m = re.search(r"^internalField\s+([^;]*);", txt, re.M)
    assert m, txt
    return re.sub(r"\s+", " ", m.group(1)).strip()


def main():
    root = tempfile.mkdtemp(prefix="mf-uniform-")
    try:
        c = write_case(root)
        # the value is guessed from the boundaries: fixedValue inlet, fixedValue outlet, or zero of the right type
        want = {"U": "uniform (40 0 0)", "p": "uniform 0", "T": "uniform 300", "V": "uniform (0 0 0)"}
        for name, w in want.items():
            r = app.api_action({}, {"case": c, "action": "uniformInternal", "params": {"file": f"0/{name}"}})
            assert r.get("ok"), r
            got = internal(c, name)
            assert got == w, (name, got, w)
            print(f"  ok: {name} -> {got}")
        # boundaries are left alone (the outlet value list stays)
        txt = open(os.path.join(c, "0", "U")).read()
        assert "inletOutlet" in txt and "((5 0 0))" in txt, txt
        # an explicit value wins over the guess
        r = app.api_action({}, {"case": c, "action": "uniformInternal", "params": {"file": "0/T", "value": "uniform 310"}})
        assert internal(c, "T") == "uniform 310", internal(c, "T")
        print("  ok: explicit value")
        # the previous versions were backed up
        hist = [d for d, _, files in os.walk(c) if files and os.path.basename(d).startswith("0__")]
        assert hist, "no backup written"
        print("  ok: backups", len(hist))
        # a missing file is a 404, not a crash
        try:
            app.api_action({}, {"case": c, "action": "uniformInternal", "params": {"file": "0/nope"}})
            raise AssertionError("missing file accepted")
        except app.ApiError as e:
            assert e.status == 404, (e.status, e)
            print("  ok: missing file rejected")
        print("UNIFORM INTERNAL OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
