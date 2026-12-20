"""myFoam.exe launcher (Windows only): runtime overlay, old-exe cleanup, self-update + restart end to end.

Builds the launcher into a temp folder (tools/build_exe.ps1 -Out, or uses MYFOAM_TEST_EXE) and runs it against a
minimal fake runtime: python\\ is a junction to the folder of the Python running this test (it needs numpy, e.g.
the release runtime's Python as used by tools/test-native.ps1), openfoam\\OpenFOAM-v2606 is a skeleton.
The launcher is isolated with MYFOAM_LAUNCHER_DATA (own log / app folder / single-instance mutex) and a temp
USERPROFILE for the server; no UI window is opened (--window none). Never contacts the internet: the update
feed is a local mock server.

    tools\\test-native.ps1 -Sandbox <dir> -Port 8691 tests\\test_launcher.py
"""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8691)
MOCK_PORT = PORT + 1
fails = 0


def ck(name, ok, info=""):
    global fails
    print(("ok  " if ok else "FAIL"), name, info)
    if not ok:
        fails += 1


def build(tmp, cfmesh=None, name="build"):
    exe = os.environ.get("MYFOAM_TEST_EXE")
    if exe and not cfmesh:
        return exe
    exe = os.path.join(tmp, name, "myFoam.exe")
    args = ["-Out", exe, "-Obj", os.path.join(tmp, name, "obj")] + (["-CfMesh", cfmesh] if cfmesh else [])
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        os.path.join(ROOT, "tools", "build_exe.ps1")] + args,
                       capture_output=True, text=True, errors="replace")
    ck("build_exe.ps1 -Out" + (" -CfMesh" if cfmesh else ""), r.returncode == 0 and os.path.isfile(exe),
       (r.stdout + r.stderr).strip().splitlines()[-1:])
    return exe


def fake_cfmesh(d):
    """A cfMesh folder as tools/native/build_cfmesh.py writes it (two tiny stand-in binaries)."""
    bins = {"cartesianMesh.exe": b"fake cartesianMesh", "libmeshLibrary.dll": b"fake dll"}
    for n, data in bins.items():
        write(os.path.join(d, "bin", n), data)
    write(os.path.join(d, "doc", "KAYNAK.txt"), "cfMesh kaynak\n")
    write(os.path.join(d, "cfmesh-src-v2606.zip"), b"not really a zip")
    files = "".join(f"file {hashlib.sha256(data).hexdigest()} {len(data)} bin/{n}\n" for n, data in sorted(bins.items()))
    write(os.path.join(d, "cfmesh-manifest.txt"),
          "# test\nfoam v2606\nwmoptions win64MingwDPInt32Opt\n"
          f"source OpenFOAM-v2606.tgz sha256 {'a' * 64}\n"
          f"srczip cfmesh-src-v2606.zip sha256 {hashlib.sha256(b'not really a zip').hexdigest()}\n"
          "compressed 100\n" + files)
    return d


def write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)


def read(p):
    with open(p, "rb") as f:
        return f.read()


def fake_runtime(rt):
    os.makedirs(os.path.join(rt, "openfoam", "OpenFOAM-v2606", "platforms"))
    r = subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(rt, "python"), os.path.dirname(sys.executable)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("mklink /J failed: " + r.stdout + r.stderr)
    write(os.path.join(rt, "tools", "myfoam-run.sh"), "old run script")
    write(os.path.join(rt, "openfoam", "OpenFOAM-v2606", "wmake", "rules", "win64Mingw", "c"), "old rule")
    tc = os.path.join(rt, "openfoam", "OpenFOAM-v2606", "tutorials", "heatTransfer", "demo")
    write(os.path.join(tc, "constant", "regionProperties"), "regions ( fluid (bottomWater topAir) solid () );")
    write(os.path.join(tc, "constant", "bottomWater", "g"), "g-data")
    write(os.path.join(tc, "constant", "topAir", "g"), "")
    os.makedirs(os.path.join(tc, "system"))


def remove_tree(d):
    """rmtree that never follows the python junction into the real runtime."""
    for root, dirs, files in os.walk(d):
        for x in list(dirs):
            p = os.path.join(root, x)
            if os.path.isjunction(p) or os.path.islink(p):
                os.rmdir(p)
                dirs.remove(x)
    shutil.rmtree(d, ignore_errors=True)


def run_exe(exe, args, env, timeout=180):
    r = subprocess.run([exe] + args, env=env, timeout=timeout)
    return r.returncode


def kv(path):
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip("\n").split("=", 1)
                    out.setdefault(k, v)
    except OSError:
        pass
    return out


def call(method, path, body=None, timeout=60):
    data = json.dumps(body or {}).encode() if method == "POST" else None
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method,
                               headers={"X-myFoam": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def server_up(timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            st, j = call("GET", "/api/update/status", timeout=5)
            if st == 200:
                return j
        except Exception:  # noqa
            pass
        time.sleep(0.5)
    return None


def pids_of(exe):
    """PIDs of processes whose image is this file (only ones this test started)."""
    ps = ("Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq '%s' } | "
          "ForEach-Object { $_.Id }") % exe.replace("'", "''")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


class Mock(http.server.BaseHTTPRequestHandler):
    release = None
    asset = b""

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps(Mock.release).encode() if self.path == "/release.json" else Mock.asset
        if self.path not in ("/release.json", "/myFoam.exe"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    if os.name != "nt":
        print("skip: Windows only")
        return 0
    tmp = tempfile.mkdtemp(prefix="mf-launch-")
    procs = []
    mock = None
    try:
        exe_built = build(tmp)
        rel = os.path.join(tmp, "myFoam-test")
        rt = os.path.join(rel, "runtime")
        fake_runtime(rt)
        exe = os.path.join(rel, "myFoam.exe")
        shutil.copy2(exe_built, exe)
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        env = dict(os.environ, MYFOAM_LAUNCHER_DATA=os.path.join(tmp, "ldata"), USERPROFILE=home, HOME=home,
                   MYFOAM_UPDATE_URL=f"http://127.0.0.1:{MOCK_PORT}/release.json")
        for k in ("MYFOAM_EXE", "MYFOAM_LAUNCHER_PID", "MYFOAM_RUNTIME", "MYFOAM_OPENFOAM"):
            env.pop(k, None)
        stamp = os.path.join(rt, ".overlay-version")
        runsh = os.path.join(rt, "tools", "myfoam-run.sh")
        repo_runsh = read(os.path.join(ROOT, "tools", "native", "myfoam-run.sh"))

        # ---- --plan: dry run reports the overlay, changes nothing
        rc = run_exe(exe, ["--plan", os.path.join(tmp, "plan.txt")], env)
        p = kv(os.path.join(tmp, "plan.txt"))
        ck("--plan: native runtime + overlay to apply", rc == 0 and p.get("decision") == "native"
           and p.get("overlay", "").startswith("apply") and "tools/myfoam-run.sh" in p.get("overlayChanged", ""), p)
        ck("--plan: changed nothing", read(runsh) == b"old run script" and not os.path.exists(stamp))

        # ---- --apply-overlay: files + fix-up + stamp; second run: current
        rep = os.path.join(tmp, "apply1.txt")
        rc = run_exe(exe, ["--apply-overlay", rt, rep], env)
        a = kv(rep)
        ver = (open(stamp).read().split() + [""])[0] if os.path.exists(stamp) else ""
        ck("--apply-overlay: applied", rc == 0 and a.get("result") == "applied" and a.get("after", "").startswith("current"), a)
        ck("overlay: myfoam-run.sh = repo copy", read(runsh) == repo_runsh)
        ck("overlay: wmake rule = repo copy", read(os.path.join(rt, "openfoam", "OpenFOAM-v2606", "wmake", "rules", "win64Mingw", "c"))
           == read(os.path.join(ROOT, "tools", "native", "rules", "win64Mingw", "c")))
        ck("overlay: fix-up refilled the empty tutorial file", read(os.path.join(
            rt, "openfoam", "OpenFOAM-v2606", "tutorials", "heatTransfer", "demo", "constant", "topAir", "g")) == b"g-data")
        ck("overlay: stamp written", bool(ver), open(stamp).read().strip() if os.path.exists(stamp) else None)
        left = [os.path.join(r, f) for r, d, fs in os.walk(os.path.join(rt, "tools")) for f in fs if f.endswith(".mf-new")]
        ck("overlay: no temp files left", not left, left)
        ck("overlay: python\\ untouched (junction kept)", os.path.isjunction(os.path.join(rt, "python")))
        rc = run_exe(exe, ["--apply-overlay", rt, os.path.join(tmp, "apply2.txt")], env)
        ck("--apply-overlay again: current, nothing written", rc == 0 and kv(os.path.join(tmp, "apply2.txt")).get("result") == "current")

        # ---- a newer runtime is left alone
        write(stamp, "999.0.0 ffffffffffff\n")
        write(runsh, "newer runtime script")
        rc = run_exe(exe, ["--apply-overlay", rt, os.path.join(tmp, "apply3.txt")], env)
        ck("runtime newer than exe: untouched", rc == 0 and kv(os.path.join(tmp, "apply3.txt")).get("result") == "runtime-newer"
           and read(runsh) == b"newer runtime script")

        # ---- a locked file: failure is reported, the stamp stays old (retried at the next start)
        write(stamp, "1.0.0 000000000000\n")
        lock = subprocess.Popen(["powershell", "-NoProfile", "-Command",
                                 "$f=[IO.File]::Open('%s','Open','Read','None'); Start-Sleep 20; $f.Close()" % runsh.replace("'", "''")])
        time.sleep(2.5)
        rc = run_exe(exe, ["--apply-overlay", rt, os.path.join(tmp, "apply4.txt")], env)
        a4 = kv(os.path.join(tmp, "apply4.txt"))
        lock.kill()
        lock.wait()
        ck("locked file: failure reported, stamp not advanced", rc == 1 and a4.get("result") == "failed"
           and open(stamp).read().startswith("1.0.0"), a4.get("result"))

        # ---- cfMesh in the overlay (build_exe.ps1 -CfMesh): programs land in the OpenFOAM site bin
        write(stamp, "1.0.0 000000000000\n")
        site_bin = os.path.join(rt, "openfoam", "OpenFOAM-v2606", "site", "v2606", "platforms", "win64MingwDPInt32Opt", "bin")
        ck("plain exe: no cfMesh in the overlay", "site/" not in kv(os.path.join(tmp, "plan.txt")).get("overlayChanged", ""))
        cf = fake_cfmesh(os.path.join(tmp, "cfmesh"))
        exe_cf = build(tmp, cfmesh=cf, name="build-cf")
        rc = run_exe(exe_cf, ["--apply-overlay", rt, os.path.join(tmp, "apply-cf.txt")], env)
        ck("cfMesh overlay: applied", rc == 0 and kv(os.path.join(tmp, "apply-cf.txt")).get("result") == "applied",
           kv(os.path.join(tmp, "apply-cf.txt")) if os.path.exists(os.path.join(tmp, "apply-cf.txt")) else rc)
        ck("cfMesh overlay: programs in the site bin",
           os.path.isfile(os.path.join(site_bin, "cartesianMesh.exe")) and read(os.path.join(site_bin, "cartesianMesh.exe")) == b"fake cartesianMesh"
           and read(os.path.join(site_bin, "libmeshLibrary.dll")) == b"fake dll")
        ck("cfMesh overlay: manifest + doc in site/v2606/cfmesh", os.path.isfile(os.path.join(
            rt, "openfoam", "OpenFOAM-v2606", "site", "v2606", "cfmesh", "cfmesh-manifest.txt")) and os.path.isfile(os.path.join(
            rt, "openfoam", "OpenFOAM-v2606", "site", "v2606", "cfmesh", "KAYNAK.txt")))
        ck("cfMesh overlay: source zip not in the runtime",
           not any("cfmesh-src" in f for _, _, fs in os.walk(rt) for f in fs))
        os.remove(os.path.join(cf, "cfmesh-manifest.txt"))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "build_exe.ps1"),
                            "-Out", os.path.join(tmp, "bad", "myFoam.exe"), "-Obj", os.path.join(tmp, "bad", "obj"), "-CfMesh", cf],
                           capture_output=True, text=True, errors="replace")
        ck("-CfMesh without a manifest: refused", r.returncode != 0 and "cfmesh-manifest.txt" in r.stdout + r.stderr,
           (r.stdout + r.stderr).strip().splitlines()[-2:])

        # ---- selftest: start applies the overlay, removes old exes, starts the server from the embedded app
        write(os.path.join(rel, "myFoam.old.exe"), "junk")
        write(os.path.join(rel, "myFoam.update.tmp"), "junk")
        rc = run_exe(exe, ["--selftest", os.path.join(tmp, "st.txt"), "--port", str(PORT)], env)
        st = open(os.path.join(tmp, "st.txt"), encoding="utf-8", errors="replace").read() if os.path.exists(os.path.join(tmp, "st.txt")) else ""
        ck("--selftest: OK", st.startswith("OK mode=native"), st[:300])
        ck("start: overlay applied", open(stamp).read().split()[0] == ver and read(runsh) == repo_runsh)
        ck("start: old exe + half download removed", sorted(os.listdir(rel)) == ["myFoam.exe", "runtime"], sorted(os.listdir(rel)))

        # ---- start with a current stamp: files are not hashed, nothing is rewritten
        write(runsh, "edited by hand")
        rc = run_exe(exe, ["--selftest", os.path.join(tmp, "st2.txt"), "--port", str(PORT)], env)
        log = open(os.path.join(tmp, "ldata", "server.log"), encoding="utf-8", errors="replace").read()
        line = next((l for l in log.splitlines() if "çalışma ortamı katmanı:" in l), "")
        ck("start, stamp current: decision current, files not compared",
           line.split("katmanı: ", 1)[-1].startswith("current") and "changed=-" in line, line)
        ck("start, stamp current: nothing rewritten", read(runsh) == b"edited by hand")
        write(runsh, repo_runsh)

        # ---- start with a current stamp but an overlay file gone (a virus scanner may remove a program after the
        # stamp was written): the overlay is applied again and the file is back
        rule_c = os.path.join(rt, "openfoam", "OpenFOAM-v2606", "wmake", "rules", "win64Mingw", "c")
        os.remove(rule_c)
        rc = run_exe(exe, ["--selftest", os.path.join(tmp, "st3.txt"), "--port", str(PORT)], env)
        log = open(os.path.join(tmp, "ldata", "server.log"), encoding="utf-8", errors="replace").read()
        line = [l for l in log.splitlines() if "çalışma ortamı katmanı:" in l][-1:] or [""]
        ck("start, stamp current, file missing: applied again",
           line[0].split("katmanı: ", 1)[-1].startswith("apply") and "missing: 1" in line[0], line[0])
        ck("start, stamp current, file missing: file back", os.path.isfile(rule_c)
           and read(rule_c) == read(os.path.join(ROOT, "tools", "native", "rules", "win64Mingw", "c")))

        # ---- end to end: check -> install (SHA-256) -> restart by the launcher -> old exe removed
        Mock.asset = read(exe_built)
        Mock.release = {"tag_name": "v99.0.0", "name": "myFoam 99", "body": "test", "html_url": "https://example.invalid/r",
                        "assets": [{"name": "myFoam.exe", "size": len(Mock.asset),
                                    "digest": "sha256:" + hashlib.sha256(Mock.asset).hexdigest(),
                                    "browser_download_url": f"http://127.0.0.1:{MOCK_PORT}/myFoam.exe"}]}
        mock = http.server.ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), Mock)
        threading.Thread(target=mock.serve_forever, daemon=True).start()
        launcher = subprocess.Popen([exe, "--window", "none", "--port", str(PORT)], env=env)
        procs.append(launcher.pid)
        s = server_up()
        ck("launcher: server up", s is not None)
        if s is not None:
            ck("status: exe mode, restart available", s["mode"] == "exe" and s["canInstall"] and s["canRestart"]
               and os.path.normcase(s["exe"]) == os.path.normcase(exe) and s.get("overlay"), s)
            st_, r = call("POST", "/api/update/check")
            ck("check: v99 offered", st_ == 200 and r["newer"] and r["assetProblem"] is None, r.get("assetProblem"))
            st_, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
            ck("install: swapped", st_ == 200 and os.path.exists(os.path.join(rel, "myFoam.old.exe"))
               and read(exe) == Mock.asset, r)
            st_, r = call("POST", "/api/update/restart")
            ck("restart accepted", st_ == 200, r)
            time.sleep(3)
            t0 = time.time()
            new = []
            while time.time() - t0 < 60:
                new = [x for x in pids_of(exe) if x != launcher.pid]
                if launcher.poll() is not None and new:
                    break
                time.sleep(0.5)
            procs += new
            ck("old launcher quit, new one started", launcher.poll() is not None and len(new) == 1, (launcher.poll(), new))
            s2 = server_up()
            ck("new server up on the same port", s2 is not None and s2.get("canRestart"))
            t0 = time.time()
            while time.time() - t0 < 15 and os.path.exists(os.path.join(rel, "myFoam.old.exe")):
                time.sleep(0.5)
            ck("new launcher deleted myFoam.old.exe", not os.path.exists(os.path.join(rel, "myFoam.old.exe")),
               sorted(os.listdir(rel)))
            log = open(os.path.join(tmp, "ldata", "server.log"), encoding="utf-8", errors="replace").read()
            ck("launcher log mentions the old exe removal", "eski sürüm silindi" in log)
    finally:
        for pid in procs:
            kill_tree(pid)
        if mock:
            mock.shutdown()
        time.sleep(1)
        remove_tree(tmp)
    print("FAILS:", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
