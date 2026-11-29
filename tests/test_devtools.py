"""End-to-end test of the compiler workspace, user-library integration and coded entries
(Linux/WSL, or native Windows with the bundled runtime: MYFOAM_OPENFOAM / MYFOAM_TOOLS set).

Builds real projects with wmake into $FOAM_USER_LIBBIN / $FOAM_USER_APPBIN and removes them at the end.
    python3 tests/test_devtools.py [--keep] [--quick]
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import winsupport  # noqa: E402,F401
import foamenv  # noqa: E402

FE0 = foamenv.FoamEnv()
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8797)
BASE = f"http://127.0.0.1:{PORT}"
DEV = os.path.expanduser("~/myFoam/src-test")
TC = os.path.expanduser("~/myFoam/testcases/devCavity")
KEEP = "--keep" in sys.argv
QUICK = "--quick" in sys.argv
PFX = "mfT"


def req(method, path, body=None, text=None, headers=None):
    data, hd = None, dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hd["Content-Type"] = "application/json"
    if text is not None:
        data = text.encode()
        hd["Content-Type"] = "text/plain; charset=utf-8"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=hd)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:1500]}")


def q(**kw):
    return "?" + urllib.parse.urlencode(kw)


def wait_job(jid, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", "/api/job" + q(id=jid))
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(1)
    raise RuntimeError("iş zaman aşımı")


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg, flush=True)
    if not cond:
        raise SystemExit(1)


def build(proj):
    j = req("POST", "/api/dev/build", {"project": proj})
    j = wait_job(j["id"])
    return j


import urllib.parse  # noqa: E402


def main():
    env = dict(os.environ, MYFOAM_DEV_ROOT=DEV)
    shutil.rmtree(DEV, ignore_errors=True)
    srv = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    made_targets = []
    try:
        for _ in range(60):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.5)
        print("== güvenlik: yabancı Host / Origin reddedilir")
        for hd in ({"Host": "evil.example:8797"}, {"Origin": "http://evil.example"}):
            try:
                req("GET", "/api/env", headers=hd)
                check(False, f"{hd} kabul edildi")
            except RuntimeError as e:
                check("403" in str(e), f"{hd} → 403")
        req("GET", "/api/env", headers={"Origin": f"http://localhost:{PORT}"})

        print("== derleyici ortamı")
        pr = req("GET", "/api/dev/projects")
        check(pr["wmake"] and pr["compiler"], f"wmake + g++ bulundu ({pr['compiler']})")
        check(pr["root"] == DEV, "proje kökü test dizini")

        print("== BC projesi (foamNewBC) + derleme + tip keşfi")
        bc = req("POST", "/api/dev/create", {"kind": "bc", "name": PFX + "Inlet", "opts": {"base": "fixedValue", "fieldType": "vector"}})
        check(bc["kind"] == "lib" and bc["target"] == PFX + "Inlet", "proje oluştu, hedef lib" + PFX + "Inlet")
        j = build(bc["dir"])
        check(j["status"] == "done", f"derleme bitti ({j['status']})")
        made_targets.append(("lib", PFX + "Inlet"))
        reg = req("GET", "/api/userlibs")
        e = next((x for x in reg["libs"] if x["name"] == PFX + "Inlet"), None)
        check(e and PFX + "Inlet" in e["types"].get("vectorBC", []), f"vectorBC tipi keşfedildi: {e and e['types']}")
        cat = req("GET", "/api/catalog")
        bt = cat["BC_TYPES"].get(PFX + "Inlet")
        check(bt and bt["cat"] == "Kendi derlediklerim" and bt["lib"] == PFX + "Inlet", "katalogda 'Kendi derlediklerim' grubunda")
        keys = [p[0] for p in bt["params"]]
        check({"scalarData", "data", "fieldData", "timeVsData", "wordName"} <= set(keys), f"parametreler kaynaktan çıkarıldı: {keys}")

        print("== derleme hatası teşhisi")
        src = os.path.join(bc["dir"], PFX + "InletFvPatchVectorField.C")
        txt = open(src).read()
        bad = txt.replace('#include "addToRunTimeSelectionTable.H"', '#include "addToRunTimeSelectionTable.H"\n#include "turbulenceModel.H"', 1)
        bad = bad.replace("fixedValueFvPatchVectorField::evaluate();", "fixedValueFvPatchVectorField::evaluate();\n    scalar zz = yyUndefined;", 1)
        open(src, "w").write(bad)
        mk0 = req("GET", "/api/dev/make" + q(project=bc["dir"]))
        j = build(bc["dir"])
        check(j["status"] == "failed", "hatalı kod derlenmedi")
        dg = req("GET", "/api/dev/diagnose" + q(project=bc["dir"]))
        print("    ", dg["summary"])
        hdr = next((x for x in dg["errors"] if "turbulenceModel.H" in x["message"]), None)
        und = next((x for x in dg["errors"] if "yyUndefined" in x["message"]), None)
        check(hdr is not None or und is not None, "hata satırları ayrıştırıldı")
        if hdr:
            check(hdr["file"].endswith(".C") and hdr["line"] > 0 and hdr["fixes"], f"eksik başlık: {hdr['file']}:{hdr['line']} → {hdr['fixes'][0]['label']}")
            r = req("POST", "/api/dev/fix", {"project": bc["dir"], "fix": hdr["fixes"][0]})
            mk = req("GET", "/api/dev/make" + q(project=bc["dir"]))
            check(any("TurbulenceModels/turbulenceModels" in t for t in mk["inc"]) and len(mk["inc"]) > len(mk0["inc"]),
                  f"Make/options düzeltildi: {r['message']}")
            j = build(bc["dir"])
            dg = req("GET", "/api/dev/diagnose" + q(project=bc["dir"]))
            und = next((x for x in dg["errors"] if "yyUndefined" in x["message"]), None)
        check(und is not None and und["line"] > 0 and und["explain"], f"tanımsız ad: satır {und and und['line']} — {und and und['explain']}")
        open(src, "w").write(txt)
        j = build(bc["dir"])
        check(j["status"] == "done", "düzeltilmiş kod derlendi")

        print("== fonksiyon nesnesi projesi")
        fo = req("POST", "/api/dev/create", {"kind": "fo", "name": PFX + "FO"})
        j = build(fo["dir"])
        check(j["status"] == "done", "FO derlendi")
        made_targets.append(("lib", fo["target"]))
        reg = req("GET", "/api/userlibs")
        e = next((x for x in reg["libs"] if x["name"] == fo["target"]), None)
        check(e and PFX + "FO" in e["types"].get("functionObject", []), f"functionObject keşfedildi: {e and e['types']}")
        cat = req("GET", "/api/catalog")
        check(cat["FUNCTION_OBJECTS"].get(PFX + "FO", {}).get("lib") == fo["target"], "FO kataloğa eklendi")

        print("== BC klonlama (flowRateInletVelocity)")
        srcs = req("GET", "/api/dev/sources" + q(kind="bc"))["list"]
        check(any(b["type"] == "flowRateInletVelocity" for b in srcs), f"{len(srcs)} klonlanabilir BC")
        cb = req("POST", "/api/dev/create", {"kind": "cloneBC", "name": PFX + "FlowRate", "opts": {"source": "flowRateInletVelocity"}})
        j = build(cb["dir"])
        if j["status"] != "done":
            print(req("GET", "/api/dev/diagnose" + q(project=cb["dir"]))["errors"][:3])
        check(j["status"] == "done", "klon BC derlendi")
        made_targets.append(("lib", cb["target"]))
        reg = req("GET", "/api/userlibs")
        e = next((x for x in reg["libs"] if x["name"] == cb["target"]), None)
        check(e and PFX + "FlowRate" in e["types"].get("vectorBC", []), "klon tipi keşfedildi")

        if not QUICK:
            print("== çözücü klonlama (simpleFoam → mfTSimpleFoam)")
            cs = req("POST", "/api/dev/create", {"kind": "cloneSolver", "name": PFX + "SimpleFoam", "opts": {"parent": "simpleFoam"}})
            check(cs["kind"] == "app", "uygulama projesi")
            j = build(cs["dir"])
            if j["status"] != "done":
                print(req("GET", "/api/dev/diagnose" + q(project=cs["dir"]))["errors"][:3])
            check(j["status"] == "done", "klon çözücü derlendi")
            made_targets.append(("app", PFX + "SimpleFoam"))
            cat = req("GET", "/api/catalog")
            s = cat["SOLVERS"].get(PFX + "SimpleFoam")
            check(s and s["family"] == "inc" and s["parent"] == "simpleFoam" and s["steady"], f"atası simpleFoam, aile {s and s['family']}")
            env_ = req("GET", "/api/env")
            check(PFX + "SimpleFoam" in env_["apps"], "uygulama listesinde")

        print("== vakada kullanım: libs ön kontrolü")
        shutil.rmtree(TC, ignore_errors=True)
        fe_tut = FE0.tutorials
        shutil.copytree(os.path.join(fe_tut, "incompressible/icoFoam/cavity/cavity"), TC)
        req("POST", "/api/cases/open", {"path": TC})
        j = req("POST", "/api/run", {"case": TC, "steps": [{"app": "blockMesh"}]})
        wait_job(j["id"])
        ops = [{"op": "set", "path": ["boundaryField", "movingWall"],
                "value": {"type": PFX + "Inlet", "scalarData": "1", "data": "(1 0 0)", "fieldData": "uniform (1 0 0)",
                          "timeVsData": "constant (1 0 0)", "wordName": "w", "value": "uniform (1 0 0)"}}]
        req("POST", "/api/dict/ops", {"case": TC, "path": "0/U", "ops": ops})
        iss = req("POST", "/api/validate", {"case": TC})["issues"]
        nl = next((i for i in iss if i["id"] == "lib-not-loaded"), None)
        check(nl is not None and nl["fixes"][0]["action"] == "ensureLibs", f"'lib yüklenmiyor' uyarısı: {nl and nl['title']}")
        check(not any(i["id"] == "unknown-bc" for i in iss), "tanınmayan tip uyarısı YOK")
        req("POST", "/api/action", {"case": TC, "action": "ensureLibs", "params": nl["fixes"][0]})
        libs = req("GET", "/api/libs" + q(case=TC))["libs"]
        check(any(x["name"] == PFX + "Inlet" and x["found"] for x in libs), "controlDict libs eklendi ve bulundu")
        iss = req("POST", "/api/validate", {"case": TC})["issues"]
        check(not any(i["id"] in ("lib-not-loaded", "unknown-bc", "lib-missing") for i in iss), "ön kontrol temiz")
        j = wait_job(req("POST", "/api/run", {"case": TC, "steps": [{"app": "icoFoam"}]})["id"])
        check(j["status"] == "done", "icoFoam kendi BC'mizle çalıştı")
        req("POST", "/api/dict/ops", {"case": TC, "path": "system/controlDict", "ops": [{"op": "set", "path": ["libs"], "value": '("libnoSuchLibXYZ.so")'}]})
        iss = req("POST", "/api/validate", {"case": TC})["issues"]
        check(any(i["id"] == "lib-missing" for i in iss), "olmayan kütüphane yakalandı")
        req("POST", "/api/dict/ops", {"case": TC, "path": "system/controlDict", "ops": [{"op": "delete", "path": ["libs"]}]})
        req("POST", "/api/dict/ops", {"case": TC, "path": "0/U", "ops": [{"op": "set", "path": ["boundaryField", "movingWall"],
                                                                            "value": {"type": "fixedValue", "value": "uniform (1 0 0)"}}]})

        print("== kodlu BC: oluştur, derle, hata eşle")
        r = req("POST", "/api/coded/create", {"case": TC, "kind": "bc", "opts": {"name": "lidRamp", "field": "U", "patch": "movingWall", "snippet": "ramp", "vector": True}})
        ent = req("GET", "/api/coded/entry" + q(case=TC, file=r["file"], path=json.dumps(r["path"])))
        check("tRamp" in ent["codes"]["code"], "şablon kod yazıldı")
        j = wait_job(req("POST", "/api/coded/test", {"case": TC, "file": r["file"], "path": r["path"]})["id"])
        res = req("GET", "/api/coded/result" + q(case=TC, file=r["file"], path=json.dumps(r["path"])))
        if foamenv.WINDOWS and res["status"] == "blocked":
            # OpenFOAM's Windows build: isAdministrator() is always true → dynamicCode is refused for everyone
            check(True, "Windows: OpenFOAM kodlu girdileri reddediyor → 'blocked' olarak bildirildi")
            dg = req("POST", "/api/diagnose", {"case": TC, "job": j["id"]})
            check(any(i["id"] == "coded-blocked-windows" for i in dg["issues"]), "teşhis: nedeni ve Derleyici yolu açıklandı")
            r2 = req("POST", "/api/coded/create", {"case": TC, "kind": "fo", "opts": {"name": "maxU", "snippet": "maxU"}})
            wait_job(req("POST", "/api/coded/test", {"case": TC, "file": r2["file"], "path": r2["path"]})["id"])
            res = req("GET", "/api/coded/result" + q(case=TC, file=r2["file"], path=json.dumps(r2["path"])))
            check(res["status"] == "blocked", f"kodlu FO da 'blocked' ({res['status']})")
            check(not os.path.exists(os.path.join(TC, "system", "myFoam.codedTest")), "geçici sözlük silindi")
            print("\nTÜM DEVTOOLS TESTLERİ GEÇTİ (Windows: kodlu girdiler OpenFOAM tarafından engelli)")
            return
        check(res["status"] == "ok" and res["compiled"], f"kod derlendi ({res['status']})")
        check(not os.path.exists(os.path.join(TC, "0", "mag(U)")), "deneme çıktısı temizlendi")
        code = "const scalar t = this->db().time().value();\noperator==(vector(1, 0, 0)*t*undefinedK);"
        req("POST", "/api/coded/entry", {"case": TC, "file": r["file"], "path": r["path"], "codes": {"code": code}})
        j = wait_job(req("POST", "/api/coded/test", {"case": TC, "file": r["file"], "path": r["path"]})["id"])
        res = req("GET", "/api/coded/result" + q(case=TC, file=r["file"], path=json.dumps(r["path"])))
        e = next((x for x in res["errors"] if "undefinedK" in x["message"]), None)
        check(res["status"] == "error" and e and e["key"] == "code" and e["line"] == 2, f"hata editör satırı 2'ye eşlendi: {e}")
        lines = open(os.path.join(TC, "0", "U")).read().split("\n")
        check("undefinedK" in lines[e["fileLine"] - 1], f"dosya satırı {e['fileLine']} doğru")

        print("== kodlu fonksiyon nesnesi")
        r2 = req("POST", "/api/coded/create", {"case": TC, "kind": "fo", "opts": {"name": "maxU", "snippet": "maxU"}})
        j = wait_job(req("POST", "/api/coded/test", {"case": TC, "file": r2["file"], "path": r2["path"]})["id"])
        res = req("GET", "/api/coded/result" + q(case=TC, file=r2["file"], path=json.dumps(r2["path"])))
        check(res["status"] == "ok", f"kodlu FO derlendi ({res['status']} {res.get('fatal', '')[:200]})")
        check(not os.path.exists(os.path.join(TC, "system", "myFoam.codedTest")), "geçici sözlük silindi")
        req("POST", "/api/coded/entry", {"case": TC, "file": r2["file"], "path": r2["path"],
                                         "codes": {"codeExecute": "Info<< \"x\" << endl;\nscalar q = notDefinedQ;"}})
        j = wait_job(req("POST", "/api/coded/test", {"case": TC, "file": r2["file"], "path": r2["path"]})["id"])
        res = req("GET", "/api/coded/result" + q(case=TC, file=r2["file"], path=json.dumps(r2["path"])))
        e = next((x for x in res["errors"] if "notDefinedQ" in x["message"]), None)
        check(e and e["file"] == "system/controlDict" and e["line"] == 2, f"FO hatası controlDict'e eşlendi: {e and (e['file'], e['line'], e['fileLine'])}")
        cd_lines = open(os.path.join(TC, "system", "controlDict")).read().split("\n")
        check("notDefinedQ" in cd_lines[e["fileLine"] - 1], f"controlDict satırı {e['fileLine']} doğru")
        lst = req("GET", "/api/coded" + q(case=TC))["entries"]
        check({x["kind"] for x in lst} >= {"bc", "fo"}, f"kodlu girdiler listelendi: {[(x['kind'], x['name']) for x in lst]}")

        print("== kodlu fvOption (simpleFoam pitzDaily, -dry-run)")
        PD = TC + "_pitz"
        shutil.rmtree(PD, ignore_errors=True)
        shutil.copytree(os.path.join(fe_tut, "incompressible/simpleFoam/pitzDaily"), PD)
        wait_job(req("POST", "/api/run", {"case": PD, "steps": [{"app": "blockMesh"}]})["id"])
        r3 = req("POST", "/api/coded/create", {"case": PD, "kind": "fvOption", "opts": {"name": "pushX", "snippet": "body", "fields": "(U)", "vector": True}})
        check(r3["file"] == "constant/fvOptions", "constant/fvOptions oluşturuldu")
        j = wait_job(req("POST", "/api/coded/test", {"case": PD, "file": r3["file"], "path": r3["path"]})["id"], timeout=900)
        res = req("GET", "/api/coded/result" + q(case=PD, file=r3["file"], path=json.dumps(r3["path"])))
        check(res["status"] == "ok", f"kodlu fvOption derlendi ve 1 adım çalıştı ({res['status']} {res.get('fatal', '')[:300]})")
        shutil.rmtree(PD, ignore_errors=True)
        print("\nTÜM DEVTOOLS TESTLERİ GEÇTİ")
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:  # noqa
            srv.kill()
        if not KEEP:
            for kind, t in made_targets:
                d = os.path.join(FE0.env["FOAM_USER_LIBBIN"], "lib" + t + foamenv.SO) if kind == "lib" \
                    else os.path.join(FE0.env["FOAM_USER_APPBIN"], t + foamenv.EXE)
                for f in (d, d + ".a", os.path.splitext(d)[0] + ".def") if kind == "lib" else (d,):
                    if os.path.exists(f):
                        os.remove(f)
            shutil.rmtree(DEV, ignore_errors=True)
            shutil.rmtree(TC, ignore_errors=True)
            subprocess.run([sys.executable, "-X", "utf8", "-c", "import sys; sys.path.insert(0, %r); import winsupport, foamenv, userlibs as U; "
                            "U.set_env(foamenv.FoamEnv()); U.scan(U.get_env()); s = foamenv.load_settings(); "
                            "s['recent'] = [r for r in s.get('recent', []) if 'devCavity' not in r]; foamenv.save_settings(s)"
                            % os.path.join(HERE, "..", "server")])


if __name__ == "__main__":
    main()
