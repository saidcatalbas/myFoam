"""2D mesh from a CAD slice (mesh2d.py, ext_mesh2d.py): the twoD record, the background box and extrudeMeshDict, the
step that turns front/back into empty patches, and the CAD export routes that write / clear the record.

  py -3 tests/test_mesh2d.py --unit     no server, no OpenFOAM (temporary case folders)
  py -3 tests/test_mesh2d.py            + the routes on a server of its own (MYFOAM_TEST_PORT, default 8667)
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
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import winsupport  # noqa: E402,F401
import cases as CS  # noqa: E402
import foamdict as fd  # noqa: E402
import meshdiag as MD  # noqa: E402
import mesh2d as M2  # noqa: E402
import surfaces as SF  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8667)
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


def slab_stl(mn, mx, regions=("inlet", "outlet", "sides", "back", "front")):
    """Closed box as a multi-solid ASCII STL: x faces inlet / outlet, y faces sides, z faces back / front."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    P = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = {"inlet": [(0, 4, 7, 3)], "outlet": [(1, 2, 6, 5)], "sides": [(0, 1, 5, 4), (3, 7, 6, 2)],
             "back": [(0, 3, 2, 1)], "front": [(4, 5, 6, 7)]}
    out = []
    for r in regions:
        out.append(f"solid {r}")
        for q in quads[r]:
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                out.append("  facet normal 0 0 0\n    outer loop")
                for i in tri:
                    out.append("      vertex %.9g %.9g %.9g" % P[i])
                out.append("    endloop\n  endfacet")
        out.append(f"endsolid {r}")
    return "\n".join(out) + "\n"


BOUNDARY = """FoamFile
{
    version     2.0;
    format      ascii;
    class       polyBoundaryMesh;
    location    "constant/polyMesh";
    object      boundary;
}

4
(
    inlet
    {
        type            patch;
        nFaces          10;
        startFace       100;
    }
    airfoil
    {
        type            wall;
        inGroups        List<word> 1(wall);
        nFaces          20;
        startFace       110;
    }
    back
    {
        type            patch;
        nFaces          50;
        startFace       130;
    }
    front
    {
        type            patch;
        inGroups        List<word> 1(patch);
        nFaces          50;
        startFace       180;
    }
)
"""

FIELD_U = """FoamFile
{
    version     2.0;
    format      ascii;
    class       volVectorField;
    object      U;
}
dimensions      [0 1 -1 0 0 0 0];
internalField   uniform (1 0 0);
boundaryField
{
    inlet
    {
        type            fixedValue;
        value           uniform (1 0 0);
    }
    airfoil
    {
        type            noSlip;
    }
    back
    {
        type            zeroGradient;
    }
    front
    {
        type            zeroGradient;
    }
}
"""


def new_case():
    d = tempfile.mkdtemp(prefix="mf2d_")
    for sub in ("system", "constant/triSurface", "constant/polyMesh", "0"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    return d


def unit():
    # ---- the record (.myfoam/meshintent.json, key twoD)
    c = new_case()
    try:
        check(M2.get_record(c) is None, "kayıt yokken None")
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        check(M2.get_record(c) == {"file": "dilim.stl", "z0": -0.05, "z1": 0.05}, "kayıt yazılıp okunuyor")
        MD.set_intent(c, "internal")
        check(M2.get_record(c) == {"file": "dilim.stl", "z0": -0.05, "z1": 0.05}, "set_intent kaydı korur")
        check(MD.get_intent(c) == "internal", "set_intent yazdı")
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        check(MD.get_intent(c) == "internal", "set_record akış tipini korur")
        check(raises(lambda: M2.set_record(c, "dilim.stl", 0.05, 0.05), ValueError), "z0 = z1 hata")
        check(raises(lambda: M2.set_record(c, "dilim.stl", 0.1, -0.1), ValueError), "z0 > z1 hata")
        check(raises(lambda: M2.set_record(c, "dilim.stl", float("nan"), 0.1), ValueError), "NaN hata")
        check(raises(lambda: M2.set_record(c, "../x.stl", -0.1, 0.1), ValueError), "yol içeren dosya adı hata")
        # a record edited by hand (or from a downloaded case) must not lead outside constant/triSurface
        import json as _json
        with open(os.path.join(c, ".myfoam", "meshintent.json"), "w", encoding="utf-8") as f:
            _json.dump({"mode": "internal", "twoD": {"file": "../../../victim/a.stl", "z0": -0.05, "z1": 0.05}}, f)
        check(M2.get_record(c) is None and M2.status(c)["record"] is None and M2.status(c)["side"] is None,
              "kayıttaki yol içeren dosya adı yok sayılır")
        with open(os.path.join(c, ".myfoam", "meshintent.json"), "w", encoding="utf-8") as f:
            _json.dump({"mode": "internal", "twoD": {"file": "alt/a.stl", "z0": -0.05, "z1": 0.05}}, f)
        check(M2.get_record(c) is None, "kayıttaki alt klasörlü dosya adı yok sayılır")
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        st = M2.status(c)
        check(st["record"] and not st["active"] and not st["dicts"], f"yüzey yokken active/dicts false: {st}")
        M2.clear_record(c)
        check(M2.get_record(c) is None and MD.get_intent(c) == "internal", "kayıt silinir, akış tipi kalır")
        check(raises(lambda: M2.setup(c), M2.Mesh2DError), "kayıt yokken setup hata")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- setup: background box of cubic cells on top of the slice, a cap-free copy stretched in z, extrudeMeshDict
    c = new_case()
    try:
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1, 0.5, 0.05)))
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        check(M2.status(c)["active"] and not M2.status(c)["dicts"], "yüzey var: active, sözlük yok")
        with open(os.path.join(c, "system/blockMeshDict"), "w") as f:
            f.write("FoamFile { object blockMeshDict; }\nscale 1;\n")
        r = M2.setup(c)
        bm = fd.load(os.path.join(c, "system/blockMeshDict"))
        verts = [[float(x) for x in v.strip("()").split()] for v in
                 __import__("re").findall(r"\([^()]*\)", bm.get(["vertices"]))]
        zs = sorted({round(v[2], 12) for v in verts})
        h0 = r["h0"]
        check(len(zs) == 2 and math.isclose(zs[0], 0.05) and math.isclose(zs[1], 0.05 + 2 * h0),
              f"arka plan z aralığı [z1, z1 + 2·h0] (z'de küp hücre): {zs} h0={h0}")
        xs = sorted({round(v[0], 12) for v in verts})
        ys = sorted({round(v[1], 12) for v in verts})
        check(math.isclose(xs[0], -0.02) and math.isclose(xs[1], 1.02), f"x payı %2: {xs}")
        check(math.isclose(ys[0], -0.02) and math.isclose(ys[1], 0.52), f"y payı (büyük xy boyutun %2'si): {ys}")
        names = sorted(x["__name__"] for x in bm.get(["boundary"]))
        check(names == ["back", "background", "front"], f"yamalar back / front / background: {names}")
        check(r["thickness"] == 0.1 and r["cells"][2] == 2, f"2B mesh kalınlığı T, z'de 2 hücre (tek hücrede snappy her hücreyi sorunlu sayar): {r}")
        check(r["cells"][0] == math.ceil(1.04 / h0 - 1e-9) and r["cells"][1] == math.ceil(0.54 / h0 - 1e-9),
              f"hücre sayısı ceil(açıklık / h0): {r['cells']} h0={h0}")
        check(h0 == float("%.2g" % min(math.sqrt(1.04 * 0.54 / 20000), 0.54 / 10)), f"varsayılan h0 (~20 bin 2B hücre, kısa kenarda ≥ 10): {h0}")
        ex = fd.load(os.path.join(c, "system/extrudeMeshDict"))
        check(ex.get(["constructFrom"]) == "patch" and ex.get(["sourcePatches"]).replace(" ", "") == "(back)",
              "extrudeMeshDict: back yamasından")
        check(ex.get(["exposedPatchName"]) == "front" and ex.get(["nLayers"]) == "1", "exposed front, tek katman")
        check(ex.get(["extrudeModel"]) == "linearDirection" and float(ex.get(["linearDirectionCoeffs", "thickness"])) == 0.1,
              "linearDirection, kalınlık T: z1'deki back yamasından aşağı → mesh tam dilimi (z0 … z1) kaplar")
        check(ex.get(["linearDirectionCoeffs", "direction"]).replace(" ", "") == "(00-1)", "yön back yamasının dışına (−z)")
        check(ex.get(["flipNormals"]) in ("false", "true") and ex.get(["sourceCase"]) == '"$FOAM_CASE"', "flipNormals, sourceCase")
        st = M2.status(c)
        check(st["dicts"] and st["slab"] and st["side"] == "dilim_2d.stl", f"status: sözlükler ve kapaksız kopya hazır: {st}")
        # snappy sees a copy without the back / front caps (else the slab's edge points snap onto them)
        sd = SF.read_any(os.path.join(c, "constant/triSurface/dilim_2d.stl"))
        zt = sd.points[sd.tris][:, :, 2]
        flat = [bool(abs(t.max() - t.min()) < 1e-12) for t in zt]
        check(len(sd.tris) == 8 and not any(flat), f"kapaksız kopya: yalnız yan yüzler ({len(sd.tris)} üçgen)")
        smn, smx = sd.bounds()
        check(math.isclose(smn[2], -0.05) and math.isclose(smx[2], 0.05 + 3 * h0),
              f"kopya z'de [min(z0, z1−h0), z1 + 3·h0] aralığına uzatıldı (kutu ve dilim içinde): {smn[2]} … {smx[2]}")
        check(math.isclose(smn[0], 0) and math.isclose(smx[0], 1) and math.isclose(smx[1], 0.5), "kopyanın xy'si değişmedi")
        check(sorted(sd.regions) == ["inlet", "outlet", "sides"] and sorted(r["regions"]) == ["inlet", "outlet", "sides"],
              f"kopyanın bölgeleri: {sd.regions} / {r.get('regions')}")
        check(r["surface"] == "dilim_2d.stl", "setup kopyanın adını döner")
        # re-sending the same model with the same slice and the same xy extent keeps the set-up: the copy is rebuilt
        # from the new surface (same stretch), so the tuned snappyHexMeshDict needs no wizard run (as in 3D)
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1, 0.5, 0.05)).replace("solid inlet", "solid giris"))
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        st = M2.status(c)
        kd = SF.read_any(os.path.join(c, "constant/triSurface/dilim_2d.stl")) if st["dicts"] else None
        kb = kd.bounds() if kd else None
        check(st["dicts"] and kb and "giris" in kd.regions and math.isclose(kb[1][2], 0.05 + 3 * h0)
              and math.isclose(kb[0][2], -0.05), f"aynı dilim ve xy ile yeniden gönderim kurulumu korur, kopya yeni yüzeyden: {st} {kb}")
        # the surface grew in xy: the background box no longer holds it → a fresh set-up
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1.2, 0.5, 0.05)))
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        st = M2.status(c)
        check(not st["dicts"] and not os.path.exists(os.path.join(c, "constant/triSurface/dilim_2d.stl")),
              f"xy boyutu değişen yüzey kurulumu yeniden ister (arka plan kutusu artık tutmaz): {st}")
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1, 0.5, 0.05)))
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        M2.setup(c)
        # another slice (thickness changed): the box and extrudeMeshDict no longer fit, the copy goes
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1, 0.5, 0.1)))
        M2.set_record(c, "dilim.stl", -0.05, 0.1)
        st = M2.status(c)
        check(not os.path.exists(os.path.join(c, "constant/triSurface/dilim_2d.stl")) and not st["dicts"] and st["slab"],
              f"başka dilimle gönderim eski kopyayı kaldırır: {st}")
        with open(os.path.join(c, "constant/triSurface/dilim.stl"), "w") as f:
            f.write(slab_stl((0, 0, -0.05), (1, 0.5, 0.05)))
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        check(not M2.status(c)["dicts"], "dilim geri değişince de kurulum yeniden ister")
        M2.setup(c)
        M2.clear_record(c)
        st = M2.status(c)
        check(not os.path.exists(os.path.join(c, "constant/triSurface/dilim_2d.stl")) and st["slab"] and not st["record"],
              f"kayıt silinince kopya da gider, eski dilim kutusu 'slab' olarak görünür: {st}")
        hist2 = os.path.join(c, ".myfoam", "history", "constant__triSurface__dilim_2d.stl")
        check(os.path.isdir(hist2) and os.listdir(hist2), "silinen kopya yedeklendi")
        M2.set_record(c, "dilim.stl", -0.05, 0.05)
        hist = os.path.join(c, ".myfoam", "history", "system__blockMeshDict")
        check(os.path.isdir(hist) and os.listdir(hist), "var olan blockMeshDict yedeklendi")
        r2 = M2.setup(c, h0=0.1)
        check(r2["cells"] == [11, 6, 2] and r2["h0"] == 0.1, f"h0 verilince hücreler: {r2['cells']}")
        s2c = SF.read_any(os.path.join(c, "constant/triSurface/dilim_2d.stl")).bounds()
        check(math.isclose(s2c[0][2], -0.05) and math.isclose(s2c[1][2], 0.35) and math.isclose(r2["mx"][2], 0.25),
              f"h0 dilimden kalınken kopya z1 − h0'a iner: {s2c[0][2]} … {s2c[1][2]}, kutu üstü {r2['mx'][2]}")
        check(raises(lambda: M2.setup(c, h0=0), M2.Mesh2DError), "h0 = 0 hata")
        check(raises(lambda: M2.setup(c, h0=1e-7), M2.Mesh2DError), "çok fazla hücre hata")
        # the estimate from the written dict uses the 2D formula when given the slice thickness
        import templates as TT
        with open(os.path.join(c, "system/snappyHexMeshDict"), "w") as f:
            f.write(fd.new_file_text("snappyHexMeshDict", TT.snappy_dict(
                [{"file": "dilim_2d.stl", "name": "dilim_2d"}], {"dilim_2d": {"level": "(1 1)"}}, [0.5, 0.2, 0.0]), location="system"))
        sd2 = SF.read_any(os.path.join(c, "constant/triSurface/dilim_2d.stl"))
        e, info = MD.estimate_from_case(c, [sd2], {"mn": r2["mn"], "mx": r2["mx"], "cells": r2["cells"]}, two_d=0.1)
        check(e.get("twoD", {}).get("nz") == 2 and info["levelMin"] == 1 and info["feature"] == 0,
              f"sözlükten tahmin 2B formülüyle: {e.get('twoD')} {info}")
        # locationInMesh distance: the slice's back / front faces lie outside the background box → not counted
        s = SF.read_any(os.path.join(c, "constant/triSurface/dilim.stl"))
        d3 = SF.location_check([s], [0.5, 0.2, 0.01])["dist"]
        d2 = SF.location_check([s], [0.5, 0.2, 0.01], skip_z=(-0.05, 0.05))["dist"]
        check(math.isclose(d3, 0.04, abs_tol=1e-9) and math.isclose(d2, 0.2, abs_tol=1e-9), f"konum uzaklığı 2B'de kapakları saymaz: {d3}, {d2}")
        # the location sits in the box above the slice: the surface checks use its projection onto the slice
        up = [0.5, 0.2, 0.05 + 0.74 * 0.1]
        c3 = SF.location_check([s], up)
        c2 = SF.location_check([s], up, box=(r2["mn"], r2["mx"]), skip_z=(-0.05, 0.05))
        check(not c3["inside"] and c2["inside"] and c2["inBox"] and math.isclose(c2["dist"], 0.2, abs_tol=1e-9),
              f"kutudaki nokta 2B'de dilimin içinde sayılır: {c3['inside']} / {c2}")
        # the record's z range must lie on the surface (another model written later under the same name)
        M2.set_record(c, "dilim.stl", -0.5, 0.5)
        check(raises(lambda: M2.setup(c), M2.Mesh2DError), "kayıt yüzeyin z aralığını tutmuyor → hata")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- 2D cell-count estimate: the final 2D count (back-patch faces) and snappy's intermediate 3D mesh
    bg = {"mn": [0, 0, 0], "mx": [10, 5, 0.05], "cells": [10, 5, 2]}          # h0 = 1 in x / y, 2 cells in z
    sd = [{"area": 0.4, "volume": 4.9, "edgeLength": 0.0}]                    # perimeter 4 × slab 0.1; fluid area 49
    e = MD.estimate_2d(sd, 2, 3, 3, 0, bg, 0.1)
    check(math.isclose(e["h0"], 1.0) and e["parts"]["background"] == 49, f"2B tahmin: arka plan = akış alanı / h0²: {e}")
    check(e["cells"] == 121, f"2B tahmin: 49 + 1.4·3·4/0.25 + 0.15·4/0.125 = 121: {e['cells']}")
    check(e["twoD"]["cells3d"] == 712 and e["twoD"]["nz"] == 2, f"ara 3B mesh: hücre başına nz·2^seviye: {e['twoD']}")
    e2 = MD.estimate_2d(sd, 2, 2, 3, 5, bg, 0.1)
    check(e2["parts"]["layers"] == 72 and e2["cells"] == 49 + 67 + 72, f"2B katmanlar 0.9·P/h·N: {e2['parts']}")
    e3 = MD.estimate_2d([{"area": 0.4, "volume": 0.0, "edgeLength": 0.0}], 0, 0, 3, 0, bg, 0.1)
    check(e3["cells"] == 50 and e3["twoD"]["cells3d"] == 100, f"açık yüzey: kutunun tamamı: {e3}")
    reg = [{"mn": [0, 0, -1], "mx": [2, 5, 1], "level": 1}]
    e4 = MD.estimate_2d(sd, 0, 0, 3, 0, bg, 0.1, regions=reg)
    check(e4["parts"]["regions"] == 40 and e4["parts"]["background"] == 39, f"2B bölgesel inceltme (10 m² × 4): {e4['parts']}")

    # ---- a re-mesh starts without 0/polyMesh: snappyHexMesh with layers writes its points there even with -overwrite,
    # and the next blockMesh + snappyHexMesh would read those old points with the new topology
    c = new_case()
    try:
        check(CS.drop_time0_mesh(c) is False, "0/polyMesh yokken False")
        os.makedirs(os.path.join(c, "0/polyMesh"))
        with open(os.path.join(c, "0/polyMesh/points"), "w") as f:
            f.write("0()\n")
        check(CS.drop_time0_mesh(c) is True and not os.path.exists(os.path.join(c, "0/polyMesh")), "0/polyMesh kaldırıldı")
        check(os.path.isdir(os.path.join(c, "0")), "0 klasörü duruyor")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- the empty step
    c = new_case()
    try:
        with open(os.path.join(c, "constant/polyMesh/boundary"), "w") as f:
            f.write(BOUNDARY)
        with open(os.path.join(c, "0/U"), "w") as f:
            f.write(FIELD_U)
        # snappyHexMesh (layers, -overwrite) leaves its 3D points in 0/polyMesh and its info fields in 0: both belong
        # to the mesh before extrudeMesh
        os.makedirs(os.path.join(c, "0/polyMesh"))
        with open(os.path.join(c, "0/polyMesh/points"), "w") as f:
            f.write("FoamFile { class vectorField; object points; }\n0()\n")
        for nm in ("cellLevel", "nSurfaceLayers"):
            with open(os.path.join(c, "0", nm), "w") as f:
                f.write(FIELD_U.replace("object      U;", f"object      {nm};"))
        lines = []
        M2.fn_empty(c, {}, lines.append, info_fields={"cellLevel", "nSurfaceLayers", "pointLevel"})
        check(not os.path.exists(os.path.join(c, "0/polyMesh")), "0/polyMesh (snappy'nin 3B noktaları) kaldırıldı")
        check(not os.path.exists(os.path.join(c, "0/cellLevel")) and not os.path.exists(os.path.join(c, "0/nSurfaceLayers")),
              "snappy'nin bilgi alanları kaldırıldı")
        check(any("0/polyMesh" in x for x in lines), f"günlükte 0/polyMesh: {lines}")
        b = fd.load(os.path.join(c, "constant/polyMesh/boundary"))
        check(b.get(["__list__", "@front", "type"]) == "empty" and b.get(["__list__", "@back", "type"]) == "empty",
              "front / back empty oldu")
        check(b.get(["__list__", "@front", "inGroups"]) is None, "front inGroups silindi")
        check(b.get(["__list__", "@inlet", "type"]) == "patch" and b.get(["__list__", "@airfoil", "type"]) == "wall",
              "öbür yamalar değişmedi")
        check(b.get(["__list__", "@airfoil", "inGroups"]) is not None, "öbür yamaların inGroups'u duruyor")
        u = fd.load(os.path.join(c, "0/U"))
        check(u.get(["boundaryField", "front", "type"]) == "empty" and u.get(["boundaryField", "back", "type"]) == "empty",
              "0/U'da front / back empty")
        check(u.get(["boundaryField", "inlet", "type"]) == "fixedValue", "0/U öbür yamalar aynı")
        check(lines and any("empty" in x for x in lines), f"adım günlüğü: {lines}")
        with open(os.path.join(c, "constant/polyMesh/boundary"), "w") as f:
            f.write(BOUNDARY.replace("    front\n", "    front2\n"))
        check(raises(lambda: M2.fn_empty(c, {}, lines.append), RuntimeError), "front yoksa hata")
    finally:
        shutil.rmtree(c, ignore_errors=True)

    # ---- 1.13.0: far-from-origin cap tolerance, both 0 and 0.orig updated, z-prism check, snappy2d status
    c = new_case()
    try:
        with open(os.path.join(c, "constant/triSurface/uzak.stl"), "w") as f:
            f.write(slab_stl((0, 0, 1000.0), (1, 0.5, 1000.01)))
        M2.set_record(c, "uzak.stl", 1000.0, 1000.01)
        r = M2.setup(c)
        sd = SF.read_any(os.path.join(c, "constant/triSurface/uzak_2d.stl"))
        check(len(sd.tris) == 8 and r["surface"] == "uzak_2d.stl", f"orijinden uzak dilim kapak toleransı: {len(sd.tris)} üçgen")
        import templates as TT
        # snappyHexMeshDict referencing 3D file → snappy2d False; referencing _2d file → snappy2d True
        with open(os.path.join(c, "system/snappyHexMeshDict"), "w") as f:
            f.write(fd.new_file_text("snappyHexMeshDict", TT.snappy_dict(
                [{"file": "uzak.stl", "name": "uzak"}], {"uzak": {"level": "(1 1)"}}, [0.5, 0.25, 1000.005]), location="system"))
        check(M2.status(c)["snappy2d"] is False, "3B snappyHexMeshDict → snappy2d False")
        with open(os.path.join(c, "system/snappyHexMeshDict"), "w") as f:
            f.write(fd.new_file_text("snappyHexMeshDict", TT.snappy_dict(
                [{"file": "uzak_2d.stl", "name": "uzak_2d"}], {"uzak_2d": {"level": "(1 1)"}}, [0.5, 0.25, 1000.02]), location="system"))
        check(M2.status(c)["snappy2d"] is True, "2B snappyHexMeshDict → snappy2d True")
        # tilted (non-vertical) non-cap face → z-prism check rejects
        tilted_stl = ("solid s\n"
                      "  facet normal 0 0 1\n    outer loop\n      vertex 0 0 0\n      vertex 1 0 0.05\n      vertex 0 1 0.1\n    endloop\n  endfacet\n"
                      "endsolid s\n")
        with open(os.path.join(c, "constant/triSurface/egik.stl"), "w") as f:
            f.write(tilted_stl)
        M2.set_record(c, "egik.stl", 0.0, 0.1)
        check(raises(lambda: M2.setup(c), M2.Mesh2DError), "eğik yan yüzlü yüzey z-prizma denetiminde reddedildi")
        # fn_empty updates BOTH 0/ and 0.orig/
        os.makedirs(os.path.join(c, "0.orig"), exist_ok=True)
        with open(os.path.join(c, "constant/polyMesh/boundary"), "w") as f:
            f.write(BOUNDARY)
        for zd in ("0", "0.orig"):
            with open(os.path.join(c, zd, "U"), "w") as f:
                f.write(FIELD_U)
        M2.fn_empty(c, {}, lambda _: None)
        u0 = fd.load(os.path.join(c, "0/U"))
        u0o = fd.load(os.path.join(c, "0.orig/U"))
        check(u0.get(["boundaryField", "front", "type"]) == "empty" and u0o.get(["boundaryField", "front", "type"]) == "empty",
              "fn_empty hem 0 hem 0.orig alanlarını empty yaptı")
    finally:
        shutil.rmtree(c, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------
def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def server():
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    case = None
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        check("ext_mesh2d" in call("GET", "ext")["loaded"], "ext_mesh2d yüklendi")
        case = call("POST", "cases/create", {"name": "test_mesh2d", "mode": "blank", "solver": "simpleFoam"})["path"]
        stl = slab_stl((0, 0, -0.05), (1, 0.5, 0.05))
        call("POST", "cad/export", {"case": case, "file": "dilim", "stl": stl, "twoD": {"z0": -0.05, "z1": 0.05}})
        st = call("GET", "mesh2d", params={"case": case})
        check(st["record"] == {"file": "dilim.stl", "z0": -0.05, "z1": 0.05} and st["active"], f"2B gönderim kaydı yazdı: {st}")
        r = call("POST", "mesh2d/setup", {"case": case})
        check(r["thickness"] == 0.1 and call("GET", "mesh2d", params={"case": case})["dicts"], f"setup rotası sözlükleri yazdı: {r}")
        # locationInMesh is sought in the slice and lifted into the box on top of it
        loc = call("POST", "locate", {"case": case, "mode": "internal", "files": ["dilim.stl"]})
        z = loc["location"][2]
        check(r["mn"][2] < z < r["mx"][2] and loc["check"]["inside"] and loc["check"]["inBox"],
              f"2B konum kutunun içinde, yüzey denetimi dilimde: {loc['location']} {loc['check']}")
        est = call("POST", "mesh/estimate", {"case": case, "files": ["dilim.stl"], "level": [0, 0], "twoD": True,
                                            "bg": {"mn": r["mn"], "mx": r["mx"], "cells": r["cells"]}})
        fluid = 0.5 / r["h0"] ** 2      # the slice's flow area; the 2 % pad around it is cut away by snappy
        check(est.get("twoD", {}).get("nz") == 2 and abs(est["cells"] - fluid) <= 0.02 * fluid,
              f"2B tahmin rotası ≈ akış alanı / h0²: {est['cells']} / {fluid:.0f}")
        # writing the bodies as separate files is a 3D export too
        call("POST", "cad/export_parts", {"case": case, "parts": [{"file": "parca_a", "stl": stl}]})
        check(call("GET", "mesh2d", params={"case": case})["record"] is None, "gövdeleri ayrı yazmak kaydı siler")
        call("POST", "cad/export", {"case": case, "file": "dilim", "stl": stl, "twoD": {"z0": -0.05, "z1": 0.05}})
        call("POST", "cad/export", {"case": case, "file": "dilim", "stl": stl})
        check(call("GET", "mesh2d", params={"case": case})["record"] is None, "3B gönderim kaydı sildi")
        try:
            call("POST", "cad/export", {"case": case, "file": "dilim", "stl": stl, "twoD": {"z0": 1, "z1": 0}})
            check(False, "ters z aralığı 400 vermeli")
        except RuntimeError as e:
            check("-> 400" in str(e), f"ters z aralığı 400: {str(e)[:120]}")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if case:
            shutil.rmtree(case, ignore_errors=True)


if __name__ == "__main__":
    unit()
    if "--unit" not in sys.argv:
        server()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nALL OK")
    sys.exit(1 if FAILS else 0)
