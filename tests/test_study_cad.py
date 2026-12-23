"""Parametric study with CAD parameters (study.py kind 'cad', geomvariant.py, POST /api/study/geometry).

  1. plan: CAD parameter x boundary condition (factorial) -> variants share one geometry per CAD value combination;
     limits and refusals (more than 50 geometries, two models, CHT case, unknown name, model never sent)
  2. fit_background: the background box and the snappy box geometries follow the new surface's bounding box with the
     cell size kept
  3. put_geometry: face names / file name checked, files stored under <study>/geom/<gid>/; a study with geometries
     still missing does not run; the variant case gets the new surface, its box and a locationInMesh inside it
  4. pipeline: a 2D variant with zone bodies is meshed snappy -> extrudeMesh -> mesh2DEmpty -> topoSet (cadZones)
  5. server (own process, real OpenFOAM): channel + cylinder with diameter D -> three geometries uploaded, meshed and
     solved; a small 2D study

  py -3 tests/test_study_cad.py --unit     parts 1-4 (no server, no OpenFOAM: temporary case folders)
  py -3 tests/test_study_cad.py            + part 5 on a server of its own (MYFOAM_TEST_PORT, default 8816; needs
                                           node and OpenFOAM, e.g. through tools/test-native.ps1)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "server"))
import winsupport  # noqa: E402,F401
import cadzones as CZ  # noqa: E402
import foamdict as fd  # noqa: E402
import geomvariant as GV  # noqa: E402
import mesh2d as M2  # noqa: E402
import study as SD  # noqa: E402
import surfaces as SF  # noqa: E402
import templates as T  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8816)
BASE = f"http://127.0.0.1:{PORT}/api/"
FAILS = []


def check(cond, msg):
    if cond:
        print("ok:", msg)
    else:
        print("FAIL:", msg)
        FAILS.append(msg)


def error_of(fn):
    try:
        fn()
    except Exception as e:  # noqa
        return str(e)
    return None


def box_stl(mn, mx, regions=None, name="box"):
    """Closed box as ASCII STL; regions: {xmin: 'inlet', …} face → solid name (default: one solid 'name')."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    P = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = {"xmin": (0, 4, 7, 3), "xmax": (1, 2, 6, 5), "ymin": (0, 1, 5, 4), "ymax": (3, 7, 6, 2), "zmin": (0, 3, 2, 1), "zmax": (4, 5, 6, 7)}
    groups = {}
    for f, q in faces.items():
        groups.setdefault((regions or {}).get(f, name), []).append(q)
    out = []
    for r, qs in groups.items():
        out.append(f"solid {r}")
        for q in qs:
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                out.append("  facet normal 0 0 0\n    outer loop")
                for i in tri:
                    out.append("      vertex %.9g %.9g %.9g" % P[i])
                out.append("    endloop\n  endfacet")
        out.append(f"endsolid {r}")
    return "\n".join(out) + "\n"


CHANNEL = {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "walls", "zmax": "walls"}
U_FILE = """FoamFile { version 2.0; format ascii; class volVectorField; object U; }
dimensions [0 1 -1 0 0 0 0];
internalField uniform (0 0 0);
boundaryField
{
    inlet { type fixedValue; value uniform (1 0 0); }
    outlet { type zeroGradient; }
    walls { type noSlip; }
}
"""


def write(c, rel, text):
    p = os.path.join(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def model_json(name, params, exported=True):
    m = {"version": 1, "name": name, "nodes": [], "seq": 0, "params": params}
    if exported:
        m["exported"] = {"file": "kanal", "sig": "x"}
    return json.dumps(m)


def base_case(cht=False, exported=True):
    """<tmp>/base: snappy case, background box [-1,3]×[-1,2]×[-1,2] (h 0.1), surface kanal.stl = [0,1]³, wakeBox
    [0.5,1]×[0,1]×[0,1], CAD model 'kanal' (D = 0.1) and 'diger' (D = 1)."""
    root = tempfile.mkdtemp(prefix="mfsc_")
    c = os.path.join(root, "base")
    write(c, "system/controlDict", fd.new_file_text("controlDict", {"application": "simpleFoam", "startFrom": "startTime",
                                                                    "startTime": "0", "endTime": "10", "deltaT": "1"}, location="system"))
    bm = T.block_mesh_box((-1, -1, -1), (3, 2, 2), (40, 30, 30), {f: ("background", "patch") for f in CHANNEL})
    write(c, "system/blockMeshDict", fd.new_file_text("blockMeshDict", bm, location="system"))
    geo = [{"file": "kanal.stl", "type": "triSurfaceMesh", "name": "kanal"},
           {"name": "wakeBox", "type": "searchableBox", "min": "(0.5 0 0)", "max": "(1 1 1)"}]
    write(c, "system/snappyHexMeshDict", fd.new_file_text("snappyHexMeshDict", T.snappy_dict(geo, {"kanal": {"level": "(1 1)"}}, [0.5, 0.5, 0.5]),
                                                          location="system"))
    write(c, "constant/triSurface/kanal.stl", box_stl((0, 0, 0), (1, 1, 1), CHANNEL))
    write(c, "constant/transportProperties", fd.new_file_text("transportProperties", {"transportModel": "Newtonian", "nu": "1e-05"},
                                                              location="constant"))
    write(c, "0/U", U_FILE)
    for name, pars, ex in (("kanal", [{"name": "D", "expr": "0.1"}, {"name": "L", "expr": "2*D"}], exported),
                           ("diger", [{"name": "D", "expr": "1"}], True)):
        write(c, f"cad/{name}.json", model_json(name, pars, ex))
        if ex:                              # the copy POST /api/cad/export keeps of the model it sent
            write(c, f"cad/.exported/{name}.json", model_json(name, pars, ex))
    if cht:
        write(c, "constant/regionProperties", "regions (fluid (air) solid (wall));\n")
    return root, c


def cad_param(values, name="D", model="kanal"):
    return {"kind": "cad", "model": model, "name": name, "values": values}


def bc_param(values):
    return {"kind": "bc", "field": "U", "patch": "inlet", "values": values}


def pkg_for(mx, regions=CHANNEL, file="kanal", zones=None, twoD=None):
    return {"file": file, "stl": box_stl((0, 0, 0), mx, regions), "twoD": twoD, "zones": zones or [], "model": "kanal"}


def unit_plan():
    root, c = base_case()
    try:
        st = SD.plan(c, {"params": [cad_param([0.05, 0.1, 0.2]), bc_param([1, 2])], "mode": "factorial"})
        vs, gs = st["variants"], st.get("geometries") or []
        check(len(vs) == 6 and len(gs) == 3, f"CAD × bc: 6 varyant, 3 geometri ({len(vs)}, {len(gs)})")
        check([g["id"] for g in gs] == ["g01", "g02", "g03"] and all(g["ready"] is False for g in gs)
              and [g["values"]["p1"] for g in gs] == [0.05, 0.1, 0.2], f"geometriler sıralı, hazır değil: {gs}")
        by = {}
        for v in vs:
            by.setdefault(v["values"]["p1"], set()).add(v.get("geom"))
        check(all(len(s) == 1 and None not in s for s in by.values()) and len({next(iter(s)) for s in by.values()}) == 3,
              f"aynı D'li varyantlar aynı geometriyi paylaşıyor: {by}")
        p = st["params"][0]
        check(p["short"] == "D" and p["file"] == "kanal.stl" and SD.changes_mesh(p), f"CAD parametresi: kısa ad D, dosya kanal.stl: {p}")
        check("D_0.05" in vs[0]["dir"] and vs[0]["label"].startswith("D=0.05"), f"varyant adı parametre adıyla: {vs[0]['dir']} / {vs[0]['label']}")
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.01 * (i + 1) for i in range(51)])]}))
        check(e and "50" in e, f"51 geometri reddedildi: {e}")
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2]), cad_param([1, 2], model="diger")]}))
        check(e and "aynı model" in e, f"iki modelden CAD parametresi reddedildi: {e}")
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2], name="Yok")]}))
        check(e and "Yok" in e, f"bilinmeyen parametre adı reddedildi: {e}")
        e = error_of(lambda: SD.plan(c, {"params": [cad_param(["a", 0.2])]}))
        check(e is not None, f"sayı olmayan CAD değeri reddedildi: {e}")
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2], model="yok")]}))
        check(e is not None, f"olmayan CAD modeli reddedildi: {e}")
        # OAT: variants that leave D alone keep the base geometry (no upload, no re-mesh for the geometry)
        st = SD.plan(c, {"params": [cad_param([0.05, 0.2]), bc_param([2])], "mode": "oat"})
        check(len(st["geometries"]) == 2 and [v.get("geom") for v in st["variants"]] == [None, "g01", "g02", None],
              f"OAT: temel ve U varyantı taban geometride: {[v.get('geom') for v in st['variants']]}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    root, c = base_case(cht=True)
    try:
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2])]}))
        check(e and "çok bölgeli" in e.lower(), f"CHT vakasında CAD parametresi reddedildi: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    root, c = base_case(exported=False)
    try:
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2])]}))
        check(e and "gönder" in e, f"hiç gönderilmemiş model reddedildi: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    root, c = base_case()
    try:   # a background mesh of two blocks cannot be fitted to a new bounding box
        bm = fd.read_text(os.path.join(c, "system", "blockMeshDict"))[0]
        bm = bm.replace("hex (0 1 2 3 4 5 6 7) (40 30 30)", "hex (0 1 2 3 4 5 6 7) (40 30 30) simpleGrading (1 1 1)\n    hex (0 1 2 3 4 5 6 7) (40 30 30)")
        write(c, "system/blockMeshDict", bm)
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2])]}))
        check(e and "tek" in e, f"iki bloklu arka plan reddedildi: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def unit_fit():
    root, c = base_case()
    try:
        notes = GV.fit_background(c, ([0, 0, 0], [1, 1, 1]), ([0, 0, 0], [2, 1, 1]))
        bg = SD.blockmesh_info(c)
        j = fd.load(os.path.join(c, "system", "blockMeshDict")).to_json()
        verts = [T.parse_vec(x) for x in __import__("re").findall(r"\(([^()]*)\)", j["vertices"])]
        xs = sorted({round(v[0], 9) for v in verts})
        ys = sorted({round(v[1], 9) for v in verts})
        check(xs == [-2, 6] and ys == [-1, 2] and bg["blocks"] == [[80, 30, 30]], f"arka plan kutusu x [-2, 6], 80 hücre: {xs} {ys} {bg['blocks']} {notes}")
        sn = fd.load(os.path.join(c, "system", "snappyHexMeshDict"))
        wmn, wmx = T.parse_vec(sn.get_text(["geometry", "wakeBox", "min"])), T.parse_vec(sn.get_text(["geometry", "wakeBox", "max"]))
        check([round(x, 9) for x in wmn] == [1, 0, 0] and [round(x, 9) for x in wmx] == [2, 1, 1], f"wakeBox aynı eşlemeyle: {wmn} {wmx}")
        check(any("80" in n for n in notes), f"not: {notes}")
    finally:
        shutil.rmtree(root, ignore_errors=True)


class _NoHooks:
    apps = None

    def submit(self, *a):
        raise AssertionError("çalışmamalıydı")

    def job(self, jid):
        return None

    def running_for(self, case):
        return None

    def stop(self, *a):
        pass


def unit_put():
    root, c = base_case()
    try:
        st = SD.create(c, {"params": [cad_param([0.05, 0.1, 0.2]), bc_param([1, 2])], "mode": "factorial"})
        sdir = st["dir"]
        e = error_of(lambda: SD.put_geometry(sdir, "g01", pkg_for((2, 1, 1), regions={**CHANNEL, "xmin": "giris"})))
        check(e and "yüz adları" in e and "giris" in e, f"farklı yüz adlı geometri reddedildi: {e}")
        e = error_of(lambda: SD.put_geometry(sdir, "g01", pkg_for((2, 1, 1), file="baska")))
        check(e and "kanal.stl" in e, f"farklı dosya adlı geometri reddedildi: {e}")
        e = error_of(lambda: SD.put_geometry(sdir, "g09", pkg_for((2, 1, 1))))
        check(e and "g09" in e, f"olmayan geometri kimliği reddedildi: {e}")
        g = SD.put_geometry(sdir, "g01", pkg_for((2, 1, 1)))
        gd = os.path.join(sdir, "geom", "g01")
        check(g["ready"] is True and os.path.isfile(os.path.join(gd, "kanal.stl")) and os.path.isfile(os.path.join(gd, "package.json")),
              f"geometri yüklendi: {g} {os.listdir(gd) if os.path.isdir(gd) else None}")
        check(SD.load(sdir)["geometries"][0]["ready"] is True, "study.json'da hazır")
        e = error_of(lambda: SD.Runner.start_for(sdir, _NoHooks()))
        check(e and "Geometri bekleniyor" in e and "g02" in e and "g03" in e and "g01" not in e, f"eksik geometriyle çalışmaz: {e}")
        # the variant: new surface, background box fitted, locationInMesh inside the new channel (internal flow)
        # snappy's refinement level fields of the old mesh (binary) are dropped with it, without notes
        lvl = b'FoamFile { format binary; class volScalarField; object cellLevel; }\ninternalField nonuniform List<scalar> 2(\x00\x01);\n'
        for fn in ("cellLevel", "pointLevel"):
            with open(os.path.join(c, "0", fn), "wb") as f:
                f.write(lvl)
        st = SD.load(sdir)
        v = next(x for x in st["variants"] if x.get("geom") == "g01")
        r = SD.make_variant(st, v)
        vc = r["path"]
        mn, mx = SF.read_any(os.path.join(vc, "constant", "triSurface", "kanal.stl")).bounds()
        bm = SD.blockmesh_info(vc)
        loc = T.parse_vec(fd.load(os.path.join(vc, "system", "snappyHexMeshDict")).get_text(["castellatedMeshControls", "locationInMesh"]))
        check(r["remesh"] and [round(x, 9) for x in mx] == [2, 1, 1] and bm["blocks"] == [[80, 30, 30]],
              f"varyant: yeni yüzey ve kutu ({mx}, {bm['blocks']}), remesh {r['remesh']}")
        check(0 < loc[0] < 2 and 0 < loc[1] < 1 and 0 < loc[2] < 1, f"locationInMesh yeni kanalın içinde: {loc}")
        check(not any(os.path.exists(os.path.join(vc, "0", fn)) for fn in ("cellLevel", "pointLevel"))
              and not any("Level" in n for n in r["notes"]), f"eski mesh düzey alanları silindi, not yok: {r['notes']}")
        check(fd.load(os.path.join(c, "system", "blockMeshDict")).to_json()["blocks"].count("40 30 30") == 1
              and SF.read_any(os.path.join(c, "constant", "triSurface", "kanal.stl")).bounds()[1][0] == 1, "taban vaka değişmedi")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def unit_sent_model():
    """The study is built from the model as it was sent (cad/.exported/<model>.json), frozen into the study at create:
    edits after Mesh'e gönder (or a later send) do not reach a study's geometries."""
    root, c = base_case()
    try:
        write(c, "cad/kanal.json", model_json("kanal", [{"name": "D", "expr": "0.3"}, {"name": "W", "expr": "1"}]))
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.5], name="W")], "mode": "factorial"}))
        check(e and "'W'" in e, f"gönderimden sonra eklenen parametre kullanılamaz: {e}")
        st = SD.create(c, {"params": [cad_param([0.05, 0.2])], "mode": "factorial"})
        p = next(x for x in st["params"] if x["kind"] == "cad")
        check(p.get("baseValue") == 0.1, f"taban değer gönderilen modelden: {p.get('baseValue')}")
        m = SD.cad_model(st["dir"])
        check([q["expr"] for q in m["params"]] == ["0.1", "2*D"], f"çalışmanın modeli gönderilen sürüm: {m['params']}")
        write(c, "cad/.exported/kanal.json", model_json("kanal", [{"name": "D", "expr": "0.7"}]))
        check(SD.cad_model(st["dir"])["params"][0]["expr"] == "0.1", "sonraki gönderim var olan çalışmayı değiştirmez")
        os.remove(os.path.join(c, "cad", ".exported", "kanal.json"))
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.05])], "mode": "factorial"}))
        check(e and "gönderilmedi" in e, f"gönderilmiş kopya yoksa yeniden gönderilmeli: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def unit_gid():
    """A geometry id read from study.json is a path component: anything but gNN is refused (put and variant)."""
    root, c = base_case()
    try:
        st = SD.create(c, {"params": [cad_param([0.05, 0.2])], "mode": "factorial"})
        sdir = st["dir"]
        sp = os.path.join(sdir, "study.json")
        with open(sp, encoding="utf-8") as f:
            raw = json.load(f)
        bad = os.path.join("..", "..", "kacak")
        raw["geometries"][0]["id"] = bad
        for v in raw["variants"]:
            if v.get("geom") == "g01":
                v["geom"] = bad
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        out = os.path.normpath(os.path.join(sdir, "geom", bad))
        e = error_of(lambda: SD.put_geometry(sdir, bad, pkg_for((2, 1, 1))))
        check(e and "geçersiz" in e.lower() and not os.path.exists(out), f"yol içeren geometri kimliği reddedildi: {e}")
        st = SD.load(sdir)
        v = next(x for x in st["variants"] if x.get("geom") == bad)
        e = error_of(lambda: SD.make_variant(st, v))
        check(e and "geçersiz" in e.lower(), f"varyantta yol içeren geometri kimliği reddedildi: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def unit_pipeline():
    root, c = base_case()
    try:
        zone = {"name": "rotor", "kind": "mrf", "level": 0, "stl": box_stl((0.3, 0.3, 0), (0.6, 0.6, 0.02), name="rotor"),
                "mrf": {"omega": 10, "axis": [0, 0, 1], "origin": [0.45, 0.45, 0], "nonRotating": ["walls"], "rotating": []}}
        p = {"file": "kanal", "stl": box_stl((0, 0, 0), (1, 1, 0.02), CHANNEL), "twoD": {"z0": 0, "z1": 0.02}, "zones": [zone], "model": "kanal"}
        p["file"] += ".stl"
        CZ.apply_package(c, p)
        M2.setup(c)
        steps, app = SD.pipeline(c, True)
        names = [(s.get("app") or s.get("fn")) + (" " + " ".join(s["args"]) if s.get("args") else "") for s in steps]
        i = names.index("snappyHexMesh -overwrite")
        check(names[i:i + 5] == ["snappyHexMesh -overwrite", "extrudeMesh", "mesh2DEmpty", "topoSet -dict system/topoSetDict.cadZones", "cadZonesCheck"]
              and "surfaceFeatureExtract" not in names, f"2B + bölge boru hattı: {names}")
        steps, app = SD.pipeline(c, False)
        check(not any((s.get("app") or s.get("fn")) in ("extrudeMesh", "topoSet", "cadZonesCheck") for s in steps), "mesh yeniden kurulmazsa bu adımlar yok")
        # 1.13.0: expression baseValue (L = 2*D = 0.2), topoSetDict.cadZones in MESH_DICTS, with_mesh_report order
        stL = SD.plan(c, {"params": [cad_param([0.1, 0.3], name="L")], "mode": "factorial"})
        check(abs((stL["params"][0].get("baseValue") or 0) - 0.2) < 1e-12, f"ifade parametresi baseValue (2*D=0.2): {stL['params'][0]}")
        check(SD.changes_mesh({"kind": "dict", "file": "system/topoSetDict.cadZones"}), "topoSetDict.cadZones changes_mesh True")
        import app as APP
        wmr = APP.with_mesh_report([{"app": "blockMesh"}, {"app": "snappyHexMesh"}, {"app": "extrudeMesh"},
                                    {"fn": "mesh2DEmpty"}, {"app": "topoSet"}, {"fn": "cadZonesCheck"}, {"app": "simpleFoam"}])
        seq = [s.get("app") or s.get("fn") for s in wmr]
        check(seq.index("meshReport") == seq.index("cadZonesCheck") + 1, f"with_mesh_report sırası (mesh2DEmpty/cadZonesCheck sonrası): {seq}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    # non-literal vertex in blockMeshDict rejected upfront at SD.plan()
    root, c = base_case()
    try:
        bm = fd.read_text(os.path.join(c, "system", "blockMeshDict"))[0]
        bm = bm.replace("(-1 -1 -1)", "($x0 -1 -1)")
        write(c, "system/blockMeshDict", bm)
        e = error_of(lambda: SD.plan(c, {"params": [cad_param([0.1, 0.2])]}))
        check(e and "köşeleri" in e, f"değişken köşeli blockMeshDict başta reddedildi: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def unit():
    unit_plan()
    unit_sent_model()
    unit_gid()
    unit_fit()
    unit_put()
    unit_pipeline()


# ---------------------------------------------------------------------------------------------------------------------
def call(method, path, body=None, params=None, timeout=300):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def run(case, steps, timeout=1200):
    job = call("POST", "run", {"case": case, "steps": steps})
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = call("GET", "job", params={"id": job["id"]})
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(1.0)
    raise AssertionError("iş zaman aşımına uğradı")


def steps_of(j):
    return [(s.get("name") or s.get("app") or s.get("fn"), s.get("status")) for s in j["steps"]]


def wait_study(d, timeout=1500):
    t0 = time.time()
    while True:
        st = call("GET", "study", params={"dir": d})
        if not st["live"]["running"] and st["status"] != "running":
            return st
        if time.time() - t0 > timeout:
            raise AssertionError(f"çalışma bitmedi: {st['status']} {[v['status'] for v in st['variants']]}")
        time.sleep(2)


def payload():
    node = shutil.which("node")
    if not node:
        return None
    pr = subprocess.run([node, os.path.join(HERE, "cad", "make_study_pkgs.mjs")], capture_output=True, text=True, encoding="utf-8")
    if pr.returncode != 0:
        raise RuntimeError(pr.stderr[-2000:])
    return json.loads(pr.stdout)


def snappy_params(file, regions, location, body="silindir", two_d=False):
    """What the snappy wizard writes: far-field faces at level (0 0) as patches, the body refined (walls)."""
    nm = file[:-4]
    coarse = {n: {"level": "(0 0)", "patchInfo": {"type": "patch"}} for n in regions if n in ("inlet", "outlet", "sides")}
    p = {"geometry": [{"file": file, "type": "triSurfaceMesh", "name": nm, "regions": {n: {"name": n} for n in regions}}],
         "refinementSurfaces": {nm: {"level": "(2 2)", "patchInfo": {"type": "wall"}, "regions": coarse}},
         "location": location, "features": [], "regions": {}, "layers": {}, "addLayers": False}
    if two_d:
        p["snapControls"] = {"explicitFeatureSnap": "false", "implicitFeatureSnap": "true"}
    return p


def base_case_on_server(name, part, made, two_d=False):
    """Base case as a user builds it: CAD export, background box (h 0.05) / 2D set-up, snappy, mesh, roles, 3 steps."""
    case = call("POST", "cases/create", {"name": name, "mode": "template", "solver": "simpleFoam", "simType": "laminar",
                                         "box": {"min": [0, 0, 0], "max": [1, 1, 1], "cells": [2, 2, 2]}})["path"]
    made.append(case)
    b = part["base"]
    model = dict(part["model"], exported={"file": b["file"], "sig": "test"})
    call("POST", "cad/export", {"case": case, "name": model["name"], "file": b["file"], "stl": b["stl"], "twoD": b["twoD"],
                                "zones": b["zones"], "model": model})
    surf = b["file"] + ".stl"
    if two_d:
        r = call("POST", "mesh2d/setup", {"case": case})
        surf_used, regions = r["surface"], r["regions"]
    else:
        mn, mx = SF.read_any(os.path.join(case, "constant", "triSurface", surf)).bounds()
        pad = 0.02 * max(h - l for l, h in zip(mn, mx))
        lo, hi = [float(x - pad) for x in mn], [float(x + pad) for x in mx]
        cells = [max(1, int(round((h - l) / 0.05))) for l, h in zip(lo, hi)]
        call("POST", "template/dict", {"case": case, "kind": "blockMeshBox", "params": {
            "min": lo, "max": hi, "cells": cells, "patches": {f: ["background", "patch"] for f in CHANNEL}}})
        surf_used, regions = surf, b["info"]["patches"]
    loc = call("POST", "locate", {"case": case, "mode": "internal"})["location"]
    call("POST", "template/dict", {"case": case, "kind": "snappy", "params": snappy_params(surf_used, regions, loc, two_d=two_d)})
    call("POST", "mesh/intent", {"case": case, "mode": "internal"})
    steps = [{"app": "blockMesh"}, {"app": "snappyHexMesh", "args": ["-overwrite"]}]
    if two_d:
        steps += [{"app": "extrudeMesh", "name": "extrudeMesh (2B)"}, {"fn": "mesh2DEmpty", "name": "2B: front / back → empty"}]
    j = run(case, steps + [{"app": "checkMesh", "allowFail": True}])
    check(j["status"] == "done", f"{name}: taban mesh ({j['status']}: {j.get('error')}; {steps_of(j)})")
    roles = call("GET", "template/guessroles", params={"case": case})["roles"]
    roles.update({"inlet": "velocityInlet", "outlet": "pressureOutlet", "silindir": "wall"})
    call("POST", "template/roles", {"case": case, "roles": roles, "params": {"inlet": {"U": "(1 0 0)"}}})
    call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [
        {"op": "set", "path": ["endTime"], "value": "3"}, {"op": "set", "path": ["writeInterval"], "value": "3"}]})
    return case


def check_variant(v, two_d=False):
    vc = v["path"]
    file = next(f for f in os.listdir(os.path.join(vc, "constant", "triSurface")) if f.endswith(".stl") and not f.endswith("_2d.stl"))
    surf = SF.read_any(os.path.join(vc, "constant", "triSurface", file))
    loc = T.parse_vec(fd.load(os.path.join(vc, "system", "snappyHexMeshDict")).get_text(["castellatedMeshControls", "locationInMesh"]))
    smn, smx = surf.bounds()
    if two_d:
        check(smn[0] < loc[0] < smx[0] and smn[1] < loc[1] < smx[1], f"{v['dir']}: locationInMesh dilimin xy'sinde: {loc}")
    else:
        check(bool(SF.inside_any([surf], loc)), f"{v['dir']}: locationInMesh akışkanda: {loc}")
        bb = SD.blockmesh_info(vc)
        j = fd.load(os.path.join(vc, "system", "blockMeshDict")).to_json()
        verts = [T.parse_vec(x) for x in __import__("re").findall(r"\(([^()]*)\)", j["vertices"])]
        vmn = [min(p[i] for p in verts) for i in range(3)]
        vmx = [max(p[i] for p in verts) for i in range(3)]
        check(all(vmn[i] < smn[i] and vmx[i] > smx[i] for i in range(3)), f"{v['dir']}: arka plan kutusu yüzeyi içeriyor {vmn} {vmx} ⊃ {list(smn)} {list(smx)} ({bb['blocks']})")
    j = run(vc, [{"app": "checkMesh", "allowFail": True}])
    log = fd.read_text(os.path.join(vc, "logs", "log.checkMesh"))[0]
    check("Mesh OK" in log, f"{v['dir']}: checkMesh Mesh OK")
    return surf


def server():
    pay = payload()
    if pay is None:
        print("(node yok: sunucu kısmı atlandı)")
        return
    for k in ("three", "two"):
        ps = [pay[k]["base"]] + list(pay[k]["variants"].values())
        check(all(not p["errors"] and p["info"]["nOpen"] == 0 for p in ps), f"{k}: CAD paketleri hatasız ve kapalı")
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    made = []
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        check("ext_study" in call("GET", "ext")["loaded"], "ext_study yüklendi")

        # --- 3D: D = 0.05 / 0.1 / 0.2 (the tunnel follows the cylinder: 0.5 … 2 m long)
        part = pay["three"]
        case = base_case_on_server("studyCad3d", part, made)
        sent = os.path.join(case, "cad", ".exported", "kanal.json")
        check(os.path.isfile(sent), "cad/export gönderilen modelin kopyasını tuttu (cad/.exported/kanal.json)")
        opts = call("GET", "study/options", params={"case": case})
        check([(m["model"], [p["name"] for p in m["params"]], m["exported"]) for m in opts["cad"]] == [("kanal", ["D"], "kanal")],
              f"seçenekler CAD modelini listeliyor: {opts['cad']}")
        st = call("POST", "study/create", {"case": case, "params": [{"kind": "cad", "model": "kanal", "name": "D", "values": [0.05, 0.1, 0.2]}],
                                           "mode": "factorial", "forces": False, "parallel": 2})
        sdir = st["dir"]
        made.append(sdir)
        cm = call("GET", "study/cadmodel", params={"dir": sdir})["model"]
        check(cm["name"] == "kanal" and [q["name"] for q in cm["params"]] == ["D"], f"çalışmanın donmuş modeli: {cm.get('params')}")
        check(len(st["geometries"]) == 3 and [v["dir"].split("__")[-1] for v in st["variants"]] == ["D_0.05", "D_0.1", "D_0.2"],
              f"3 geometri, varyant adları D_…: {[v['dir'] for v in st['variants']]}")
        e = None
        try:
            call("POST", "study/run", {"dir": sdir})
        except RuntimeError as ex:
            e = str(ex)
        check(e and "409" in e and "Geometri bekleniyor" in e, f"geometri yüklenmeden çalışmaz: {e}")
        for g in st["geometries"]:
            D = g["values"]["p1"]
            pk = part["base"] if D == 0.1 else part["variants"][f"{D:g}"]
            r = call("POST", "study/geometry", {"study": sdir, "gid": g["id"], "package": pk})
            check(r["geometry"]["ready"], f"{g['id']} (D = {D:g}) yüklendi; eksik {r['missing']}")
        call("POST", "study/run", {"dir": sdir})
        st = wait_study(sdir)
        check(all(v["status"] == "done" for v in st["variants"]),
              f"3B varyantlar bitti: {[(v['dir'], v['status'], v.get('error')) for v in st['variants']]}")
        spans = []
        for v in st["variants"]:
            s = check_variant(v)
            spans.append(round(float(s.bounds()[1][0] - s.bounds()[0][0]), 6))
        check(spans == [0.5, 1.0, 2.0], f"varyant yüzeyleri D ile ölçekli (x boyu 10·D): {spans}")
        nt = st["variants"][2].get("notes") or []
        check(any("Arka plan kutusu" in n for n in nt) and not any("Level" in n for n in nt), f"D = 0.2 notu: {nt}")

        # --- 2D: base D = 0.1 and one variant D = 0.15
        part = pay["two"]
        case = base_case_on_server("studyCad2d", part, made, two_d=True)
        st = call("POST", "study/create", {"case": case, "params": [{"kind": "cad", "model": "kanal2d", "name": "D", "values": [0.15]}],
                                           "forces": False})
        sdir = st["dir"]
        made.append(sdir)
        call("POST", "study/geometry", {"study": sdir, "gid": "g01", "package": part["variants"]["0.15"]})
        call("POST", "study/run", {"dir": sdir})
        st = wait_study(sdir)
        v = st["variants"][0]
        check(v["status"] == "done", f"2B varyant bitti: {v['status']} {v.get('error')}")
        vc = v["path"]
        logs = os.listdir(os.path.join(vc, "logs"))
        check("log.extrudeMesh" in logs and "log.surfaceFeatureExtract" not in logs, f"2B varyantta extrudeMesh çalıştı: {sorted(logs)}")
        check_variant(v, two_d=True)
        m = __import__("polymesh").Mesh(os.path.join(vc, "constant", "polyMesh"))
        zs = sorted({round(float(z), 9) for z in m.points[:, 2]})
        check(len(zs) == 2, f"2B varyant mesh'i tek hücre kalın: {zs}")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if not os.environ.get("MYFOAM_TEST_KEEP"):
            for d in made:
                shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unit()
    if "--unit" not in sys.argv:
        server()
    if FAILS:
        print(f"\n{len(FAILS)} FAIL")
        sys.exit(1)
    print("\nALL OK")
