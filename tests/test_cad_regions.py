"""CAD multi-region export end to end: two nested cylinders (solid pipe + fluid core) partitioned in the CAD kernel,
exported through /api/cad/export_regions into a single-region case (converted to CHT in place), meshed with the
dictionaries the region wizard writes, split into region meshes and checked.

Runs through the HTTP API (native Windows and WSL). Needs node (CAD kernel) and OpenFOAM (mesh part).
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8797)
BASE = f"http://127.0.0.1:{PORT}"


def req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok:", msg)


def refused(code, method, path, body, msg):
    try:
        req(method, path, body)
    except RuntimeError as e:
        check(f"-> {code}" in str(e), msg)
        return str(e)
    raise AssertionError(msg + " (istek kabul edildi)")


def cad_payload(which):
    node = shutil.which("node")
    if not node:
        return None
    pr = subprocess.run([node, os.path.join(HERE, "cad", "make_regions.mjs"), which], capture_output=True, text=True, encoding="utf-8")
    if pr.returncode != 0:
        raise RuntimeError(pr.stderr[-2000:])
    return json.loads(pr.stdout)


def wizard(case, cht, h0=None, level=None):
    """What the Mesh panel's region wizard writes (mesh.js regionWizard): background box = model bounds + 2 %,
    one level on every surface and feature edge, inlet/outlet-like solids as patch, no layers."""
    cad = cht["cad"]
    f = cad["file"]
    info = req("GET", f"/api/surface/info?case={q(case)}&path={q('constant/triSurface/' + f)}")
    mn, mx = info["bounds"]
    L = [b - a for a, b in zip(mn, mx)]
    Lm = max(L)
    lo = [a - 0.02 * max(l, 1e-3 * Lm) for a, l in zip(mn, L)]
    hi = [b + 0.02 * max(l, 1e-3 * Lm) for b, l in zip(mx, L)]
    size = h0 or float(f"{max(Lm / 20, (math.prod(b - a for a, b in zip(lo, hi)) / 80000) ** (1 / 3)):.2g}")
    cells = [max(1, round((b - a) / size)) for a, b in zip(lo, hi)]
    hbg = max((b - a) / n for a, b, n in zip(lo, hi, cells))
    gap = cad["minGap"]
    if level is None:
        level = min(5, max(0, math.ceil(math.log2(3.5 * hbg / gap))))
    req("POST", "/api/template/dict", {"case": case, "kind": "blockMeshBox", "params": {
        "min": lo, "max": hi, "cells": cells, "grading": [1, 1, 1],
        "patches": {k: ["background", "wall"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}}})
    stem = f[:-4]
    ifn = {i["name"] for i in cad["interfaces"]}
    lv = f"({level} {level})"
    g = {"file": f, "type": "triSurfaceMesh", "name": stem, "regions": {r["name"]: {"name": r["name"]} for r in info["regions"]}}
    rs = {r["name"]: {"level": lv, "patchInfo": {"type": "patch"}} for r in info["regions"]
          if r["name"] not in ifn and any(k in r["name"].lower() for k in ("inlet", "outlet"))}
    surf = {stem: {"level": lv, "patchInfo": {"type": "wall"}}}
    if rs:
        surf[stem]["regions"] = rs
    req("POST", "/api/template/dict", {"case": case, "kind": "snappy", "params": {
        "geometry": [g], "refinementSurfaces": surf, "location": [0, 0, 0],
        "features": [{"file": f'"{stem}.eMesh"', "level": level}], "regions": {}, "layers": {}, "addLayers": False}})
    req("POST", "/api/template/dict", {"case": case, "kind": "surfaceFeatureExtract", "params": {"files": [f], "angle": 150}})
    req("POST", "/api/mesh/intent", {"case": case, "mode": "internal"})
    return level, hbg, info


def run(case, steps, timeout=900, meanwhile=None):
    job = req("POST", "/api/run", {"case": case, "steps": steps})
    if meanwhile:
        meanwhile()
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={job['id']}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(1.0)
    raise AssertionError("iş zaman aşımına uğradı")


def mesh_steps(case):
    st = req("GET", f"/api/cht?case={q(case)}")
    return ([{"app": "surfaceFeatureExtract"}, {"app": "blockMesh"}, {"app": "snappyHexMesh", "args": ["-overwrite"]},
             {"app": "checkMesh", "allowFail": True}] + st["splitSteps"])       # the server's list ends with the region check


def read(case, rel):
    return req("GET", f"/api/file?case={q(case)}&path={q(rel)}")["text"]


def seed_merge():
    """apply_locations keeps seed points written by hand: for regions without a stored point always, for names the
    case does not list (tutorial dictionaries) when the regions panel saves, but never for a region removed just now."""
    sys.path.insert(0, os.path.join(ROOT, "server"))
    import cht
    old = "(((0.005 0.005 0.005) heater) ((0.05 0.005 0.005) rightSolid) ((0 0 0.5) none) ((1 1 1) eski))"
    meta = {"regions": {"heater": {"point": [9, 9, 9]}, "rightSolid": {}}}

    def names(d):
        return [n for _, n in __import__("re").findall(r"\(\s*\(([^()]*)\)\s*([A-Za-z_]\w*)\s*\)", d["castellatedMeshControls"]["locationsInMesh"])]

    d = {"castellatedMeshControls": {"locationsInMesh": old, "locationInMesh": "(0 0 0)"}}
    check(cht.apply_locations(d, meta) and names(d) == ["heater", "rightSolid"], f"bölge noktaları: bilinen bölgenin elle yazılmış noktası korunuyor ({names(d)})")
    check("(9 9 9) heater" in d["castellatedMeshControls"]["locationsInMesh"] and "locationInMesh" not in d["castellatedMeshControls"],
          "bölge noktaları: kayıtlı nokta sözlüktekinin yerine geçiyor, locationInMesh siliniyor")
    d = {"castellatedMeshControls": {"locationsInMesh": old}}
    cht.apply_locations(d, meta, keep_unknown=True, dropped=["eski"])
    check(names(d) == ["heater", "rightSolid", "none"], f"bölge noktaları: panelden kayıtta bilinmeyen ad korunuyor, silinen bölge gidiyor ({names(d)})")
    check(cht.apply_locations({}, {"regions": {"a": {}}}) is False, "bölge noktaları: hiç nokta yoksa sözlüğe dokunulmuyor")


def alien_patches():
    """Only a patch of the background mesh is a leak into the box: a surface the user added to snappyHexMeshDict
    (an obstacle, a second STL) is an ordinary patch of the region."""
    import tempfile
    sys.path.insert(0, os.path.join(ROOT, "server"))
    import cht
    d = tempfile.mkdtemp(prefix="mfalien")
    try:
        os.makedirs(os.path.join(d, "system"))
        with open(os.path.join(d, "system", "blockMeshDict"), "w", newline="\n") as f:
            f.write("FoamFile { version 2.0; format ascii; class dictionary; object blockMeshDict; }\n"
                    "boundary ( duvarlar { type wall; faces ((0 1 2 3)); } );\n")
        cad = {"regions": {"hava": {"patches": ["inlet", "outlet", "hava"]}, "blok": {"patches": ["blok"]}},
               "interfaces": [{"name": "arayuz_hava_blok", "a": "hava", "b": "blok"}]}

        def texts(extra):
            regs = [{"name": "hava", "split": True, "patches": ["inlet", "outlet", "hava", "hava_to_blok"] + extra, "interfaces": ["hava_to_blok"]},
                    {"name": "blok", "split": True, "patches": ["blok", "blok_to_hava"], "interfaces": ["blok_to_hava"]}]
            return " | ".join(i["text"] for i in cht.cad_issues(d, cad, regs, {}, False) if i["severity"] == "error")

        check(texts([]) == "" and texts(["engel"]) == "", f"bölge denetimi: sözlüğe eklenen başka yüzeyin yaması hata değil ({texts(['engel'])[:120]})")
        t = texts(["duvarlar"])
        check("arka plan kutusuna taşmış" in t and "'duvarlar'" in t, "bölge denetimi: blockMeshDict yaması (adı ne olursa olsun) taşma sayılıyor")
        check("'background'" in texts(["background"]), "bölge denetimi: sihirbazın kutu yaması taşma sayılıyor")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    seed_merge()
    alien_patches()
    pay = cad_payload("nested")
    if pay is None:
        print("  (node yok: çok bölgeli CAD testi atlandı)")
        print("TÜM ÇOK BÖLGELİ CAD TESTLERİ GEÇTİ")
        return
    check(pay["nOpen"] == 0 and not pay["problems"], "CAD çekirdeği: çok bölgeli yüzey kapalı, engel yok")
    check(pay["solids"] == ["boru", "inlet", "outlet", "arayuz_boru_akiskan"], f"STL solid adları ({pay['solids']})")
    check(pay["stl"].count("\nendsolid ") + pay["stl"].startswith("endsolid") == 4 or pay["stl"].count("endsolid") == 4, "tek STL içinde 4 solid")
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    cases = []
    try:
        for _ in range(150):
            try:
                env = req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        r = req("POST", "/api/cases/create", {"name": "cadBolgeTest", "mode": "template", "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST",
                                               "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.1], "cells": [4, 2, 2]}})
        case = r["path"]
        cases.append(case)
        body = {"case": case, "name": "icice", "file": "icice", "stl": pay["stl"], "model": pay["model"],
                "regions": pay["regions"], "interfaces": pay["interfaces"]}

        # --- refusals
        refused(409, "POST", "/api/cad/export_regions", dict(body, convert=None), "tek bölgeli vaka: dönüştürme onayı olmadan 409")
        refused(400, "POST", "/api/cad/export_regions", dict(body, regions=pay["regions"][:1], convert={"solver": "chtMultiRegionSimpleFoam"}), "tek bölge 400")
        nopt = [dict(pay["regions"][0], point=None), pay["regions"][1]]
        refused(400, "POST", "/api/cad/export_regions", dict(body, regions=nopt, convert={"solver": "chtMultiRegionSimpleFoam"}), "noktasız bölge 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, convert={"solver": "simpleFoam"}), "çok bölgeli olmayan çözücü 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, stl="bos", convert={"solver": "chtMultiRegionSimpleFoam"}), "geçersiz STL 400")
        okc = {"solver": "chtMultiRegionSimpleFoam"}
        refused(400, "POST", "/api/cad/export_regions", dict(body, regions=[dict(pay["regions"][0], name="nul"), pay["regions"][1]], convert=okc),
                "Windows aygıt adı (nul) bölge adı olamaz 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, regions=[pay["regions"][0], dict(pay["regions"][1], name=pay["regions"][0]["name"].upper())], convert=okc),
                "yalnızca büyük / küçük harfle ayrışan bölge adları 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, convert=dict(okc, model=["x"])), "geçersiz türbülans modeli 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, convert=dict(okc, simType="LES")), "geçersiz akış türü 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, interfaces=["x"], convert=okc), "geçersiz arayüz listesi 400")
        refused(400, "POST", "/api/cad/export_regions", dict(body, regions=[dict(pay["regions"][0], patches=5), pay["regions"][1]], convert=okc),
                "geçersiz yama listesi 400")
        s0 = req("GET", f"/api/case?case={q(case)}")
        check(not s0.get("cht") and s0["application"] == "simpleFoam" and os.path.exists(os.path.join(case, "0", "U")),
              "reddedilen istekler vakayı değiştirmedi")
        os.makedirs(os.path.join(case, "processor0", "50"))
        e = refused(409, "POST", "/api/cad/export_regions", dict(body, convert=okc), "birleştirilmemiş paralel sonuç (processor0/50) varken 409")
        check("processor0/50" in e, f"409 metni processor* sonucunu adıyla söylüyor ({e[-160:]})")
        os.makedirs(os.path.join(case, "100"))
        with open(os.path.join(case, "100", "U"), "w") as f:
            f.write("x")
        refused(409, "POST", "/api/cad/export_regions", dict(body, convert={"solver": "chtMultiRegionSimpleFoam"}), "eski sonuç dizini varken 409 (clearResults yok)")

        # --- export + in-place conversion
        r = req("POST", "/api/cad/export_regions", dict(body, convert={"solver": "chtMultiRegionSimpleFoam", "simType": "RAS", "model": "kOmegaSST", "clearResults": True}))
        check(r["converted"] and r["solver"] == "chtMultiRegionSimpleFoam" and r["path"] == "constant/triSurface/icice.stl", f"dışa aktarıldı ve dönüştürüldü ({r['path']})")
        check(not os.path.isdir(os.path.join(case, "100")), "tek bölgeli sonuç dizini silindi")
        check(not os.path.isdir(os.path.join(case, "processor0")), "tek bölgeli ayrıştırma (processor*) silindi")
        check(r["info"]["openEdges"] == 0 and [x["name"] for x in r["info"]["regions"]] == pay["solids"], "yazılan STL: açık kenar yok, solid adları aynı")
        check("0/U" in r["removed"] and not os.path.exists(os.path.join(case, "0", "U")), "tek bölgeli alan dosyaları kaldırıldı (0/U)")
        check(not os.path.exists(os.path.join(case, "constant", "transportProperties")) and not os.path.exists(os.path.join(case, "constant", "turbulenceProperties")),
              "tek bölgeli malzeme / türbülans sözlükleri kaldırıldı")
        s1 = req("GET", f"/api/case?case={q(case)}")
        check(s1["application"] == "chtMultiRegionSimpleFoam" and s1.get("cht"), "vaka özeti: çok bölgeli çözücü")
        for rel in ("constant/regionProperties", "system/akiskan/fvSchemes", "system/boru/fvSolution", "constant/akiskan/thermophysicalProperties",
                    "constant/boru/thermophysicalProperties", "system/blockMeshDict"):
            check(os.path.exists(os.path.join(case, rel)), f"{rel} var")
        rp = read(case, "constant/regionProperties")
        check("akiskan" in rp.split("solid")[0] and "boru" in rp.split("solid")[1], "regionProperties: akiskan akışkan, boru katı")
        st = req("GET", f"/api/cht?case={q(case)}")
        check(st["cad"] and st["cad"]["file"] == "icice.stl" and abs(st["cad"]["minGap"] - pay["regions"][0]["gap"]) < 1e-12, "cht durumu CAD bilgisini taşıyor (dosya, en dar yer)")
        check(sorted(st["seeded"]) == ["akiskan", "boru"] and all(x["point"] for x in st["regions"]), "her bölgenin bölge noktası kayıtlı")
        check([i["a"] + ">" + i["b"] for i in st["cad"]["interfaces"]] == ["boru>akiskan"], "arayüz beklentisi kayıtlı")
        info = req("GET", f"/api/surface/info?case={q(case)}&path={q('constant/triSurface/icice.stl')}")
        check(info.get("multiRegion") and not info["closed"] and info["openEdges"] == 0, "surface/info: çok bölgeli yüzey olarak işaretli (açık kenar yok)")
        vtot = sum(x["volume"] for x in pay["regions"])
        check(abs(info["volume"] - vtot) < 1e-9 * max(1, vtot) + 1e-12, "surface/info hacmi = bölge hacimlerinin toplamı")
        m = req("GET", f"/api/cad/model?case={q(case)}&name=icice")
        check(any(n["kind"] == "partition" for n in m["model"]["nodes"]), "CAD modeli (bölme düğümüyle) kaydedildi")

        # --- region wizard dictionaries
        level, hbg, _ = wizard(case, st)
        check(level == 2, f"sihirbaz seviyesi: en ince bölgeye ≥ ~4 hücre (h0={hbg:.4g}, seviye {level})")
        sn = read(case, "system/snappyHexMeshDict")
        check("locationsInMesh" in sn and "locationInMesh " not in sn.replace("locationsInMesh", "") and "locationInMesh\t" not in sn,
              "snappyHexMeshDict: locationsInMesh var, locationInMesh yok")
        check("akiskan)" in sn and "boru)" in sn and "allowFreeStandingZoneFaces false" in " ".join(sn.split()), "bölge noktaları ve allowFreeStandingZoneFaces false yazıldı")
        msg = refused(400, "POST", "/api/action", {"case": case, "action": "autoLocation", "params": {"mode": "internal"}}, "çok bölgeli vakada autoLocation 400")
        check("locationsInMesh" in msg, "autoLocation reddi nedenini söylüyor")
        check("locationInMesh " not in read(case, "system/snappyHexMeshDict").replace("locationsInMesh", ""), "autoLocation sözlüğe locationInMesh eklemedi")
        v = req("POST", "/api/validate", {"case": case})
        ids = [i["id"] for i in v.get("issues", [])]
        check("snappy-loc-both" not in ids and "snappy-loc-outside" not in ids, "ön denetim: bölge noktaları arka plan kutusunun içinde")

        if not env.get("ok"):
            print("  (OpenFOAM yok: mesh bölümü atlandı)")
            print("TÜM ÇOK BÖLGELİ CAD TESTLERİ GEÇTİ")
            return

        # --- mesh + split + check
        j = run(case, mesh_steps(case))
        check(j["status"] == "done", f"mesh + bölgelere ayırma işi tamamlandı ({j['status']}: {j.get('error')}; "
                                     + ", ".join(f"{x.get('name')}={x.get('status')}" for x in j["steps"]) + ")")
        st = req("GET", f"/api/cht?case={q(case)}")
        by = {x["name"]: x for x in st["regions"]}
        check(st["split"] and all(x["split"] for x in st["regions"]), "iki bölge mesh'i de oluştu")
        check(set(by["akiskan"]["patches"]) == {"inlet", "outlet", "akiskan_to_boru"}, f"akiskan yamaları ({by['akiskan']['patches']})")
        check(set(by["boru"]["patches"]) == {"boru", "boru_to_akiskan"}, f"boru yamaları ({by['boru']['patches']})")
        check(by["akiskan"]["interfaces"] == ["akiskan_to_boru"] and by["boru"]["interfaces"] == ["boru_to_akiskan"], "arayüz yamaları eşleşti")
        check(not [i for i in st["issues"] if i["severity"] in ("error", "warn")], f"bölge denetimi temiz ({st['issues']})")
        zc = {z["name"]: z["n"] for z in st["zones"]}
        check(zc.get("akiskan", 0) > 0 and zc.get("boru", 0) > 0, f"iki hücre bölgesi de dolu ({zc})")
        # volume split: the pipe wall holds 64 % of the cross-section
        fr = zc["boru"] / (zc["boru"] + zc["akiskan"])
        check(0.35 < fr < 0.9, f"hücre dağılımı makul (boru payı {fr:.2f})")
        bnd = read(case, "constant/akiskan/polyMesh/boundary")
        check("mappedWall" in bnd and "sampleRegion" in bnd and "boru" in bnd, "akiskan_to_boru mappedWall, karşı bölge boru")
        for rel in ("0/akiskan/T", "0/akiskan/U", "0/boru/T"):
            check(os.path.exists(os.path.join(case, rel)), f"{rel} yazıldı")
        tf = read(case, "0/akiskan/T")
        check("akiskan_to_boru" in tf and "turbulentTemperatureRadCoupledMixed" in tf and "inlet" in tf, "arayüzde eşlenik sıcaklık koşulu, girişte sabit sıcaklık")
        d = req("GET", f"/api/mesh/diag?case={q(case)}")
        check(d.get("region") is None, "tek noktalı sızıntı denetimi çok bölgeli vakada devre dışı")

        # --- re-export into the (now CHT) case: materials are kept, no conversion
        req("POST", "/api/cht/regions", {"case": case, "rest": "", "regions": [
            {"name": "boru", "kind": "solid", "material": "copper", "T0": 350, "power": 25, "point": " ".join(str(x) for x in pay["regions"][0]["point"])},
            {"name": "akiskan", "kind": "fluid", "material": "air", "T0": 290, "power": 0, "point": " ".join(str(x) for x in pay["regions"][1]["point"])}]})
        r2 = req("POST", "/api/cad/export_regions", dict(body, convert=None))
        check(not r2["converted"] and r2["removedRegions"] == [], "çok bölgeli vakaya yeniden dışa aktarım: dönüştürme yok")
        st2 = req("GET", f"/api/cht?case={q(case)}")
        b2 = {x["name"]: x for x in st2["regions"]}
        check(b2["boru"]["material"] == "copper" and b2["boru"]["T0"] == 350 and b2["boru"]["power"] == 25 and b2["akiskan"]["T0"] == 290,
              "yeniden dışa aktarım malzeme / T0 / ısı kaynağını korudu")
        check(st2["cad"] and sorted(st2["seeded"]) == ["akiskan", "boru"], "CAD bilgisi ve bölge noktaları yerinde")

        # --- the exported surface is changed afterwards (transform, restored backup): the stored seed points and
        # thicknesses describe another surface, so the status says so until the model is exported again
        check(st2.get("cadFileChanged") is False, "yüzey dosyası dışa aktarılanla aynı")
        with open(os.path.join(case, "constant", "triSurface", "icice.stl"), "a", encoding="ascii", newline="\n") as f:
            f.write("\n")
        stc = req("GET", f"/api/cht?case={q(case)}")
        check(stc["cadFileChanged"] and any("dışa aktarımdan sonra değişti" in i["text"] for i in stc["issues"]),
              "değişen yüzey dosyası bildiriliyor")
        req("POST", "/api/cad/export_regions", dict(body, convert=None))
        st2 = req("GET", f"/api/cht?case={q(case)}")
        check(st2["cadFileChanged"] is False and not any("dışa aktarımdan sonra değişti" in i["text"] for i in st2["issues"]),
              "yeniden dışa aktarınca uyarı kalkıyor")

        # --- too coarse on purpose: snappyHexMesh still exits with 0; the region check must not pass silently
        wizard(case, st2, h0=0.05, level=0)
        j = run(case, mesh_steps(case))
        st3 = req("GET", f"/api/cht?case={q(case)}")
        bad = [i for i in st3["issues"] if i["severity"] in ("error", "warn")]
        p3 = {x["name"]: set(x["patches"]) for x in st3["regions"]}
        clean = (j["status"] == "done" and not bad and p3.get("akiskan") == {"inlet", "outlet", "akiskan_to_boru"} and p3.get("boru") == {"boru", "boru_to_akiskan"})
        check(j["status"] == "failed" or bad or clean, f"kaba mesh: iş {j['status']}, uyarılar {len(bad)}")
        check(not (j["status"] == "done" and not bad) or clean, "kaba mesh sessizce yanlış bölgelerle bitmedi")
        print(f"   kaba mesh sonucu: iş={j['status']} hata={j.get('error')} uyarı={[i['text'][:60] for i in bad]}")
        check(j["status"] == "failed" and any("Hücresi olmayan bölge" in i["text"] or "duvar olarak kaldı" in i["text"] for i in bad),
              "kaba mesh: iş başarısız, nedeni adıyla söyleniyor (boş bölge / arayüz duvar kaldı)")

        # --- a background box the user kept although it does not contain the model: whatever its patches are called,
        # the truncated mesh (the inlet end is cut away) must not pass as "done"
        level, hbg, info = wizard(case, st2)
        mn, mx = info["bounds"]
        faces = ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")

        def box(lo, hi):
            req("POST", "/api/template/dict", {"case": case, "kind": "blockMeshBox", "params": {
                "min": lo, "max": hi, "cells": [max(1, round((b - a) / hbg)) for a, b in zip(lo, hi)], "grading": [1, 1, 1],
                "patches": {k: ["walls", "wall"] for k in faces}}})

        pad = 0.1 * (mx[1] - mn[1])
        box([mn[0] + 0.25 * (mx[0] - mn[0]), mn[1] - pad, mn[2] - pad], [mx[0] + pad, mx[1] + pad, mx[2] + pad])
        ids = [i["id"] for i in req("POST", "/api/validate", {"case": case}).get("issues", [])]
        check("snappy-loc-outside" not in ids, "kesik kutu: bölge noktaları kutunun içinde (ön denetim bunu yakalayamaz)")
        j = run(case, mesh_steps(case))
        st4 = req("GET", f"/api/cht?case={q(case)}")
        txt = " | ".join(i["text"] for i in st4["issues"] if i["severity"] == "error")
        print(f"   kesik kutu: iş={j['status']} hata={str(j.get('error'))[:90]}")
        check(j["status"] == "failed", "kesik kutu: iş 'tamamlandı' diye bitmedi")
        check("arka plan kutusuna taşmış" in txt and "'walls'" in txt, f"kesik kutu: kutudan kalan yama adıyla söyleniyor ({txt[:160]})")
        check("modeldeki yama mesh'te yok: inlet" in txt, "kesik kutu: kaybolan inlet yaması söyleniyor")

        # --- pre-flight of a CHT case runs the snappy checks too: a box that leaves the seed points outside
        box([mn[0] + 0.75 * (mx[0] - mn[0]), mn[1] - pad, mn[2] - pad], [mx[0] + pad, mx[1] + pad, mx[2] + pad])
        v = req("POST", "/api/validate", {"case": case})
        hit = [i for i in v.get("issues", []) if i["id"] == "snappy-loc-outside"]
        check(hit and hit[0]["severity"] == "error" and "akiskan" in hit[0]["message"] and "boru" in hit[0]["message"],
              f"ön denetim: kutunun dışındaki bölge noktaları yakalanıyor ({[i['id'] for i in v.get('issues', [])]})")

        # --- second scenario: a heated block on the floor of a duct, exported into a CHT case made from the template
        pay2 = cad_payload("plate")
        check(pay2["nOpen"] == 0 and pay2["solids"] == ["inlet", "outlet", "hava", "blok", "arayuz_hava_blok"], f"kanal + blok: solid adları ({pay2['solids']})")
        r = req("POST", "/api/cases/create", {"name": "cadBolgeTest2", "mode": "template", "solver": "chtMultiRegionSimpleFoam", "simType": "laminar"})
        case2 = r["path"]
        cases.append(case2)
        body2 = {"case": case2, "name": "kanal", "file": "kanal", "stl": pay2["stl"].replace("solid icice", "solid kanal"), "model": pay2["model"],
                 "regions": pay2["regions"], "interfaces": pay2["interfaces"]}
        # the template's way to make the solid: a box cellZone by topoSet (the Run panel would lay it over the CAD zones)
        with open(os.path.join(case2, "system", "topoSetDict"), "w", newline="\n") as f:
            f.write("FoamFile { version 2.0; format ascii; class dictionary; object topoSetDict; }\n"
                    "actions ( { name blok; type cellZoneSet; action new; source boxToCell; box (0.10 0 0) (0.15 0.02 0.02); } );\n")
        r = req("POST", "/api/cad/export_regions", body2)
        check(not r["converted"] and sorted(r["removedRegions"]) == ["fluid", "solid"], f"şablon bölgeleri listeden çıktı ({r['removedRegions']})")
        check(r.get("removedTopoSet") and not os.path.exists(os.path.join(case2, "system", "topoSetDict")),
              "şablonun kutu bölgeli topoSetDict'i kaldırıldı (bölgeler artık CAD modelinden)")
        st = req("GET", f"/api/cht?case={q(case2)}")
        check([x["name"] for x in st["regions"]] == ["hava", "blok"] and st["rest"] == "hava", f"bölge listesi CAD modelinden ({[x['name'] for x in st['regions']]}, kalan → {st['rest']})")
        level, hbg, _ = wizard(case2, st)
        # en ince yer bloğun üstündeki / yanındaki 30 mm'lik hava aralığıdır (tohumun durduğu ferah yer değil)
        check(abs(st["cad"]["minGap"] - 0.03) < 1e-3 and level == 2, f"kanal + blok: en ince yer {st['cad']['minGap']:.4g}, sihirbaz seviyesi {level} (h0={hbg:.4g})")
        j = run(case2, mesh_steps(case2))
        check(j["status"] == "done", f"kanal + blok: mesh + bölgelere ayırma tamam ({j['status']}: {j.get('error')})")
        st = req("GET", f"/api/cht?case={q(case2)}")
        by = {x["name"]: set(x["patches"]) for x in st["regions"]}
        check(by["hava"] == {"inlet", "outlet", "hava", "hava_to_blok"}, f"hava yamaları ({sorted(by['hava'])})")
        check(by["blok"] == {"blok", "blok_to_hava"}, f"blok yamaları ({sorted(by['blok'])})")
        check(not [i for i in st["issues"] if i["severity"] in ("error", "warn")], f"kanal + blok: bölge denetimi temiz ({st['issues']})")
        check(not st["meshOlderThanCad"] and not st["snappyStale"], "mesh ve sözlük modelin son dışa aktarımıyla uyumlu")

        # --- the model is exported again with a renamed region: the mesh and the dictionary now describe the old model
        ren = lambda s: s.replace("arayuz_hava_blok", "arayuz_hava_isitici")  # noqa: E731
        body3 = dict(body2, stl=ren(body2["stl"]),
                     regions=[dict(x, name="isitici") if x["name"] == "blok" else x for x in pay2["regions"]],
                     interfaces=[dict(i, name=ren(i["name"]), a="isitici" if i["a"] == "blok" else i["a"],
                                      b="isitici" if i["b"] == "blok" else i["b"]) for i in pay2["interfaces"]])
        r = req("POST", "/api/cad/export_regions", body3)
        check(r["removedRegions"] == ["blok"] and r["hasMesh"], f"yeniden adlandırılan bölge: eskisi listeden çıktı ({r['removedRegions']})")
        check(r["snappyStale"] == {"gone": ["arayuz_hava_blok"], "fresh": ["arayuz_hava_isitici"]}, f"dışa aktarım eski sözlüğü bildiriyor ({r['snappyStale']})")
        st = req("GET", f"/api/cht?case={q(case2)}")
        txt = " | ".join(i["text"] for i in st["issues"])
        check(st["meshOlderThanCad"] and "son dışa aktarımından eski" in txt, "durum: mesh modelden eski deniyor")
        check(st["snappyStale"] and "önceki dışa aktarımındaki yüzey adlarını" in txt, "durum: sözlük eski adları kullanıyor deniyor")
        check(not [i for i in st["issues"] if i["severity"] == "error"] and "Hücresi olmayan bölge" not in txt,
              f"eski mesh için yanıltıcı 'hücresi olmayan bölge' hatası yok ({txt[:200]})")
        req("POST", "/api/file/delete", {"case": case2, "path": "system/snappyHexMeshDict"})
        st = req("GET", f"/api/cht?case={q(case2)}")
        wizard(case2, st)
        st = req("GET", f"/api/cht?case={q(case2)}")
        check(not st["snappyStale"], "sihirbaz sözlüğü yeniden yazınca eski ad uyarısı kalkıyor")
        check(st["splitSteps"][-1].get("fn") == "chtCheck", "bölgelere ayırma adımları bölge denetimiyle bitiyor")
        # an export while the mesh job runs would swap the files under it: refused
        j = run(case2, mesh_steps(case2), meanwhile=lambda: refused(409, "POST", "/api/cad/export_regions", body3, "iş çalışırken dışa aktarım 409"))
        st = req("GET", f"/api/cht?case={q(case2)}")
        by = {x["name"]: set(x["patches"]) for x in st["regions"]}
        check(j["status"] == "done" and by.get("isitici") == {"blok", "isitici_to_hava"} and "hava_to_isitici" in by["hava"],
              f"yeniden adlandırılan bölgeyle mesh + ayırma ({j['status']}, {sorted(by.get('isitici') or [])})")
        check(not st["meshOlderThanCad"] and not [i for i in st["issues"] if i["severity"] in ("error", "warn")], f"yeniden mesh sonrası temiz ({st['issues']})")

        # --- a copy of the case keeps the region set-up and the record of the export (the region check needs it)
        r = req("POST", "/api/cases/create", {"name": "cadBolgeTest2k", "mode": "clone", "source": case2})
        cases.append(r["path"])
        stc = req("GET", f"/api/cht?case={q(r['path'])}")
        check((stc.get("cad") or {}).get("file") == "kanal.stl" and [x["name"] for x in stc["regions"]] == ["hava", "isitici"]
              and stc["rest"] == "hava" and len(stc["seeded"]) == 2, f"kopyalanan vaka CAD kaydını ve bölge ayarlarını koruyor ({stc.get('cad')})")

        # --- the kinds were picked the wrong way round and are corrected by a second export: the fields of the old
        # kind (U of a former fluid, the coupling written for the other thermo type) must not survive
        swap = lambda b: dict(b, regions=[dict(x, kind="solid" if x["kind"] == "fluid" else "fluid") for x in b["regions"]])  # noqa: E731
        zdir = "0" if os.path.isdir(os.path.join(case2, "0", "hava")) else "0.orig"
        has = lambda reg, f: os.path.exists(os.path.join(case2, zdir, reg, f))  # noqa: E731
        check(has("hava", "U") and not has("isitici", "U"), "tür değişmeden önce: akışkanın U alanı var, katının yok")
        req("POST", "/api/cad/export_regions", swap(body3))
        check(not has("hava", "U") and has("isitici", "U") and "solidThermo" in read(case2, f"{zdir}/hava/T")
              and "fluidThermo" in read(case2, f"{zdir}/isitici/T"), "tür ters çevrilince bölge alanları yeni türe göre yeniden yazıldı")
        req("POST", "/api/cad/export_regions", body3)
        check(has("hava", "U") and not has("isitici", "U") and "fluidThermo" in read(case2, f"{zdir}/hava/T")
              and "solidThermo" in read(case2, f"{zdir}/isitici/T") and "fluidThermo" not in read(case2, f"{zdir}/isitici/T"),
              "tür düzeltilince alanlar yine doğru türde (eski türün koşulu kalmadı)")
        req("POST", "/api/dict/ops", {"case": case2, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "3"}, {"op": "set", "path": ["writeInterval"], "value": "3"}]})
        j = run(case2, [{"app": "chtMultiRegionSimpleFoam"}])
        check(j["status"] == "done", f"tür düzeltmesinden sonra çözücü başlıyor ve 3 adım atıyor ({j['status']}: {j.get('error')})")

        # --- parallel: decomposePar -allRegions reads system/<region>/decomposeParDict (no fallback to system/)
        req("POST", "/api/dict/ops", {"case": case2, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "6"}, {"op": "set", "path": ["writeInterval"], "value": "6"}]})
        j = run(case2, [{"app": "decomposePar", "args": ["-force", "-allRegions"], "np": 2},
                        {"app": "chtMultiRegionSimpleFoam", "parallel": True, "np": 2},
                        {"app": "reconstructPar", "args": ["-allRegions", "-latestTime"]}])
        dd = [os.path.exists(os.path.join(case2, "system", n, "decomposeParDict")) for n in ("hava", "isitici")]
        check(j["status"] == "done" and all(dd), f"paralel çok bölgeli çalıştırma: ayrıştırma + 2 süreç + birleştirme ({j['status']}: {j.get('error')}, bölge sözlükleri {dd})")
        print("TÜM ÇOK BÖLGELİ CAD TESTLERİ GEÇTİ")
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
    main()
