"""Security regression test: cross-site requests, DNS rebinding, symlinks out of a case, forged job files,
non-loopback bind. Starts its own server (port MYFOAM_TEST_PORT, default 8798).

    python3 tests/test_security.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8798)
BASE = f"http://127.0.0.1:{PORT}"
fails = 0


def ck(name, ok, info=""):
    global fails
    print(("ok  " if ok else "FAIL"), name, info)
    if not ok:
        fails += 1


def status(method, path, headers=None, body=None):
    data = body.encode() if isinstance(body, str) else body
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            resp.read()
            return resp.status
    except urllib.error.HTTPError as e:
        e.read()
        return e.code


def unit_tests():
    import cases as CS
    import jobs as JM
    root = tempfile.mkdtemp(prefix="mf-sec-")
    try:
        case = os.path.join(root, "case")
        os.makedirs(os.path.join(case, "system"))
        outside = os.path.join(root, "secret.txt")
        with open(outside, "w") as f:
            f.write("secret")
        ck("safe_join: plain file inside", CS.safe_join(case, "system/controlDict").endswith("controlDict"))
        for bad in ("../secret.txt", "..\\secret.txt", "system/../../secret.txt"):
            try:
                CS.safe_join(case, bad)
                ck(f"safe_join rejects {bad}", False)
            except PermissionError:
                ck(f"safe_join rejects {bad}", True)
        link = os.path.join(case, "system", "notes")
        try:
            os.symlink(outside, link)
            have_link = True
        except (OSError, NotImplementedError):
            have_link = False   # Windows without developer mode: no symlinks for normal users
        if have_link:
            try:
                CS.safe_join(case, "system/notes")
                ck("safe_join rejects a symlink leading out of the case", False)
            except PermissionError:
                ck("safe_join rejects a symlink leading out of the case", True)
        else:
            print("skip symlink checks (this account cannot create symlinks)")
        # forged job file: a live pid without the matching creation time must not be re-attached
        os.makedirs(os.path.join(case, "logs"))
        spec = {"app": "simpleFoam"}
        with open(os.path.join(case, JM.JOB_FILE), "w") as f:
            json.dump({"id": "jx", "title": "forged", "status": "running", "hostPid": 1, "pid": os.getpid(),
                       "steps": [{"spec": spec, "status": "running"}]}, f)
        jm = JM.JobManager(None)
        if jm is not None:
            jm.recover(case)
            jobs = [j for j in jm.jobs.values() if os.path.normcase(j.case) == os.path.normcase(case)]
            ck("forged job file is not re-attached as running", bool(jobs) and all(j.status != "running" and not j.pid for j in jobs),
               str([(j.status, j.pid) for j in jobs]))
        ck("proc_start_time of this process", JM.proc_start_time(os.getpid()) is not None)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    unit_tests()
    # --host other than loopback is refused
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT), "--host", "0.0.0.0"],
                       capture_output=True, text=True, timeout=60)
    ck("--host 0.0.0.0 refused", r.returncode != 0, (r.stderr or r.stdout).strip()[-120:])

    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            try:
                if status("GET", "/api/env") == 200:
                    break
            except (urllib.error.URLError, ConnectionError, OSError):
                pass   # still starting
            time.sleep(0.3)
        P = "/api/calc/turbulence"
        D = json.dumps({"U": 10, "I": 0.05, "L": 0.1})
        J = {"Content-Type": "application/json"}
        own = f"http://127.0.0.1:{PORT}"
        cases = [
            ("CSRF: Origin null (sandboxed iframe / file://)", {"Origin": "null", "Sec-Fetch-Site": "cross-site", "Content-Type": "text/plain;x=json"}, 403),
            ("CSRF: other localhost port", {"Origin": "http://localhost:3000", **J}, 403),
            ("CSRF: right origin, no X-myFoam (form / no-cors)", {"Origin": own, "Sec-Fetch-Site": "same-origin", "Content-Type": "text/plain"}, 403),
            ("CSRF: Sec-Fetch-Site same-site", {"Sec-Fetch-Site": "same-site", "X-myFoam": "1", **J}, 403),
            ("DNS rebinding: Host evil.com", {"Host": f"evil.com:{PORT}", **J}, 403),
            ("UI request (same origin + X-myFoam)", {"Origin": own, "Sec-Fetch-Site": "same-origin", "X-myFoam": "1", **J}, 200),
            ("local tool without browser headers", J, 200),
        ]
        for name, h, want in cases:
            got = status("POST", P, h, D)
            ck(name, got == want, f"HTTP {got}")
        ck("GET /api/env (launcher health check)", status("GET", "/api/env") == 200)
        ck("GET cross-site refused", status("GET", "/api/env", {"Sec-Fetch-Site": "cross-site"}) == 403)
        ck("static UI still served", status("GET", "/") == 200)
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
    print("FAILED" if fails else "OK")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
