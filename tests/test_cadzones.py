"""Zone bodies from CAD (cadzones.py, ext_cadzones.py, locate.py): package validation, porous coefficients, the record
and the zone dictionaries (snappy geometry / refinementRegions, topoSetDict.cadZones, MRFProperties, fvOptions), the
2D copies, locationInMesh without zone bodies, and the mesh pipeline with real OpenFOAM.

  py -3 tests/test_cadzones.py --unit     no server, no OpenFOAM (temporary case folders)
  py -3 tests/test_cadzones.py            + the routes and the meshing on a server of its own (MYFOAM_TEST_PORT,
                                          default 8815; needs node and OpenFOAM, e.g. through tools/test-native.ps1)
"""
from __future__ import annotations

import json
import math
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
import locate as LOC  # noqa: E402
import mesh2d as M2  # noqa: E402
import polymesh as pm  # noqa: E402
import surfaces as SF  # noqa: E402
import templates as T  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8815)
BASE = f"http://127.0.0.1:{PORT}/api/"
FAILS = []


def check(cond, msg):
    if cond:
        print("ok:", msg)
    else:
        print("FAIL:", msg)
        FAILS.append(msg)


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    except Exception:  # noqa
        return False
    return False


def box_stl(mn, mx, regions=None, name="box"):
    """Closed box as ASCII STL; regions: {inlet: xmin…} face → solid name (default: one solid 'name')."""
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


def new_case(nu=True, snappy=True):
    d = tempfile.mkdtemp(prefix="mfcz_")
    for sub in ("system", "constant/triSurface", "constant/polyMesh", "0"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    if nu:
        fd.write_text(os.path.join(d, "constant", "transportProperties"),
                      fd.new_file_text("transportProperties", {"transportModel": "Newtonian", "nu": "1e-05"}, location="constant"))
    if snappy:
        geo = [{"file": "kanal.stl", "type": "triSurfaceMesh", "name": "kanal"}]
        content = T.snappy_dict(geo, {"kanal": {"level": "(1 1)"}}, [0, 0, 0])
        fd.write_text(os.path.join(d, "system", "snappyHexMeshDict"), fd.new_file_text("snappyHexMeshDict", content, location="system"))
    return d


def zone(name, kind, level=0, mn=(-0.1, -0.1, -0.1), mx=(0.1, 0.1, 0.1), **kw):
    z = {"name": name, "kind": kind, "level": level, "stl": box_stl(mn, mx, name=name)}
    if kind == "mrf":
        z["mrf"] = {"omega": 1000 * 2 * math.pi / 60, "axis": [1, 0, 0], "origin": [0, 0, 0], "nonRotating": ["walls"], "rotating": []}
    if kind == "porous":
        z["porous"] = {"dp": 100, "U": 1, "L": 0.1, "model": kw.get("model", "inertial"), "aniso": 1000, "rho": 1.2, "e1": [1, 0, 0], "e3": [0, 0, 1]}
    return z


def pkg(zones, file="kanal.stl", twoD=None, stl=None):
    return {"file": file, "stl": stl or box_stl((-0.5, -0.2, -0.2), (0.5, 0.2, 0.2), CHANNEL), "twoD": twoD, "zones": zones, "model": "kanal"}


def read(c, rel):
    return fd.read_text(os.path.join(c, rel))[0]


def doc(c, rel):
    return fd.load(os.path.join(c, rel))


def backups(c, rel):
    d = os.path.join(c, ".myfoam", "history", rel.replace("/", "__"))
    return os.listdir(d) if os.path.isdir(d) else []


def unit():
    # ---- porous coefficients (the Zones panel's formula)
    k = CZ.porous_coeffs(100, 1, 0.1, "inertial", 1000, 1.2, 1.5e-5)
    f0 = 2 * (100 / 0.1 / 1.2) / 1
    check(abs(k["f"][0] - f0) < 1e-6 and abs(k["f"][1] - 1000 * f0) < 1e-3 and k["d"] == [0, 0, 0], f"atalet: f = {k['f']}")
    k = CZ.porous_coeffs(100, 1, 0.1, "viscous", 1000, 1.2, 1.5e-5)
    check(abs(k["d"][0] - (1000 / 1.2) / (1.5e-5 * 1)) < 1e-6 and k["f"] == [0, 0, 0], f"viskoz: d = {k['d']}")

    # ---- package validation
    ok = pkg([zone("rotor", "mrf")])
    check(CZ.check_package(ok)["zones"][0]["file"] == "rotor.stl", "geçerli paket")
    bad = lambda **kw: dict(ok, **kw)  # noqa: E731
    check(raises(lambda: CZ.check_package(bad(file="../x.stl")), ValueError), "yol içeren ana dosya adı reddedilir")
    check(raises(lambda: CZ.check_package(pkg([dict(zone("x", "refine"), name="../x")])), ValueError), "yol içeren bölge adı reddedilir")
    check(raises(lambda: CZ.check_package(pkg([zone("x", "refine", level=99)])), ValueError), "seviye 99 reddedilir")
    check(raises(lambda: CZ.check_package(pkg([dict(zone("x", "refine"), kind="foo")])), ValueError), "bilinmeyen tür reddedilir")
    z = zone("x", "mrf")
    z["mrf"]["origin"] = [float("nan"), 0, 0]
    check(raises(lambda: CZ.check_package(pkg([z])), ValueError), "NaN merkez reddedilir")
    check(raises(lambda: CZ.check_package(pkg([zone("kanal", "refine")])), ValueError), "ana dosyayla aynı adlı bölge reddedilir")
    check(raises(lambda: CZ.check_package(pkg([zone("a", "refine"), zone("A", "refine")])), ValueError), "büyük/küçük harf ayrımsız çift ad reddedilir")
    over = pkg([zone("a", "refine", 1, (-0.1, -0.1, -0.1), (0.1, 0.1, 0.1)), zone("b", "refine", 1, (0, 0, 0), (0.2, 0.2, 0.2))])
    check(len(CZ.check_package(over)["zones"]) == 2, "kesişen bölge gövdeleri kabul edilir (uyarı tarayıcıda)")

    # ---- dictionaries
    c = new_case()
    try:
        r = CZ.apply_package(c, pkg([zone("iz", "refine", 2, (0.2, -0.1, -0.1), (0.4, 0.1, 0.1)), zone("rotor", "mrf", 0),
                                    zone("filtre", "porous", 1, (-0.4, -0.15, -0.15), (-0.3, 0.15, 0.15))]))
        check(r["file"] == "kanal.stl" and r["zones"] == ["iz", "rotor", "filtre"] and r["info"]["nTriangles"] == 12, f"apply_package yanıtı: {r['zones']}")
        tri = os.path.join(c, "constant", "triSurface")
        check(all(os.path.isfile(os.path.join(tri, f)) for f in ("kanal.stl", "iz.stl", "rotor.stl", "filtre.stl")), "ana ve bölge STL'leri yazıldı")
        sn = doc(c, "system/snappyHexMeshDict")
        geo = sn.to_json()["geometry"]
        check(all(geo.get(f, {}).get("name") == n for f, n in (("iz.stl", "iz"), ("rotor.stl", "rotor"), ("filtre.stl", "filtre"))) and "kanal.stl" in geo,
              f"snappy geometrisinde üç bölge + ana yüzey: {list(geo)}")
        rr = sn.to_json()["castellatedMeshControls"]["refinementRegions"]
        check(sorted(rr) == ["filtre", "iz"] and rr["iz"]["mode"] == "inside" and "2" in rr["iz"]["levels"], f"refinementRegions yalnız seviye > 0: {rr}")
        check("rotor" not in str(sn.to_json()["castellatedMeshControls"]["refinementSurfaces"]), "bölge yüzey olarak eklenmez")
        topo = read(c, "system/topoSetDict.cadZones")
        check(topo.count("setToCellZone") == 2 and "surfaceName rotor.stl" in topo.replace("  ", " ").replace("  ", " ") or
              (topo.count("setToCellZone") == 2 and "rotor.stl" in topo and "filtre.stl" in topo and "iz.stl" not in topo),
              "topoSetDict.cadZones: iki cellZone (MRF + gözenekli)")
        mrf = doc(c, "constant/MRFProperties")
        om = float(mrf.get(["MRF_rotor", "omega"]))
        check(abs(om - 104.72) < 0.01 and "walls" in mrf.get_text(["MRF_rotor", "nonRotatingPatches"]) and mrf.get(["MRF_rotor", "cellZone"]) == "rotor",
              f"MRF_rotor: omega {om}, nonRotatingPatches (walls)")
        fv = doc(c, "constant/fvOptions")
        ftxt = fv.get_text(["porosity_filtre", "explicitPorositySourceCoeffs", "f"])
        fvals = [float(x) for x in ftxt.strip("() ").split()]
        check(abs(fvals[0] - 1666.67) < 0.01 and fv.get(["porosity_filtre", "explicitPorositySourceCoeffs", "cellZone"]) == "filtre",
              f"porosity_filtre: f = {ftxt}")
        rec = CZ.load(c)
        check(rec["generated"]["mrf"] == ["MRF_rotor"] and rec["generated"]["fvoptions"] == ["porosity_filtre"]
              and sorted(rec["generated"]["regions"]) == ["filtre", "iz"], f"kayıt üretilen girdileri tutar: {rec['generated']}")
        sm = CZ.summary(c)
        check(sm["files"] == ["iz.stl", "rotor.stl", "filtre.stl"] and sm["cellZones"] is True and sm["meshZones"] is False,
              f"özet: dosyalar, cellZone gerekiyor, mesh'te yok: {sm}")
        check(sm.get("emptyZones") == [], f"mesh yokken boş bölge bildirilmez: {sm.get('emptyZones')}")
        # after a mesh + topoSet: the rotor got cells, the filter none (it lies outside the fluid) → named as empty
        pmd = os.path.join(c, "constant", "polyMesh")
        os.makedirs(pmd, exist_ok=True)
        with open(os.path.join(pmd, "owner"), "w", encoding="utf-8") as f:
            f.write("FoamFile { version 2.0; format ascii; class labelList; object owner; }\n0()\n")
        with open(os.path.join(pmd, "cellZones"), "w", encoding="utf-8") as f:
            f.write("FoamFile { version 2.0; format ascii; class regIOobject; object cellZones; }\n2\n(\n"
                    "rotor\n{\n    type cellZone;\ncellLabels List<label> 3(0 1 2);\n}\n"
                    "filtre\n{\n    type cellZone;\ncellLabels List<label> 0();\n}\n)\n")
        sm = CZ.summary(c)
        check(sm["meshZones"] is False and sm.get("emptyZones") == ["filtre"], f"özet: boş cellZone adıyla (filtre): {sm}")
        shutil.rmtree(pmd)

        # a hand-written MRF entry; the rotor's role removed
        mrf.set(["MRF_el"], {"cellZone": "el", "active": "yes", "nonRotatingPatches": "()", "origin": "(0 0 0)", "axis": "(0 0 1)", "omega": "1"})
        fd.save(mrf)
        CZ.apply_package(c, pkg([zone("iz", "refine", 2, (0.2, -0.1, -0.1), (0.4, 0.1, 0.1)), zone("filtre", "porous", 1, (-0.4, -0.15, -0.15), (-0.3, 0.15, 0.15))]))
        mrf = doc(c, "constant/MRFProperties")
        check(mrf.get(["MRF_rotor"]) is None and mrf.get(["MRF_el"]) is not None, "rol kaldırılınca MRF_rotor silindi, elle yazılan MRF_el duruyor")
        check(not os.path.isfile(os.path.join(tri, "rotor.stl")) and backups(c, "constant/triSurface/rotor.stl"), "rotor.stl yedeklenip silindi")
        check("rotor.stl" not in doc(c, "system/snappyHexMeshDict").to_json()["geometry"], "snappy geometrisinden rotor gitti")

        # rename: the old name's entries go, the new name's are written
        CZ.apply_package(c, pkg([zone("pervane", "mrf", 1), zone("filtre", "porous", 1, (-0.4, -0.15, -0.15), (-0.3, 0.15, 0.15))]))
        sn = doc(c, "system/snappyHexMeshDict").to_json()
        mrf = doc(c, "constant/MRFProperties")
        check("pervane.stl" in sn["geometry"] and "iz.stl" not in sn["geometry"] and "iz" not in sn["castellatedMeshControls"]["refinementRegions"]
              and "pervane" in sn["castellatedMeshControls"]["refinementRegions"] and mrf.get(["MRF_pervane"]) is not None,
              "yeniden adlandırma / rol kaldırma: eski girdiler gitti, yenileri yazıldı")

        # template/dict rewrites snappy from scratch: write_dicts puts the zones back (the server does it after 'snappy')
        content = T.snappy_dict([{"file": "kanal.stl", "type": "triSurfaceMesh", "name": "kanal"}], {"kanal": {"level": "(1 1)"}}, [0, 0, 0])
        fd.write_text(os.path.join(c, "system", "snappyHexMeshDict"), fd.new_file_text("snappyHexMeshDict", content, location="system"))
        CZ.write_dicts(c)
        check("pervane.stl" in doc(c, "system/snappyHexMeshDict").to_json()["geometry"], "baştan yazılan snappy sözlüğüne bölgeler geri gelir")

        # no zones: everything generated goes, the hand-written entry stays
        CZ.apply_package(c, pkg([]))
        check(not os.path.isfile(os.path.join(c, "system", "topoSetDict.cadZones")) and CZ.load(c) is None, "bölgesiz paket: topoSetDict.cadZones ve kayıt yok")
        mrf = doc(c, "constant/MRFProperties")
        check(mrf.get(["MRF_pervane"]) is None and mrf.get(["MRF_el"]) is not None, "bölgesiz paket: MRF_pervane gitti, MRF_el duruyor")
        check(doc(c, "constant/fvOptions").get(["porosity_filtre"]) is None, "bölgesiz paket: porosity_filtre gitti")

        # clear (export_parts / multi-region)
        CZ.apply_package(c, pkg([zone("rotor", "mrf")]))
        CZ.clear(c)
        check(CZ.load(c) is None and doc(c, "constant/MRFProperties").get(["MRF_rotor"]) is None
              and doc(c, "constant/MRFProperties").get(["MRF_el"]) is not None and not os.path.isfile(os.path.join(tri, "rotor.stl")),
              "clear: kayıt yok, MRF_rotor gitti, MRF_el duruyor, rotor.stl silindi")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- viscous porous zone without ν in the case: default + note
    c = new_case(nu=False)
    try:
        r = CZ.apply_package(c, pkg([zone("filtre", "porous", 0, model="viscous")]))
        d0 = float(doc(c, "constant/fvOptions").get_text(["porosity_filtre", "explicitPorositySourceCoeffs", "d"]).strip("() ").split()[0])
        check(any("ν" in n for n in r["notes"]) and abs(d0 - (1000 / 1.2) / 1.5e-5) / d0 < 1e-5, f"ν yoksa 1.5e-5 + not: {r['notes']}")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- 1.13.0: two viscous porous zones with different rho and thermophysicalProperties (mu) get per-zone nu = mu/rho
    c = new_case(nu=False)
    try:
        fd.write_text(os.path.join(c, "constant", "thermophysicalProperties"),
                      fd.new_file_text("thermophysicalProperties", {"mixture": {"transport": {"mu": "1.8e-5"}}}, location="constant"))
        z1 = zone("filtre1", "porous", 0, (-0.4, -0.1, -0.1), (-0.2, 0.1, 0.1), model="viscous")
        z2 = zone("filtre2", "porous", 0, (0.2, -0.1, -0.1), (0.4, 0.1, 0.1), model="viscous")
        z1["porous"]["rho"], z2["porous"]["rho"] = 1.0, 2.0
        CZ.apply_package(c, pkg([z1, z2]))
        fv = doc(c, "constant/fvOptions")
        d1 = float(fv.get_text(["porosity_filtre1", "explicitPorositySourceCoeffs", "d"]).strip("() ").split()[0])
        d2 = float(fv.get_text(["porosity_filtre2", "explicitPorositySourceCoeffs", "d"]).strip("() ").split()[0])
        # d = dp / (rho * nu * U * L) = dp / (mu * U * L): with per-zone nu = mu/rho both equal dp/(mu*U*L), NOT half!
        want = 100.0 / (1.8e-5 * 1.0 * 0.1)
        check(abs(d1 - want) / want < 1e-4 and abs(d2 - want) / want < 1e-4, f"farklı rho'lu viskoz bölgelerde bölge başına ν: d1={d1:g} d2={d2:g} want={want:g}")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- 2D: zone copies stretched like the slice's
    c = new_case(snappy=False)
    try:
        z0, z1 = -0.01, 0.01
        main = box_stl((-0.5, -0.25, z0), (0.5, 0.25, z1), {"xmin": "inlet", "xmax": "outlet", "ymin": "sides", "ymax": "sides", "zmin": "back", "zmax": "front"})
        rz = zone("rotor", "mrf", 0, (-0.1, -0.1, z0), (0.1, 0.1, z1))
        rz["mrf"]["axis"] = [0, 0, 1]
        CZ.apply_package(c, pkg([rz], file="akis2d.stl", twoD={"z0": z0, "z1": z1}, stl=main))
        s = M2.setup(c)
        rec = M2.get_record(c)
        zr = rec["zr"]
        side = SF.read_any(os.path.join(c, "constant", "triSurface", "rotor_2d.stl"))
        mn, mx = side.bounds()
        check(abs(mn[2] - zr[0]) < 1e-9 and abs(mx[2] - zr[1]) < 1e-9 and side.edges_count()["open"] == 0 and s["zones"] == ["rotor_2d.stl"],
              f"rotor_2d.stl z aralığı = zr {zr}, kapalı: {mn[2]:g} … {mx[2]:g}")
        check(rec.get("h0") == s["h0"], f"mesh2d kaydı h0'ı tutar: {rec.get('h0')}")
        content = T.snappy_dict([{"file": "akis2d_2d.stl", "type": "triSurfaceMesh", "name": "akis2d"}], {"akis2d": {"level": "(1 1)"}}, [0, 0, 0])
        fd.write_text(os.path.join(c, "system", "snappyHexMeshDict"), fd.new_file_text("snappyHexMeshDict", content, location="system"))
        CZ.write_dicts(c)
        geo = doc(c, "system/snappyHexMeshDict").to_json()["geometry"]
        check("rotor_2d.stl" in geo and "rotor.stl" not in geo and "surfaceName rotor.stl" in " ".join(read(c, "system/topoSetDict.cadZones").split()),
              f"2B: snappy geometrisi _2d dosyası, topoSet dilim dosyası: {list(geo)}")
        # the same slice sent again: the copy is rebuilt with the kept stretch
        os.remove(os.path.join(c, "constant", "triSurface", "rotor_2d.stl"))
        CZ.apply_package(c, pkg([rz], file="akis2d.stl", twoD={"z0": z0, "z1": z1}, stl=main))
        check(os.path.isfile(os.path.join(c, "constant", "triSurface", "rotor_2d.stl")) and M2.get_record(c).get("zr") == zr,
              "aynı dilim yeniden gönderilince bölge kopyası aynı germeyle yeniden yazılır")
        CZ.apply_package(c, pkg([rz], file="akis2d.stl", stl=main))
        check(not os.path.isfile(os.path.join(c, "constant", "triSurface", "rotor_2d.stl")), "3B gönderim bölge kopyasını kaldırır")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- locate: an external-flow body with a zone body covering the domain's middle
    c = new_case(snappy=False)
    try:
        fd.write_text(os.path.join(c, "system", "blockMeshDict"),
                      fd.new_file_text("blockMeshDict", T.block_mesh_box([-2, -2, -2], [2, 2, 2], (8, 8, 8)), location="system"))
        body = box_stl((1.2, 1.2, 1.2), (1.5, 1.5, 1.5), name="govde")
        CZ.apply_package(c, pkg([zone("orta", "refine", 1, (-1.5, -1.5, -1.5), (1, 1, 1))], file="govde.stl", stl=body))
        geo = [{"file": "govde.stl", "type": "triSurfaceMesh", "name": "govde"}]
        content = T.snappy_dict(geo, {"govde": {"level": "(1 1)"}}, [0, 0, 0])
        fd.write_text(os.path.join(c, "system", "snappyHexMeshDict"), fd.new_file_text("snappyHexMeshDict", content, location="system"))
        CZ.write_dicts(c)
        r = LOC.suggest(c, "external")
        ch = r["check"]
        check(r["surfaces"] == ["govde.stl"] and ch["inBox"] and not ch["inside"] and not ch["onFace"],
              f"locate: bölge dosyası yüzey listesinde yok, nokta geçerli: {r['location']} {r['surfaces']} {ch}")
        check([s.name for s in LOC.snappy_surfaces(c, ["govde.stl", "orta.stl"])] == ["govde.stl"], "açıkça verilen listeden de bölge dosyası çıkar")
    finally:
        shutil.rmtree(c, ignore_errors=True)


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


def payload():
    node = shutil.which("node")
    if not node:
        return None
    pr = subprocess.run([node, os.path.join(HERE, "cad", "make_zones.mjs")], capture_output=True, text=True, encoding="utf-8")
    if pr.returncode != 0:
        raise RuntimeError(pr.stderr[-2000:])
    return json.loads(pr.stdout)


def zone_cells(case):
    return {z["name"]: len(z["labels"]) for z in pm.read_zones(os.path.join(case, "constant", "polyMesh", "cellZones"))}


def server():
    pay = payload()
    if pay is None:
        print("(node yok: sunucu kısmı atlandı)")
        return
    check(not pay["three"]["errors"] and not pay["two"]["errors"], f"CAD paketleri hatasız: {pay['three']['errors']} {pay['two']['errors']}")
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    cases = []
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        check("ext_cadzones" in call("GET", "ext")["loaded"], "ext_cadzones yüklendi")

        # --- 3D: channel + MRF rotor (level 1) + porous filter
        p3 = pay["three"]
        case = call("POST", "cases/create", {"name": "cadzones3d", "mode": "template", "solver": "simpleFoam", "simType": "laminar",
                                             "box": {"min": [0, 0, 0], "max": [1, 1, 1], "cells": [2, 2, 2]}})["path"]
        cases.append(case)
        r = call("POST", "cad/export", {"case": case, "name": "kanal", "file": "kanal", "stl": p3["stl"], "zones": p3["zones"]})
        check(r["zones"] == ["rotor", "filtre"], f"cad/export bölgeleri yazdı: {r['zones']} {r.get('notes')}")
        cz = call("GET", "cadzones", params={"case": case})
        check(cz["files"] == ["rotor.stl", "filtre.stl"] and cz["record"]["zones"][0]["mrf"]["nonRotating"] == ["inlet", "outlet", "walls"],
              f"GET cadzones: {cz['files']}")
        cs = call("GET", "case", params={"case": case})
        summ = cs["cadzones"]
        check(summ and [z["name"] for z in summ["zones"]] == ["rotor", "filtre"] and summ["cellZones"] is True and summ["meshZones"] is False, f"vaka özetinde bölgeler: {summ}")
        # the Run panel offers the topoSet step only when the summary lists the dictionary
        check(cs["dicts"].get("system/topoSetDict.cadZones") is True, "vaka özeti topoSetDict.cadZones'u listeliyor")
        call("POST", "template/dict", {"case": case, "kind": "blockMeshBox", "params": {"min": [-0.55, -0.25, -0.25], "max": [0.55, 0.25, 0.25], "cells": [22, 10, 10]}})
        loc = call("POST", "locate", {"case": case, "mode": "internal"})
        check(loc["surfaces"] == ["kanal.stl"] and loc["check"]["inside"], f"locate: yalnız ana yüzey, nokta kanalın içinde: {loc['location']}")
        regions = {n: {"name": n} for n in ("inlet", "outlet", "walls")}
        dr = call("POST", "template/dict", {"case": case, "kind": "snappy", "params": {
            "geometry": [{"file": "kanal.stl", "type": "triSurfaceMesh", "name": "kanal", "regions": regions}],
            "refinementSurfaces": {"kanal": {"level": "(0 0)", "patchInfo": {"type": "wall"},
                                             "regions": {n: {"level": "(0 0)", "patchInfo": {"type": "patch"}} for n in ("inlet", "outlet")}}},
            "location": loc["location"], "features": [], "regions": {}}})
        geo = fd.load(os.path.join(case, "system", "snappyHexMeshDict")).to_json()["geometry"]
        check("rotor.stl" in geo and "filtre.stl" in geo, f"template/dict snappy bölgeleri geri ekledi: {list(geo)} {dr.get('notes')}")
        check(call("POST", "cadzones/apply", {"case": case})["notes"] == [], "cadzones/apply notsuz")
        j = run(case, [{"app": "blockMesh"}, {"app": "snappyHexMesh", "args": ["-overwrite"]},
                       {"app": "topoSet", "args": ["-dict", "system/topoSetDict.cadZones"]},
                       {"fn": "cadZonesCheck", "name": "Bölge hücreleri"}, {"app": "checkMesh", "allowFail": True}])
        check(j["status"] == "done", f"3B mesh + topoSet işi bitti ({j['status']}: {j.get('error')}; {steps_of(j)})")
        cells = zone_cells(case)
        check(cells.get("rotor", 0) > 0 and cells.get("filtre", 0) > 0, f"cellZones: {cells}")
        log = call("GET", "file", params={"case": case, "path": "logs/log.checkMesh"})["text"]
        check("Mesh OK" in log, "checkMesh: Mesh OK")
        check(call("GET", "case", params={"case": case})["cadzones"]["meshZones"] is True, "özet: cellZone'lar mesh'te var")
        zlog = call("GET", "file", params={"case": case, "path": "logs/log.cadZonesCheck"})["text"]
        check("cellZone rotor: " in zlog and "cellZone filtre: " in zlog and "UYARI" not in zlog, f"cadZonesCheck günlüğe yazdı: {zlog.strip()}")
        # writing the bodies as separate files ends the zone set-up
        call("POST", "cad/export_parts", {"case": case, "parts": [{"file": "parca_a", "stl": p3["stl"]}]})
        check(call("GET", "cadzones", params={"case": case})["record"] is None
              and fd.load(os.path.join(case, "constant", "MRFProperties")).get(["MRF_rotor"]) is None, "export_parts: kayıt ve MRF_rotor gitti")

        # --- 2D: slice + MRF rotor around the body + refinement box in the wake
        p2 = pay["two"]
        z0, z1 = p2["twoD"]["z0"], p2["twoD"]["z1"]
        case = call("POST", "cases/create", {"name": "cadzones2d", "mode": "template", "solver": "simpleFoam", "simType": "laminar",
                                             "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.1], "cells": [4, 2, 2]}})["path"]
        cases.append(case)
        call("POST", "cad/export", {"case": case, "name": "akis2d", "file": "akis2d", "stl": p2["stl"], "twoD": p2["twoD"], "zones": p2["zones"]})
        r = call("POST", "mesh2d/setup", {"case": case})
        check(sorted(r["zones"]) == ["iz_2d.stl", "rotor_2d.stl"], f"mesh2d/setup bölge kopyalarını yazdı: {r['zones']}")
        loc = call("POST", "locate", {"case": case, "mode": "internal", "files": ["akis2d.stl"]})
        nm = r["surface"][:-4]
        coarse = {n: {"level": "(0 0)", "patchInfo": {"type": "patch"}} for n in r["regions"] if n in ("inlet", "outlet", "sides")}
        call("POST", "template/dict", {"case": case, "kind": "snappy", "params": {
            "geometry": [{"file": r["surface"], "type": "triSurfaceMesh", "name": nm, "regions": {n: {"name": n} for n in r["regions"]}}],
            "refinementSurfaces": {nm: {"level": "(1 1)", "patchInfo": {"type": "wall"}, "regions": coarse}},
            "location": loc["location"], "features": [], "regions": {},
            "snapControls": {"explicitFeatureSnap": "false", "implicitFeatureSnap": "true"}}})
        geo = fd.load(os.path.join(case, "system", "snappyHexMeshDict")).to_json()
        check("rotor_2d.stl" in geo["geometry"] and "iz" in geo["castellatedMeshControls"]["refinementRegions"], "2B snappy: _2d kopyaları, iz inceltmesi")
        j = run(case, [{"app": "blockMesh"}, {"app": "snappyHexMesh", "args": ["-overwrite"]},
                       {"app": "extrudeMesh", "name": "extrudeMesh (2B)"}, {"fn": "mesh2DEmpty", "name": "2B: front / back → empty"},
                       {"app": "topoSet", "args": ["-dict", "system/topoSetDict.cadZones"]},
                       {"fn": "cadZonesCheck", "name": "Bölge hücreleri"}, {"app": "checkMesh", "allowFail": True}])
        check(j["status"] == "done", f"2B mesh + topoSet işi bitti ({j['status']}: {j.get('error')}; {steps_of(j)})")
        cells = zone_cells(case)
        check(cells.get("rotor", 0) > 0 and "iz" not in cells, f"2B cellZones: {cells}")
        m = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
        zs = sorted({round(float(z), 9) for z in m.points[:, 2]})
        check(len(zs) == 2 and abs(zs[0] - z0) < 1e-6 and abs(zs[1] - z1) < 1e-6, f"2B: noktaların z'si yalnız dilim: {zs}")
        log = call("GET", "file", params={"case": case, "path": "logs/log.checkMesh"})["text"]
        check("Mesh OK" in log, "2B checkMesh: Mesh OK")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        for c in cases:
            if os.path.isdir(c) and not os.environ.get("MYFOAM_TEST_KEEP"):
                shutil.rmtree(c, ignore_errors=True)


if __name__ == "__main__":
    unit()
    if "--unit" not in sys.argv:
        server()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nALL OK")
    sys.exit(1 if FAILS else 0)
