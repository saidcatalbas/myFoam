"""Remote runs over SSH / SLURM / PBS (server/remote.py, server/ext_remote.py).

  unit         profile validation, ssh command assembly, quoting, run/batch/status/cancel script generation (+ `bash -n`
               syntax check), marker parsing, submit parsing, state combination, upload file selection, tar round trip,
               safe extraction (absolute names, '..', links, junctions), profile storage
  integration  WSL (Ubuntu-24.04 with OpenFOAM v2606) plays the remote machine through the profile's transport prefix
               (`wsl.exe -d Ubuntu-24.04 -e bash -c`, which behaves like `ssh host CMD`). A cavity case is uploaded,
               meshed and solved remotely with scheduler "none" (serial) and with a fake SLURM (sbatch / squeue / sacct /
               scancel shell scripts on the profile's PATH, np=2: decomposePar → mpirun → reconstructPar), results are
               downloaded and read through the normal API; cancel is checked for both. Skipped automatically when WSL
               or its OpenFOAM is not available. Remote files live under /tmp/myfoam-remote-test/<run> only.
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8693 tests\\test_remote.py
               (append "--unit" to skip the WSL part)
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8693)
BASE = f"http://127.0.0.1:{PORT}/api/"
DISTRO = "Ubuntu-24.04"
WSL_PREFIX = ["wsl.exe", "-d", DISTRO, "-e", "bash", "-c"]
NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}

import foamenv  # noqa: E402
import remote as RM  # noqa: E402


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except RM.RemoteError as e:
        return e
    raise AssertionError(f"{fn.__name__}{a} should have raised RemoteError")


def bash_for_syntax():
    tools = os.environ.get("MYFOAM_TOOLS", "")
    b = os.path.join(tools, "usr", "bin", "bash.exe") if tools else ""
    if b and os.path.isfile(b):
        return [b, "-n"]
    if os.name != "nt" and shutil.which("bash"):
        return ["bash", "-n"]
    return None


def syntax_ok(script, bash):
    if not bash:
        return
    r = subprocess.run(bash, input=script.encode("utf-8"), capture_output=True, **NOWIN)
    assert r.returncode == 0, "bash -n:\n" + r.stderr.decode("utf-8", "replace") + "\n---\n" + script


def prof(**kw):
    p = {"name": "hpc", "host": "ali@hpc.example.org", "port": 2222, "identity": r"C:\keys\id_ed25519",
         "workdir": "~/runs", "scheduler": "none", "np": 1}
    p.update(kw)
    return RM.normalize_profile(p)


def tar_bytes(members):
    """members: list of (TarInfo kwargs, data bytes or None)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for kw, data in members:
            ti = tarfile.TarInfo(kw.pop("name"))
            for k, v in kw.items():
                setattr(ti, k, v)
            if data is not None:
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            else:
                tf.addfile(ti)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# unit tests
# ---------------------------------------------------------------------------
def unit_validation():
    p = prof()
    assert p["port"] == 2222 and p["workdir"] == "~/runs" and p["bashrc"] == RM.DEFAULT_BASHRC and p["mpirun"] == RM.DEFAULT_MPI
    for bad in ("-oProxyCommand=calc", "a b@host", "ali@host;id", "ali@$(id)", "", "ali@-x"):
        raises(prof, host=bad)
    for bad in ("runs", "~/a b", "/tmp/../etc", "~/x;rm", "/tmp/$(id)", "~/'q'", "/tmp/`id`", "~user/x", "/tmp/a\nb"):
        raises(prof, workdir=bad)
    raises(prof, bashrc="/opt/of/etc/bashrc;id")
    assert prof(bashrc="")["bashrc"] == ""
    raises(prof, scheduler="lsf")
    raises(prof, batch={"partition": "debug;id"})
    raises(prof, batch={"time": "2 hours"})
    assert prof(batch={"time": "1-02:00:00", "nodes": "2", "partition": "short", "account": "proj-1"})["batch"]["nodes"] == 2
    raises(prof, mpirun="mpirun -np {np}; rm -rf ~")
    raises(prof, mpirun="mpirun $(id)")
    raises(prof, prelude="module load x\n" + RM.HEREDOC + "\necho pwned")
    raises(prof, name="../x")
    raises(prof, identity="-oProxyCommand=x")
    raises(prof, np=0)
    assert prof(prelude="module load openfoam\r\nexport A=1\r\n")["prelude"] == "module load openfoam\nexport A=1"
    # transport written on one line: Windows paths keep their backslashes, "quotes" group
    assert RM.split_cmdline(r'"C:\Program Files\x\plink.exe" -batch host') == [r"C:\Program Files\x\plink.exe", "-batch", "host"]
    t = prof(host="", transport="wsl.exe -d Ubuntu-24.04 -e bash -c")
    assert t["transport"] == WSL_PREFIX and RM.transport_argv(t) == WSL_PREFIX
    raises(prof, host="", transport=[])
    print("validation ok")


def unit_ssh_and_quoting():
    p = prof(acceptNewHostKey=False)
    a = RM.ssh_argv(p, "ssh.exe")
    assert a[0] == "ssh.exe" and a[-2:] == ["--", "ali@hpc.example.org"], a
    s = " ".join(a)
    assert "BatchMode=yes" in s and "ConnectTimeout=15" in s and "-p 2222" in s and "IdentitiesOnly=yes" in s
    assert a[a.index("-i") + 1] == r"C:\keys\id_ed25519"
    assert "StrictHostKeyChecking" not in s
    assert "StrictHostKeyChecking=accept-new" in " ".join(RM.ssh_argv(prof(acceptNewHostKey=True), "ssh"))
    assert "-i" not in RM.ssh_argv(prof(identity=""), "ssh")
    if os.name == "nt" and RM.ssh_exe():
        assert RM.transport_argv(p)[0].lower().endswith("ssh.exe")
    assert RM.rq("~") == '"$HOME"' and RM.rq("~/runs/cav") == '"$HOME"/runs/cav' and RM.rq("/tmp/x") == "/tmp/x"
    assert RM.rjoin("~/runs", "cav") == "~/runs/cav" and RM.rjoin("/", "x") == "/x"
    assert RM.safe_name("Ahmed gövde (2)") == "Ahmed_g_vde_2" and RM.safe_name("..") == "case"
    w = RM.wrap("echo hi")
    assert w.startswith("{\n") and w.endswith("} < /dev/null\n")
    # job ids that would break out of the quoting are refused before any script is built
    for jid in ("1; rm -rf ~", "$(id)", "", "-1"):
        raises(RM.status_script, p, {"remoteDir": "~/runs/c", "jobId": jid, "scheduler": "slurm", "solver": "icoFoam"})
    # a tampered record (remote dir from <case>/.myfoam/remote.json) is validated again before use
    for bad in ("~/runs/../../etc", "/tmp/x; rm -rf ~", "", "relative/dir"):
        rec = {"remoteDir": bad, "jobId": "12", "scheduler": "slurm", "solver": "icoFoam"}
        raises(RM.status_script, p, rec, 0)
        raises(RM.cancel_script, p, rec)
    print("ssh / quoting ok")


def unit_scripts(bash):
    p = prof(prelude="module load openfoam/2606\nexport FOO=1")
    s = RM.build_run_script(p, "~/runs/cav", "icoFoam", 1, [("blockMesh", ["blockMesh"])], name="cavity")
    assert "#SBATCH" not in s and "#PBS" not in s
    assert 'cd "$HOME"/runs/cav || exit 1' in s and "mf_run blockMesh blockMesh" in s and "mf_run icoFoam icoFoam" in s
    assert "decomposePar" not in s and "module load openfoam/2606" in s and f". {RM.DEFAULT_BASHRC}" in s
    assert s.index("module load") < s.index(f". {RM.DEFAULT_BASHRC}"), "prelude before the OpenFOAM bashrc"
    syntax_ok(s, bash)
    ps = prof(scheduler="slurm", np=4, batch={"partition": "short", "time": "02:00:00", "account": "p1", "nodes": 2,
                                              "extra": "--mem=4G\n#SBATCH --exclusive"})
    s = RM.build_run_script(ps, "/scratch/me/cav", "simpleFoam", 4, name="Ahmed gövde")
    for want in ("#SBATCH --job-name=Ahmed_g_vde", "#SBATCH --output=logs/myfoam-run.log", "#SBATCH --ntasks=4",
                 "#SBATCH --nodes=2", "#SBATCH --partition=short", "#SBATCH --time=02:00:00", "#SBATCH --account=p1",
                 "#SBATCH --mem=4G", "#SBATCH --exclusive", "mf_run decomposePar decomposePar -force",
                 "mf_run simpleFoam mpirun -np 4 simpleFoam -parallel", "mf_run reconstructPar reconstructPar"):
        assert want in s, (want, s)
    assert s.index("#SBATCH --exclusive") < s.index("cd /scratch"), "directives must precede commands"
    syntax_ok(s, bash)
    pp = prof(scheduler="pbs", np=6, mpirun="mpirun --oversubscribe -np {np}", batch={"partition": "workq", "time": "01:00:00", "nodes": 4})
    s = RM.build_run_script(pp, "~/r/c", "chtMultiRegionFoam", 6, all_regions=True, name="1cht-case-long-name")
    for want in ("#PBS -N mf1cht-case-lon", "#PBS -l nodes=4:ppn=2", "#PBS -l walltime=01:00:00", "#PBS -q workq",
                 "#PBS -j oe", "decomposePar -force -allRegions", "reconstructPar -allRegions",
                 "mpirun --oversubscribe -np 6 chtMultiRegionFoam -parallel"):
        assert want in s, (want, s)
    syntax_ok(s, bash)
    raises(RM.build_run_script, p, "~/r/c", "icoFoam;id", 1)
    # submit (heredoc carries the run script verbatim), status, cancel, prepare, listing, download, test scripts
    for sch in ("none", "slurm", "pbs"):
        q = prof(scheduler=sch, prelude="module load x")
        run = RM.build_run_script(q, "~/r/c", "icoFoam", 2)
        sub = RM.submit_script(q, "~/r/c", run)
        assert f"<<'{RM.HEREDOC}'" in sub and run.rstrip("\n") in sub
        assert ("sbatch" in sub) == (sch == "slurm") and ("qsub" in sub) == (sch == "pbs") and ("setsid" in sub) == (sch == "none")
        syntax_ok(RM.wrap(sub), bash)
        rec = {"remoteDir": "~/r/c", "jobId": "4242" if sch != "pbs" else "4242.pbs01", "scheduler": sch, "solver": "icoFoam"}
        st = RM.status_script(q, rec, 1234)
        assert "tail -c +1235 logs/log.icoFoam" in st and f"head -c {RM.CHUNK_MAX}" in st
        syntax_ok(RM.wrap(st), bash)
        syntax_ok(RM.wrap(RM.cancel_script(q, rec)), bash)
    syntax_ok(RM.wrap(RM.prepare_script("~/r/c", True)), bash)
    syntax_ok(RM.wrap(RM.listing_script("~/r/c")), bash)
    syntax_ok(RM.wrap(RM.download_script("~/r/c", ["0.5", "logs", "constant/polyMesh"])), bash)
    syntax_ok(RM.wrap(RM.test_script(p)), bash)
    raises(RM.download_script, "~/r/c", ["../../etc"])
    raises(RM.download_script, "~/r/c", ["a;b"])
    assert "rm -rf" in RM.prepare_script("~/r/c", True) and "rm -rf" not in RM.prepare_script("~/r/c", False)
    assert "owner" in RM.prepare_script("~/r/c", True), "a foreign non-empty folder must never be wiped"
    print("scripts ok" + ("" if bash else " (bash -n skipped: no bash)"))


def unit_parsing():
    out = (b"Welcome to the cluster!\n@@MF hello=1\nnoise @@MF x=2\n@@MF a=1\n@@MF a=2\n@@MF tail-begin\nline1\r\nline2\n"
           b"@@MF tail-end\n@@MF chunk-begin\nTime = 1\nUx part\n@@MF chunk-end\n@@MF last=ok\n")
    v, m, s = RM.parse_markers(out)
    assert v["hello"] == "1" and "x" not in v and m["a"] == ["1", "2"] and v["last"] == "ok"
    assert s["tail"] == b"line1\r\nline2" and s["chunk"] == b"Time = 1\nUx part"
    # chunk reconstruction is byte exact: data + echo newline + end marker
    for data in (b"", b"abc\n", b"abc\nde", b"a\n\nb\n"):
        _, _, s = RM.parse_markers(b"@@MF chunk-begin\n" + data + b"\n@@MF chunk-end\n")
        assert s["chunk"] == data, (data, s["chunk"])
    assert RM.parse_submit("slurm", {"submitrc": "0"}, {"out": ["sbatch: info", "Submitted batch job 98765"]}) == "98765"
    assert RM.parse_submit("pbs", {"submitrc": "0"}, {"out": ["1234.pbs-server.local"]}) == "1234.pbs-server.local"
    assert RM.parse_submit("none", {"jobid": "4321"}, {}) == "4321"
    raises(RM.parse_submit, "slurm", {"submitrc": "1"}, {"out": ["sbatch: error: invalid partition"]})
    raises(RM.parse_submit, "none", {"jobid": ""}, {})
    raises(RM.parse_submit, "slurm", {"error": "nodir"}, {})
    cs = RM.combine_state
    assert cs("none", "running 1 icoFoam", alive=True) == "running"
    assert cs("none", "running 1 icoFoam", alive=False) == "failed"
    assert cs("none", "done 2 - 0", alive=False) == "done" and cs("slurm", "failed 2 icoFoam 1", sched_state="") == "failed"
    assert cs("slurm", "", sched_state="PENDING") == "pending" and cs("slurm", "running 1 x", sched_state="RUNNING") == "running"
    assert cs("slurm", "running 1 x", acct="CANCELLED by 1000") == "cancelled" and cs("slurm", "running 1 x", acct="TIMEOUT") == "failed"
    assert cs("slurm", "", acct="") == "unknown" and cs("slurm", "cancelled 3 x 143", acct="") == "cancelled"
    assert cs("pbs", "", sched_state="Q") == "pending" and cs("pbs", "running 1 x", sched_state="R") == "running"
    assert cs("pbs", "running 1 x", sched_state="F", pbs_exit="271") == "failed" and cs("pbs", "done 1 - 0", sched_state="F") == "done"
    names, tdirs = RM.select_download(["0", "0.1", "0.5", "1e-3", "constant", "system", "postProcessing", "logs", "processor0",
                                       ".myfoam-remote"], ["constant/polyMesh", "constant/air/polyMesh"], "latest", False)
    assert names == ["0.5", "postProcessing", "logs"] and tdirs == ["1e-3", "0.1", "0.5"], names
    names, _ = RM.select_download(["0", "0.1", "0.5", "logs"], ["constant/polyMesh", "constant/air/polyMesh"], "all", True)
    assert names == ["0.1", "0.5", "logs", "constant/polyMesh", "constant/air/polyMesh"], names
    print("parsing ok")


def make_case(d, cht=False):
    def w(rel, text="x\n"):
        p = os.path.join(d, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", newline="\n") as f:
            f.write(text)
    for rel in ("system/controlDict", "system/fvSchemes", "constant/transportProperties", "constant/polyMesh/faces",
                "constant/polyMesh/points", "0/U", "0/p", "0.orig/U", "0.5/U", "1e-3/U", "processor0/0/U", "postProcessing/x.dat",
                "logs/log.icoFoam", "logs/.job.json", "log.blockMesh", ".myfoam/snapshots/s1", ".myfoam/remote.json",
                "dynamicCode/a.C", "VTK/a.vtk", "Allrun", "constant/triSurface/body.stl", "system/controlDict~"):
        w(rel)
    os.makedirs(os.path.join(d, "constant", "emptyDir"), exist_ok=True)
    if cht:
        w("constant/regionProperties", "regions ( fluid (air) solid (heater) );\n")
        w("constant/air/polyMesh/faces")
        w("constant/heater/polyMesh/faces")
        w("0/air/T")


def unit_upload_selection():
    d = tempfile.mkdtemp(prefix="mf_remote_")
    try:
        make_case(d, cht=True)
        arcs = {a for _, a in RM.upload_files(d, include_mesh=True)}
        for want in ("system/controlDict", "constant/polyMesh/faces", "0/U", "0.orig/U", "Allrun", "constant/triSurface/body.stl",
                     "constant/emptyDir/", "constant/air/polyMesh/faces", "0/air/T", "constant/regionProperties"):
            assert want in arcs, (want, sorted(arcs))
        for bad in ("0.5/U", "1e-3/U", "processor0/0/U", "postProcessing/x.dat", "logs/log.icoFoam", "logs/.job.json",
                    "log.blockMesh", ".myfoam/snapshots/s1", ".myfoam/remote.json", "dynamicCode/a.C", "VTK/a.vtk",
                    "system/controlDict~"):
            assert bad not in arcs, bad
        assert not any(a.startswith(("processor", "postProcessing", "logs", ".myfoam", "0.5", "VTK", "dynamicCode")) for a in arcs)
        nomesh = {a for _, a in RM.upload_files(d, include_mesh=False)}
        assert not any("polyMesh" in a for a in nomesh) and "constant/triSurface/body.stl" in nomesh
        assert RM.regions(d) == ["air", "heater"] and RM.has_mesh(d)
        # tar round trip: names, contents, executable bit of Allrun
        buf = io.BytesIO()
        n, nb = RM.write_tar(buf, RM.upload_files(d, include_mesh=True))
        assert n == len([a for a in arcs if not a.endswith("/")])
        with tarfile.open(fileobj=io.BytesIO(buf.getvalue()), mode="r:gz") as tf:
            mem = {m.name: m for m in tf.getmembers()}
        assert mem["Allrun"].mode == 0o755 and mem["system/controlDict"].mode == 0o644 and mem["constant/emptyDir"].isdir()
        assert all(m.uid == 0 and not m.uname for m in mem.values())
        out = tempfile.mkdtemp(prefix="mf_remote_x_")
        try:
            st = RM.safe_extract(io.BytesIO(buf.getvalue()), out)
            assert st["files"] == n and os.path.isfile(os.path.join(out, "constant", "air", "polyMesh", "faces"))
            assert os.path.isdir(os.path.join(out, "constant", "emptyDir"))
        finally:
            shutil.rmtree(out, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("upload selection / tar round trip ok")


def unit_safe_extract():
    root = tempfile.mkdtemp(prefix="mf_remote_sx_")
    dest = os.path.join(root, "case")
    outside = os.path.join(root, "outside")
    os.makedirs(dest)
    os.makedirs(outside)
    try:
        good = tar_bytes([({"name": "0.5/U"}, b"U data"), ({"name": "logs/log.icoFoam"}, b"Time = 1\n"),
                          ({"name": "./postProcessing/a/0/x.dat"}, b"1 2\n"), ({"name": "logs/.job.json"}, b"{}"),
                          ({"name": "system/controlDict"}, b"evil"),
                          ({"name": "lnk", "type": tarfile.SYMTYPE, "linkname": "/etc/passwd"}, None),
                          ({"name": "hard", "type": tarfile.LNKTYPE, "linkname": "0.5/U"}, None),
                          ({"name": "fifo", "type": tarfile.FIFOTYPE}, None)])
        st = RM.safe_extract(io.BytesIO(good), dest, allowed=["0.5", "logs", "postProcessing", "lnk", "hard", "fifo"])
        assert open(os.path.join(dest, "0.5", "U"), "rb").read() == b"U data"
        assert os.path.isfile(os.path.join(dest, "postProcessing", "a", "0", "x.dat"))
        assert not os.path.exists(os.path.join(dest, "logs", ".job.json")), "local job state must never be overwritten"
        assert not os.path.exists(os.path.join(dest, "system", "controlDict")), "members outside the request are skipped"
        assert not os.path.lexists(os.path.join(dest, "lnk")) and not os.path.lexists(os.path.join(dest, "hard"))
        assert any("bağlantı" in s for s in st["skipped"]) and st["files"] == 3
        for evil in ("../evil.txt", "/abs.txt", "C:/x.txt", "a/../../evil2.txt", "a\\..\\..\\evil3.txt", "nul", "con.txt",
                     "logs/x:stream", "a/b./c"):
            e = raises(RM.safe_extract, io.BytesIO(tar_bytes([({"name": evil}, b"pwned")])), dest)
            assert "Güvensiz" in e.msg, (evil, e.msg)
        for p in (os.path.join(root, "evil.txt"), os.path.join(root, "evil2.txt"), os.path.join(root, "evil3.txt")):
            assert not os.path.exists(p)
        # a link already in the case that points outside must not be followed
        made = False
        try:
            os.symlink(outside, os.path.join(dest, "jx"), target_is_directory=True)
            made = True
        except (OSError, NotImplementedError):
            if os.name == "nt":
                r = subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dest, "jx"), outside], capture_output=True, **NOWIN)
                made = r.returncode == 0
        if made:
            raises(RM.safe_extract, io.BytesIO(tar_bytes([({"name": "jx/f.txt"}, b"pwned")])), dest)
            raises(RM.safe_extract, io.BytesIO(tar_bytes([({"name": "jx", "type": tarfile.DIRTYPE}, None)])), dest)
            assert not os.listdir(outside), "nothing may be written through a link"
        # banner before the archive is skipped; a stream without the marker is refused
        r = RM._AfterMark(io.BufferedReader(io.BytesIO(b"motd line\n\x00junk" + RM.TAR_MARK + good)))
        assert r.pre.startswith(b"motd") and r.read(len(good) + 10) == good[:len(good) + 10]
        raises(RM._AfterMark, io.BufferedReader(io.BytesIO(b"bash: tar: command not found\n")))
    finally:
        if os.name == "nt" and os.path.lexists(os.path.join(dest, "jx")):
            try:
                os.rmdir(os.path.join(dest, "jx"))
            except OSError:
                pass
        shutil.rmtree(root, ignore_errors=True)
    print("safe extraction ok" + ("" if made else " (link check skipped: cannot create links)"))


def unit_profiles():
    old = foamenv.CONF_DIR
    d = tempfile.mkdtemp(prefix="mf_remote_conf_")
    try:
        foamenv.CONF_DIR = d
        assert RM.load_profiles() == []
        RM.save_profile({"name": "a", "host": "u@h"})
        RM.save_profile({"name": "b", "host": "u@h2", "scheduler": "slurm"})
        RM.save_profile({"name": "a2", "host": "u@h3"}, old_name="a")       # rename
        assert [p["name"] for p in RM.load_profiles()] == ["a2", "b"]
        txt = open(RM.profiles_file(), encoding="utf-8").read()
        assert "password" not in txt.lower() and "PRIVATE KEY" not in txt
        assert RM.get_profile("b")["scheduler"] == "slurm"
        raises(RM.get_profile, "zzz")
        assert RM.delete_profile("b") and [p["name"] for p in RM.load_profiles()] == ["a2"]
    finally:
        foamenv.CONF_DIR = old
        shutil.rmtree(d, ignore_errors=True)
    print("profiles ok")


def unit():
    unit_validation()
    unit_ssh_and_quoting()
    unit_scripts(bash_for_syntax())
    unit_parsing()
    unit_upload_selection()
    unit_safe_extract()
    unit_profiles()


# ---------------------------------------------------------------------------
# integration over WSL
# ---------------------------------------------------------------------------
def call(method, path, body=None, params=None, ok=True):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=600) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        msg = e.read().decode()
        if not ok:
            return {"_status": e.code, **json.loads(msg)}
        raise RuntimeError(f"{method} {path} -> {e.code}: {msg[:3000]}")


def wait_job(j, what):
    t0 = time.time()
    while j["status"] in ("running", "queued"):
        assert time.time() - t0 < 600, what + ": timeout"
        time.sleep(0.5)
        j = call("GET", "job", params={"id": j["id"]})
    assert j["status"] == "done", f"{what}: {j['status']} {j.get('error')} {[s for s in j['steps'] if s['status'] != 'done']}"
    return j


def wsl(script, timeout=120):
    r = subprocess.run(WSL_PREFIX + ["bash -s"], input=RM.wrap(script).encode(), capture_output=True, timeout=timeout, **NOWIN)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def wsl_available():
    if os.name != "nt" or not shutil.which("wsl.exe"):
        return "not Windows / no wsl.exe"
    try:
        rc, out, err = wsl("test -f /usr/lib/openfoam/openfoam2606/etc/bashrc && command -v tar && echo WSL-OK", timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"WSL error: {e}"
    return None if "WSL-OK" in out else f"WSL {DISTRO} without OpenFOAM v2606 ({(err or out).strip()[:200]})"


FAKE_SLURM = {
    "sbatch": r'''#!/bin/bash
# fake sbatch (myFoam tests): runs the batch script detached in the submit dir, prints the usual line
D=__D__
script="${@: -1}"
mkdir -p "$D/jobs"
n=$(( $(cat "$D/counter" 2>/dev/null || echo 1000) + 1 )); echo "$n" > "$D/counter"
out=$(sed -n 's/^#SBATCH --output=//p' "$script" | head -n 1); out=${out:-slurm-$n.out}
nt=$(sed -n 's/^#SBATCH --ntasks=//p' "$script" | head -n 1)
cp "$script" "$D/jobs/$n.sh"
SLURM_JOB_ID=$n SLURM_NTASKS=${nt:-1} SLURM_SUBMIT_DIR=$PWD setsid -f bash -c 'echo $$ > "$0/jobs/$1.pid"; sleep 1; bash "$0/jobs/$1.sh"; echo $? > "$0/jobs/$1.rc"' "$D" "$n" > "$out" 2>&1 < /dev/null
for i in $(seq 1 50); do [ -s "$D/jobs/$n.pid" ] && break; sleep 0.1; done
echo "Submitted batch job $n"
''',
    "squeue": r'''#!/bin/bash
D=__D__
id=""; while [ $# -gt 0 ]; do case "$1" in -j) id=$2; shift;; esac; shift; done
[ -f "$D/jobs/$id.pid" ] || exit 0
[ -f "$D/jobs/$id.rc" ] && exit 0
[ -f "$D/jobs/$id.cancelled" ] && exit 0
if kill -0 "$(cat "$D/jobs/$id.pid")" 2>/dev/null; then echo RUNNING; fi
''',
    "sacct": r'''#!/bin/bash
D=__D__
id=""; while [ $# -gt 0 ]; do case "$1" in -j) id=$2; shift;; esac; shift; done
if [ -f "$D/jobs/$id.cancelled" ]; then echo "CANCELLED by 1000"
elif [ -f "$D/jobs/$id.rc" ]; then if [ "$(cat "$D/jobs/$id.rc")" = 0 ]; then echo COMPLETED; else echo FAILED; fi; fi
''',
    "scancel": r'''#!/bin/bash
D=__D__
id=$1; touch "$D/jobs/$id.cancelled"
pid=$(cat "$D/jobs/$id.pid" 2>/dev/null)
if [ -n "$pid" ]; then kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null; fi
exit 0
''',
}


def wait_remote(case, rid, want, timeout=240):
    t0 = time.time()
    seen = []
    while True:
        st = call("POST", "remote/status", {"case": case, "id": rid})
        if not seen or seen[-1] != st["state"]:
            seen.append(st["state"])
        if st["state"] in want:
            return st, seen
        assert st["state"] not in RM.TERMINAL + ("missing",), f"remote job ended as {st['state']}: {st['tail']}\n{st['stepTail']}"
        assert time.time() - t0 < timeout, f"remote job still {st['state']} after {timeout} s: {st['tail']}"
        time.sleep(1.5)


def integration():
    why = wsl_available()
    if why:
        print(f"integration SKIPPED: {why}")
        return
    run_id = "t" + time.strftime("%Y%m%d%H%M%S")
    root = f"/tmp/myfoam-remote-test/{run_id}"
    fake = f"{root}/fakeslurm"
    keep = subprocess.Popen(WSL_PREFIX + [f"exec -a myfoam-remote-keepalive-{run_id} sleep 900"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NOWIN)
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, **NOWIN)
    cases = []
    try:
        setup = [f"mkdir -p {fake}"]
        for name, text in FAKE_SLURM.items():
            setup += [f"cat > {fake}/{name} <<'FAKE_EOF'", text.replace("__D__", fake).rstrip("\n"), "FAKE_EOF", f"chmod +x {fake}/{name}"]
        rc, out, err = wsl("\n".join(setup) + "\necho SETUP-OK")
        assert "SETUP-OK" in out, err
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = call("GET", "ext")
        assert "ext_remote" in ext["loaded"], ext["errors"].get("ext_remote")
        base = {"host": "", "transport": " ".join(WSL_PREFIX), "workdir": f"{root}/runs", "connectTimeout": 20}
        call("POST", "remote/profiles/save", {"profile": {**base, "name": "wsl-none", "scheduler": "none", "np": 1}})
        call("POST", "remote/profiles/save", {"profile": {**base, "name": "wsl-slurm", "scheduler": "slurm", "np": 2,
                                                          "prelude": f"export PATH={fake}:$PATH",
                                                          "batch": {"partition": "debug", "time": "00:10:00"}}})
        profs = call("GET", "remote/profiles")
        names = [p["name"] for p in profs["profiles"]]
        assert {"wsl-none", "wsl-slurm"} <= set(names) and names == sorted(names, key=str.lower), names
        for name in ("wsl-none", "wsl-slurm"):
            t = call("POST", "remote/test", {"profile": name})
            assert t["ok"] and t["version"] == "v2606" and t["workdirOk"], t
            if name == "wsl-slurm":
                assert t["sbatch"].startswith(fake) and not [w for w in t["warnings"] if "sbatch" in w], t
            print(f"connection {name}: {t['host']} {t['version']} ({t['seconds']} s) warnings={t['warnings']}")
        bad = call("POST", "remote/test", {"profile": {**base, "name": "x", "workdir": "/tmp/a b"}}, ok=False)
        assert bad["_status"] == 400 and "Geçersiz" in bad["error"], bad

        # ---- case A: no local mesh → blockMesh on the remote; scheduler none, serial -------------------------------
        a = call("POST", "cases/create", {"name": "test_remote_a", "mode": "tutorial", "tutorial": "incompressible/icoFoam/cavity/cavity"})["path"]
        cases.append(a)
        info = call("GET", "remote/jobs", params={"case": a})
        assert info["jobs"] == [] and info["case"]["solver"] == "icoFoam" and not info["case"]["hasMesh"], info
        sc = call("POST", "remote/script", {"case": a, "profile": "wsl-none"})
        assert sc["meshSteps"] == ["blockMesh"] and not sc["includeMesh"] and sc["remoteDir"] == f"{root}/runs/test_remote_a"
        assert "mf_run blockMesh blockMesh" in sc["script"] and "mf_run icoFoam icoFoam" in sc["script"]
        j = call("POST", "remote/submit", {"case": a, "profile": "wsl-none"})
        wait_job(j, "upload+submit A")
        jobs = call("GET", "remote/jobs", params={"case": a})["jobs"]
        assert len(jobs) == 1 and jobs[0]["jobId"].isdigit() and jobs[0]["meshOnRemote"], jobs
        rid = jobs[0]["id"]
        again = call("POST", "remote/submit", {"case": a, "profile": "wsl-none"}, ok=False)
        assert again["_status"] == 400 and "bitmemiş" in again["error"], again
        st, seen = wait_remote(a, rid, ("done",))
        assert "bitti" in st["tail"] and st["latestTime"] == "0.5", st
        assert {"Ux", "Uy", "p"} <= set(st["monitor"]["res"]), st["monitor"].keys()
        assert st["monitor"]["nTimes"] == 100, st["monitor"]["nTimes"]
        print(f"remote A (none): states {seen}, {st['monitor']['nTimes']} steps parsed")
        j = call("POST", "remote/download", {"case": a, "id": rid, "times": "all"})
        wait_job(j, "download A")
        sm = call("GET", "case", params={"case": a})
        assert sm["times"] == ["0", "0.1", "0.2", "0.3", "0.4", "0.5"], sm["times"]
        assert os.path.isfile(os.path.join(a, "constant", "polyMesh", "faces")), "mesh generated remotely comes back"
        assert os.path.isfile(os.path.join(a, "logs", "log.icoFoam")) and os.path.isfile(os.path.join(a, "logs", "log.blockMesh"))
        assert not os.path.exists(os.path.join(a, RM.STATE_DIR)) and not os.path.exists(os.path.join(a, RM.RUN_SCRIPT))
        mesh = call("GET", "mesh", params={"case": a})
        assert mesh["exists"] and mesh["nCells"] == 400, {k: mesh.get(k) for k in ("exists", "nCells", "message")}
        fs = call("GET", "field/stats", params={"case": a, "time": "latest", "field": "U"})
        assert fs["time"] == "0.5" and 0.2 < fs["max"] < 1.0 and fs["nan"] == 0, fs
        rec = call("GET", "remote/jobs", params={"case": a})["jobs"][0]
        assert rec["state"] == "done" and rec["downloadedTimes"] == ["0.1", "0.2", "0.3", "0.4", "0.5"], rec
        # a new submission into the same remote folder supersedes the older record (the folder holds the new run now)
        j = call("POST", "remote/submit", {"case": a, "profile": "wsl-none"})
        wait_job(j, "resubmit A")
        jobs = call("GET", "remote/jobs", params={"case": a})["jobs"]
        assert len(jobs) == 2 and jobs[1]["id"] == rid and jobs[1]["state"] == "superseded", jobs
        assert jobs[1]["supersededBy"] == jobs[0]["id"] and not jobs[0]["meshOnRemote"], jobs
        st = call("POST", "remote/status", {"case": a, "id": rid})
        assert st["state"] == "superseded" and "yeni kayıt" in st["tail"], st
        bad = call("POST", "remote/download", {"case": a, "id": rid}, ok=False)
        assert bad["_status"] == 400 and "yeniden kullanıldı" in bad["error"], bad
        st, _ = wait_remote(a, jobs[0]["id"], ("done",))
        assert st["latestTime"] == "0.5", st
        call("POST", "remote/forget", {"case": a, "id": rid})

        # ---- case B: clone with mesh, fake SLURM, np=2 (decompose → mpirun → reconstruct), latest time only ---------
        b = call("POST", "cases/create", {"name": "test_remote_b", "mode": "clone", "source": a})["path"]
        cases.append(b)
        sc = call("POST", "remote/script", {"case": b, "profile": "wsl-slurm"})
        assert sc["includeMesh"] and sc["np"] == 2 and "#SBATCH --ntasks=2" in sc["script"] and "#SBATCH --partition=debug" in sc["script"]
        j = call("POST", "remote/submit", {"case": b, "profile": "wsl-slurm"})
        wait_job(j, "upload+submit B")
        jb = call("GET", "remote/jobs", params={"case": b})["jobs"][0]
        assert jb["scheduler"] == "slurm" and int(jb["jobId"]) > 1000 and not jb["meshOnRemote"], jb
        with open(os.path.join(b, "system", "decomposeParDict"), encoding="utf-8") as f:
            assert re.search(r"numberOfSubdomains\s+2\s*;", f.read()), "decomposeParDict follows np"
        st, seen = wait_remote(b, jb["id"], ("done",))
        assert "running" in seen or "pending" in seen or seen == ["done"], seen
        assert st["latestTime"] == "0.5" and {"Ux", "p"} <= set(st["monitor"]["res"]), st
        print(f"remote B (fake slurm, np=2): states {seen}")
        j = call("POST", "remote/download", {"case": b, "id": jb["id"]})
        wait_job(j, "download B")
        sm = call("GET", "case", params={"case": b})
        assert sm["times"] == ["0", "0.5"], sm["times"]
        assert os.path.isfile(os.path.join(b, "logs", "log.decomposePar")) and os.path.isfile(os.path.join(b, "logs", "log.reconstructPar"))
        assert not any(n.startswith("processor") for n in os.listdir(b)), "processor dirs are not downloaded"
        with open(os.path.join(b, "logs", "log.icoFoam"), encoding="utf-8", errors="replace") as f:
            assert "-parallel" in f.read(3000), "solver ran in parallel"

        # ---- cancel: long runs on both schedulers ----------------------------------------------------------------
        for name, sched in (("wsl-none", "none"), ("wsl-slurm", "slurm")):
            c = call("POST", "cases/create", {"name": f"test_remote_c_{sched}", "mode": "clone", "source": a})["path"]
            cases.append(c)
            call("POST", "dict/ops", {"case": c, "path": "system/controlDict", "ops": [
                {"op": "set", "path": ["endTime"], "value": "500"}, {"op": "set", "path": ["writeInterval"], "value": "1000"}]})
            j = call("POST", "remote/submit", {"case": c, "profile": name, "np": 1})
            wait_job(j, f"submit long {sched}")
            rec = call("GET", "remote/jobs", params={"case": c})["jobs"][0]
            st, seen = wait_remote(c, rec["id"], ("running",))
            t0 = time.time()
            while time.time() - t0 < 60 and not st["monitor"]["nTimes"]:
                time.sleep(1)
                st = call("POST", "remote/status", {"case": c, "id": rec["id"]})
            assert st["monitor"]["nTimes"] > 0 and st["step"] == "icoFoam", st
            r = call("POST", "remote/cancel", {"case": c, "id": rec["id"]})
            assert r["job"]["state"] == "cancelled", r
            time.sleep(2)
            st = call("POST", "remote/status", {"case": c, "id": rec["id"]})
            assert st["state"] == "cancelled", st
            if sched == "none":
                rc, out, _ = wsl(f"kill -0 {rec['jobId']} 2>/dev/null && echo ALIVE || echo GONE")
                assert "GONE" in out, "run script must be gone after cancel"
            rc, out, _ = wsl("n=0; for p in $(pgrep -x icoFoam); do case \"$(readlink /proc/$p/cwd)\" in "
                             f"{root}*) n=$((n+1));; esac; done; echo \"N=$n\"")
            assert "N=0" in out, f"solver still running after cancel ({sched}): {out}"
            print(f"cancel {sched}: ok after {st['monitor']['nTimes']} steps")
            call("POST", "remote/forget", {"case": c, "id": rec["id"]})
            assert call("GET", "remote/jobs", params={"case": c})["jobs"] == []
        print("integration ok")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        try:
            wsl(f"pkill -TERM -f {root} 2>/dev/null; rm -rf {root}; pkill -f myfoam-remote-keepalive-{run_id} 2>/dev/null; true", timeout=60)
        except Exception:  # noqa
            pass
        try:
            keep.kill()
        except OSError:
            pass
        for c in cases:
            shutil.rmtree(c, ignore_errors=True)


if __name__ == "__main__":
    unit()
    if "--unit" not in sys.argv:
        integration()
    print("test_remote ok")
