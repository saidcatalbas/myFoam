"""Same-OS-user check (server/peercheck.py), frame/nosniff headers, name validation and export scrubbing.

  python tests/test_security_peer.py            (starts its own server on MYFOAM_TEST_PORT or 8697)
"""
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

import peercheck  # noqa: E402
import privacy  # noqa: E402

FAIL = []


def ok(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


# ---- 1. peercheck maps a loopback connection to this process / user
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(1)
sport = srv.getsockname()[1]
cli = socket.create_connection(("127.0.0.1", sport))
conn, addr = srv.accept()
good, why = peercheck.check(addr, sport)
ok(good, f"own connection accepted ({why or 'same user'})")
if peercheck.WINDOWS:
    ok(peercheck.owner_pid(addr[1], sport) == os.getpid(), "owner PID of the client socket is this process")
    ok(bool(peercheck.my_user()) and peercheck.my_user().startswith("S-1-"), "own SID readable")
    # a different user must be refused
    real = peercheck.user_of_pid
    peercheck.user_of_pid = lambda pid: "S-1-5-21-0-0-0-9999"
    pid_real = peercheck.owner_pid
    peercheck.owner_pid = lambda a, b: 4242          # pretend another process owns it
    bad, why = peercheck.check(addr, sport)
    ok(not bad, f"other user's connection refused ({why})")
    peercheck.user_of_pid, peercheck.owner_pid = real, pid_real
    # unknown owner on Windows: refused (fail closed)
    peercheck.owner_pid = lambda a, b: None
    bad, why = peercheck.check(addr, sport)
    ok(not bad, f"unknown owner refused ({why})")
    peercheck.owner_pid = pid_real
cli.close()
conn.close()
srv.close()

# ---- 2. privacy scrubbing
home = os.path.expanduser("~")
fw = home.replace("\\", "/")
txt = f"Case   : {fw}/myFoam/cases/x\nHost   : {socket.gethostname()}\npath {home}\\a\\b\n"
clean = privacy.scrub_text(txt)
ok(fw not in clean and home not in clean, "home folder removed from text")
ok("Host   : <host>" in clean, "host name removed from the OpenFOAM banner")
ok(privacy.scrub_bytes(b"\x00\x01binary" + fw.encode()) == b"\x00\x01binary" + fw.encode(), "binary data untouched")

# ---- 3. server: headers, name validation, zip export scrubbing
port = int(os.environ.get("MYFOAM_TEST_PORT", "8697"))
env = dict(os.environ)
p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "server", "app.py"), "--port", str(port)],
                     env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
HDR = {"Host": f"localhost:{port}"}


def req(path, data=None, method=None):
    r = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                               headers={**HDR, "Content-Type": "application/json"}, method=method)
    return urllib.request.urlopen(r, timeout=60)


try:
    for _ in range(60):
        try:
            req("/api/env")
            break
        except Exception:
            time.sleep(0.5)
    r = req("/")
    ok(r.headers.get("X-Frame-Options") == "SAMEORIGIN", "X-Frame-Options: SAMEORIGIN")
    ok("frame-ancestors 'self'" in (r.headers.get("Content-Security-Policy") or ""), "CSP frame-ancestors 'self'")
    ok(r.headers.get("X-Content-Type-Options") == "nosniff", "X-Content-Type-Options: nosniff")
    # a case with a log that names the home folder
    root = json.load(req("/api/env")).get("settings", {}).get("cases_root") or os.path.join(home, "myFoam", "cases")
    cr = json.load(req("/api/cases/create", {"name": "secpeer", "solver": "icoFoam", "simType": "laminar"}))
    case = cr["path"]
    with open(os.path.join(case, "log.icoFoam"), "w", encoding="utf-8") as f:
        f.write(f"Case   : {case.replace(os.sep, '/')}\nHost   : {socket.gethostname()}\n")
    try:
        req("/api/zones/op", {"case": case, "op": "delete", "kind": "sets", "name": "../../evil"})
        ok(False, "path-like set name refused")
    except urllib.error.HTTPError as e:
        ok(e.code == 400, f"path-like set name refused (HTTP {e.code})")
    try:
        req("/api/cases/create", {"name": "tut", "mode": "tutorial", "tutorial": "../../.."})
        ok(False, "tutorial outside the tutorials folder refused")
    except urllib.error.HTTPError as e:
        ok(e.code == 400, f"tutorial outside the tutorials folder refused (HTTP {e.code})")
    z = req(f"/api/zip?case={urllib.request.quote(case)}&what=all").read()
    with zipfile.ZipFile(io.BytesIO(z)) as zf:
        log = [n for n in zf.namelist() if n.endswith("log.icoFoam")]
        body = zf.read(log[0]).decode() if log else ""
    ok(bool(log) and fw not in body and home not in body and "<host>" in body, "zip export: log scrubbed")
    req("/api/cases/delete", {"case": case}) if True else None
finally:
    p.terminate()
    try:
        p.wait(10)
    except Exception:
        p.kill()

print("\nBAŞARISIZ: " + ", ".join(FAIL) if FAIL else "\nHepsi geçti")
sys.exit(1 if FAIL else 0)
