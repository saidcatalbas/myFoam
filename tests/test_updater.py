"""Opt-in update check and one-file self-update (server/updater.py, server/ext_update.py).

Never touches the internet: a local mock release server (127.0.0.1) serves a fake release JSON and fake
myFoam.exe assets with correct / wrong / missing SHA-256 digests. Starts its own myFoam servers
(port MYFOAM_TEST_PORT, default 8689; the mock uses the next port).

    python3 tests/test_updater.py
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
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)
import updater as U  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8689)
MOCK_PORT = PORT + 1
fails = 0


def ck(name, ok, info=""):
    global fails
    print(("ok  " if ok else "FAIL"), name, info)
    if not ok:
        fails += 1


# ---------------------------------------------------------------------------
# mock release server
# ---------------------------------------------------------------------------
OLD_EXE = b"MZ" + b"old launcher " * 100
NEW_EXE = b"MZ" + os.urandom(150000)
NOT_EXE = b"PK" + os.urandom(1000)
FILES = {"/asset/new": NEW_EXE, "/asset/notexe": NOT_EXE}
STATE = {"release": None, "hits": 0}


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        STATE["hits"] += 1
        if self.headers.get("User-Agent") != U.USER_AGENT:
            self.send_error(400, "no user agent")
            return
        if self.path == "/release.json":
            body = json.dumps(STATE["release"]).encode()
            ctype = "application/json"
        elif self.path == "/redirect-http":
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/myFoam.exe")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif self.path in FILES:
            body = FILES[self.path]
            ctype = "application/octet-stream"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def mock_url(p):
    return f"http://127.0.0.1:{MOCK_PORT}{p}"


def release(tag="v99.0.0", data=NEW_EXE, digest="good", size=None, path="/asset/new", notes="Yenilikler:\n- daha hızlı",
            name="myFoam.exe"):
    d = {"good": "sha256:" + hashlib.sha256(data).hexdigest(), "bad": "sha256:" + "0" * 64, "none": None}[digest]
    asset = {"name": name, "size": len(data) if size is None else size, "browser_download_url": mock_url(path)}
    if d:
        asset["digest"] = d
    return {"tag_name": tag, "name": f"myFoam {tag}", "body": notes, "html_url": "https://example.invalid/rel",
            "published_at": "2026-12-01T00:00:00Z", "assets": [{"name": "myFoam-x-windows.zip", "size": 1}, asset]}


# ---------------------------------------------------------------------------
# unit tests (no server)
# ---------------------------------------------------------------------------
def unit_tests(tmp):
    pv = U.parse_version
    ck("parse v1.8.0", pv("v1.8.0") == ((1, 8, 0, 0), ""))
    ck("parse 1.9.0-rc1", pv("1.9.0-rc1") == ((1, 9, 0, 0), "rc1"))
    ck("parse garbage", pv("latest") is None and pv("") is None)
    ck("newer 1.8.1 > 1.8.0", U.is_newer("v1.8.1", "1.8.0"))
    ck("newer 1.10.0 > 1.9.0", U.is_newer("1.10.0", "1.9.0"))
    ck("not newer: equal", not U.is_newer("v1.8.0", "1.8.0") and not U.is_newer("1.8", "1.8.0.0"))
    ck("not newer: older", not U.is_newer("1.7.0", "1.8.0"))
    ck("release beats its rc", U.is_newer("1.9.0", "1.9.0-rc2") and not U.is_newer("1.9.0-rc2", "1.9.0"))
    ck("digest parse", U.parse_digest("sha256:" + "A" * 64) == "a" * 64 and U.parse_digest("sha1:abc") is None
       and U.parse_digest(None) is None and U.parse_digest("sha256:" + "a" * 63) is None)
    for good in ("https://api.github.com/x", "http://127.0.0.1:1/x", "http://localhost/x"):
        ck(f"check_url accepts {good}", U.check_url(good) == good)
    for bad in ("http://example.com/x", "file:///etc/passwd", "ftp://a/b", "javascript:alert(1)", ""):
        try:
            U.check_url(bad)
            ck(f"check_url rejects {bad!r}", False)
        except U.UpdateError:
            ck(f"check_url rejects {bad!r}", True)
    s = U.summarize(release(), "1.8.0")
    ck("summarize: newer + installable", s["newer"] and s["assetProblem"] is None and s["asset"]["sha256"], s["assetProblem"])
    s = U.summarize(release(digest="none"), "1.8.0")
    ck("summarize: no digest -> no install", s["assetProblem"] and "SHA-256" in s["assetProblem"])
    s = U.summarize(release(notes="Yeni OpenFOAM " + U.FULL_PACKAGE_MARK), "1.8.0")
    ck("summarize: full-package marker", s["fullPackage"] and s["assetProblem"] and U.FULL_PACKAGE_MARK not in s["notes"])
    s = U.summarize(release(name="other.exe"), "1.8.0")
    ck("summarize: no myFoam.exe asset", s["asset"] is None and s["assetProblem"])
    r = release()
    r["html_url"] = "javascript:alert(1)"
    ck("summarize: page link must be https", U.summarize(r, "1.8.0")["page"] is None)
    # install(): swap and roll back
    d = os.path.join(tmp, "unit")
    os.makedirs(d)
    exe = os.path.join(d, "myFoam.exe")
    with open(exe, "wb") as f:
        f.write(OLD_EXE)
    try:
        U.install(os.path.join(d, "missing.tmp"), exe)
        ck("install: missing new file raises", False)
    except U.UpdateError:
        ck("install: missing new file raises + rolls back", open(exe, "rb").read() == OLD_EXE
           and not os.path.exists(os.path.join(d, "myFoam.old.exe")))
    # where the server runs from
    app = os.path.join(tmp, "devtree")
    os.makedirs(os.path.join(app, "server"))
    fake = os.path.join(app, "myFoam.exe")
    with open(fake, "wb") as f:
        f.write(OLD_EXE)
    saved = {k: os.environ.get(k) for k in ("MYFOAM_EXE", "MYFOAM_LAUNCHER_PID")}
    try:
        os.environ["MYFOAM_EXE"] = fake
        ck("mode dev (server next to the exe)", U.self_update_info(os.path.join(app, "server"))["mode"] == "dev")
        i = U.self_update_info(os.path.join(tmp, "elsewhere", "server"))
        ck("mode exe", i["mode"] == "exe" and i["canInstall"] and not i["canRestart"], i)
        os.environ.pop("MYFOAM_EXE")
        ck("mode source", U.self_update_info(SERVER)["mode"] == "source")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------
def call(method, path, body=None, headers=None, port=PORT):
    data = json.dumps(body or {}).encode() if method == "POST" else None
    hd = {"X-myFoam": "1", "Content-Type": "application/json", **(headers or {})}
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=hd)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except ValueError:
            return e.code, {}


def start_server(port, env_extra, drop=()):
    env = dict(os.environ)
    for k in ("MYFOAM_EXE", "MYFOAM_LAUNCHER_PID", "MYFOAM_UPDATE_URL", "MYFOAM_RUNTIME") + tuple(drop):
        env.pop(k, None)
    env.update(env_extra)
    p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(SERVER, "app.py"), "--port", str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    for _ in range(150):
        if p.poll() is not None:
            raise RuntimeError("server exited: " + p.stdout.read().decode(errors="replace")[-2000:])
        try:
            st, _ = call("GET", "/api/update/status", port=port)
            if st == 200:
                return p
        except Exception:  # noqa
            pass
        time.sleep(0.2)
    p.kill()
    raise RuntimeError("server did not start")


def stop(p):
    if p.poll() is None:
        p.kill()
    try:
        p.wait(10)
    except Exception:  # noqa
        pass


def api_tests(tmp):
    bindir = os.path.join(tmp, "myFoam-1.8.0")
    os.makedirs(bindir)
    exe = os.path.join(bindir, "myFoam.exe")
    with open(exe, "wb") as f:
        f.write(OLD_EXE)
    rt = os.path.join(tmp, "runtime")
    os.makedirs(rt)
    with open(os.path.join(rt, ".overlay-version"), "w") as f:
        f.write("1.8.0 abcdef012345\n")

    def unchanged(label):
        left = sorted(os.listdir(bindir))
        ck(f"{label}: exe unchanged, nothing left over", open(exe, "rb").read() == OLD_EXE and left == ["myFoam.exe"], left)

    srv = start_server(PORT, {"MYFOAM_EXE": exe, "MYFOAM_UPDATE_URL": mock_url("/release.json"), "MYFOAM_RUNTIME": rt})
    try:
        hits = STATE["hits"]
        st, s = call("GET", "/api/update/status")
        cur = s.get("current")
        ck("status: exe mode, installable, no restart without launcher", st == 200 and s["mode"] == "exe" and s["canInstall"]
           and not s["canRestart"] and s["automatic"] is False, s)
        ck("status: overlay version shown", s.get("overlay") == "1.8.0 abcdef012345", s.get("overlay"))
        ck("status/startup made no network request", STATE["hits"] == hits)

        # CSRF: a cross-site page can't trigger the network check or the install
        st, _ = call("POST", "/api/update/check", headers={"Origin": "http://evil.example", "X-myFoam": ""})
        ck("cross-site check refused", st == 403)
        st, _ = call("POST", "/api/update/install", headers={"Origin": f"http://localhost:{PORT}", "X-myFoam": ""})
        ck("install without X-myFoam header refused", st == 403)

        STATE["release"] = release()
        st, r = call("POST", "/api/update/check")
        ck("check: newer release found", st == 200 and r["newer"] and r["latest"] == "99.0.0" and r["canInstall"]
           and r["assetProblem"] is None and "daha hızlı" in r["notes"], r)

        STATE["release"] = release(tag=cur)
        st, r = call("POST", "/api/update/check")
        ck("check: same version -> up to date", st == 200 and not r["newer"], r.get("latest"))
        st, r = call("POST", "/api/update/install", {})
        ck("install refused when up to date", st == 409, r.get("error"))
        unchanged("up to date")

        STATE["release"] = release(digest="bad")
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("wrong SHA-256 -> refused", st == 502 and "SHA-256" in r.get("error", ""), r.get("error"))
        unchanged("wrong digest")

        STATE["release"] = release(digest="none")
        st, r = call("POST", "/api/update/check")
        ck("missing digest: check shows why", st == 200 and r["assetProblem"], r.get("assetProblem"))
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("missing digest -> refused (fail closed)", st == 409, r.get("error"))
        unchanged("missing digest")

        STATE["release"] = release(size=len(NEW_EXE) + 10)
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("size mismatch -> refused", st == 502 and "boyut" in r.get("error", ""), r.get("error"))
        unchanged("size mismatch")

        STATE["release"] = release(size=len(NEW_EXE) - 10)
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("bigger than announced -> refused", st == 502, r.get("error"))
        unchanged("too big")

        STATE["release"] = release(data=NOT_EXE, path="/asset/notexe")
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("not a Windows program -> refused", st == 502 and "Windows" in r.get("error", ""), r.get("error"))
        unchanged("not exe")

        STATE["release"] = release(path="/redirect-http")
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("redirect to plain http -> refused", st == 502 and "kabul edilmedi" in r.get("error", ""), r.get("error"))
        unchanged("redirect")

        STATE["release"] = release()
        st, r = call("POST", "/api/update/install", {"tag": "v98.0.0"})
        ck("release changed since the check -> refused", st == 409, r.get("error"))
        unchanged("tag changed")

        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        old = os.path.join(bindir, "myFoam.old.exe")
        ck("install: ok", st == 200 and r.get("ok") and r.get("installed") == "99.0.0", r)
        ck("install: new exe in place, old kept as myFoam.old.exe",
           open(exe, "rb").read() == NEW_EXE and open(old, "rb").read() == OLD_EXE
           and sorted(os.listdir(bindir)) == ["myFoam.exe", "myFoam.old.exe"], sorted(os.listdir(bindir)))

        st, r = call("POST", "/api/update/restart")
        ck("restart refused without the launcher", st == 409 and srv.poll() is None, r.get("error"))
    finally:
        stop(srv)

    # source mode: no exe -> check only, never install
    srv = start_server(PORT, {"MYFOAM_UPDATE_URL": mock_url("/release.json")})
    try:
        st, s = call("GET", "/api/update/status")
        ck("source mode: status", st == 200 and s["mode"] == "source" and not s["canInstall"], s.get("mode"))
        st, r = call("POST", "/api/update/check")
        ck("source mode: check works", st == 200 and r["newer"] and not r["canInstall"])
        st, r = call("POST", "/api/update/install", {"tag": "v99.0.0"})
        ck("source mode: install refused", st == 409, r.get("error"))
    finally:
        stop(srv)

    # launcher-managed server: restart = exit with the restart code
    srv = start_server(PORT, {"MYFOAM_EXE": exe, "MYFOAM_LAUNCHER_PID": str(os.getpid())})
    try:
        st, r = call("POST", "/api/update/restart")
        ck("restart accepted", st == 200 and r.get("restarting"), r)
        try:
            rc = srv.wait(15)
        except subprocess.TimeoutExpired:
            rc = None
        ck("server exits with the restart code", rc == U.RESTART_EXIT_CODE, rc)
    finally:
        stop(srv)


def main():
    tmp = tempfile.mkdtemp(prefix="mf-upd-")
    mock = http.server.ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), Mock)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    try:
        unit_tests(tmp)
        api_tests(tmp)
    finally:
        mock.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILS:", fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
