"""cfMesh build script for the Windows package (tools/native/build_cfmesh.py): source extraction, Windows source
preparation (header renames, OpenMP off, build targets), the source zip, collection, manifest and install.

No runtime and no real cfMesh source needed: every check works on small fake trees in temporary folders.

    py -3 tests/test_build_cfmesh.py --unit
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import sys
import tarfile
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "native"))
import build_cfmesh as BC  # noqa: E402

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
    except Exception as e:  # noqa
        print("   (raised", type(e).__name__, e, ")")
        return False
    return False


CF = "OpenFOAM-v2606/modules/cfmesh/"
FAKE = {
    "Allwmake": "#!/bin/sh\nwmake libso meshLibrary\nwmake all executables\n",
    "meshLibrary/Make/files": "a/foo.C\n\nLIB = $(FOAM_LIBBIN)/libmeshLibrary\n",
    "meshLibrary/Make/options": "EXE_INC = \\\n    $(COMP_OPENMP) \\\n    -I$(LIB_SRC)/meshTools/lnInclude\n\n"
                                "LIB_LIBS = \\\n    $(LINK_OPENMP) \\\n    -lmeshTools\n",
    "meshLibrary/a/foo.H": '#include "barycentric.H"\n',
    "meshLibrary/a/foo.C": '#include "foo.H"\n',
    "executables/cartesianMesh/Make/files": "cartesianMesh.C\n\nEXE = $(FOAM_APPBIN)/cartesianMesh\n",
    "executables/cartesianMesh/Make/options": "EXE_INC = -I../../meshLibrary/lnInclude\n\nEXE_LIBS = \\\n    -lmeshLibrary\n",
    "executables/cartesianMesh/cartesianMesh.C": "int main() { return 0; }\n",
}


def fake_source(tmp, extra=()):
    """A fake OpenFOAM-v2606.tgz: cfMesh under modules/cfmesh plus one OpenFOAM file that must not be extracted.
    extra: (path relative to the cfMesh root, text) — appended to the member name as it is, not normalised."""
    path = tempfile.mktemp(suffix=".tgz", dir=tmp)
    members = [(CF + k, v) for k, v in FAKE.items()] + [("OpenFOAM-v2606/src/OpenFOAM/x.H", "// x\n")]
    members += [(CF + k, v) for k, v in extra]
    with tarfile.open(path, "w:gz") as t:
        for name, text in members:
            data = text.encode()
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    return path


def task3(tmp):
    renames = {"barycentric.H": "barycentric_1.H", "Barycentric.H": "Barycentric_0.H"}
    t, n = BC.rewrite_includes('#include "barycentric.H"\n  #  include "Barycentric.H"\n#include "myBarycentric.H"\n'
                               '#include <barycentric.H>\n', renames)
    check(n == 2 and '"barycentric_1.H"' in t and '"Barycentric_0.H"' in t and '"myBarycentric.H"' in t
          and "<barycentric.H>" in t, f"include rewrite ({n})")
    t, n = BC.strip_openmp("EXE_INC = \\\n    $(COMP_OPENMP) \\\n    -I$(LIB_SRC)/meshTools/lnInclude\n\n"
                           "LIB_LIBS = \\\n    $(LINK_OPENMP) -fopenmp \\\n    -lmeshTools\n")
    check(n == 3 and "OPENMP" not in t and "-fopenmp" not in t and "-I$(LIB_SRC)/meshTools/lnInclude" in t
          and "-lmeshTools" in t, f"openmp stripped ({n})")
    check(BC.redirect_targets("x.C\n\nEXE = $(FOAM_APPBIN)/cartesianMesh\n") == ("x.C\n\nEXE = $(FOAM_USER_APPBIN)/cartesianMesh\n", 1),
          "exe redirected")
    check(BC.redirect_targets("LIB = $(FOAM_LIBBIN)/libmeshLibrary\n")[0] == "LIB = $(FOAM_USER_LIBBIN)/libmeshLibrary\n",
          "lib redirected")
    t, added = BC.add_user_libpath("EXE_INC = -I.\nEXE_LIBS = \\\n    -lmeshLibrary\n")
    check(added and t.index("-L$(FOAM_USER_LIBBIN)") < t.index("-lmeshLibrary") and not BC.add_user_libpath(t)[1],
          "user lib path once")
    check(BC.add_user_libpath("EXE_INC = -I.\nLIB_LIBS = -lfoo\n") == ("EXE_INC = -I.\nLIB_LIBS = -lfoo\n", False),
          "no EXE_LIBS: options unchanged")

    root = BC.extract_cfmesh(fake_source(tmp), os.path.join(tmp, "x"))
    check(os.path.isfile(os.path.join(root, "meshLibrary", "Make", "files"))
          and not os.path.exists(os.path.join(tmp, "x", "OpenFOAM-v2606", "src")), "only cfMesh extracted")
    check(raises(lambda: BC.extract_cfmesh(fake_source(tmp, extra=[("meshLibrary/a/Foo.H", "x")]), os.path.join(tmp, "y")),
                 BC.BuildError), "case clash refused")
    check(not os.path.exists(os.path.join(tmp, "y", "cfmesh")), "case clash: nothing extracted")
    check(raises(lambda: BC.extract_cfmesh(fake_source(tmp, extra=[("../../../../evil.txt", "x")]), os.path.join(tmp, "z")),
                 BC.BuildError), "escaping member refused")
    check(not any(f == "evil.txt" for _, _, fs in os.walk(tmp) for f in fs), "escaping member: not written")
    bad = tempfile.mktemp(suffix=".tgz", dir=tmp)
    with tarfile.open(bad, "w:gz") as tf:
        ti = tarfile.TarInfo("OpenFOAM-v2606/README")
        tf.addfile(ti, io.BytesIO(b""))
    check(raises(lambda: BC.extract_cfmesh(bad, os.path.join(tmp, "w")), BC.BuildError), "no cfMesh in the archive")
    # a folder works as a source too (an unpacked repository)
    root2 = BC.extract_cfmesh(os.path.dirname(os.path.dirname(os.path.join(root, "meshLibrary", "Make"))),
                              os.path.join(tmp, "v"))
    check(os.path.isfile(os.path.join(root2, "executables", "cartesianMesh", "Make", "files")), "folder source copied")

    rn = os.path.join(tmp, "case-renames.txt")
    with open(rn, "w") as f:
        f.write("Barycentric.H Barycentric_0.H\nbarycentric.H barycentric_1.H\n\n")
    check(BC.load_renames(rn) == renames, "case-renames.txt read")

    ch = BC.prepare_tree(root, renames)
    check(sum(ch["includes"].values()) == 1 and ch["includes"].get("meshLibrary/a/foo.H") == 1
          and set(ch["targets"]) == {"meshLibrary/Make/files", "executables/cartesianMesh/Make/files"}
          and ch["openmp"] == {"meshLibrary/Make/options": 2}
          and ch["libpath"] == ["executables/cartesianMesh/Make/options"], f"prepare_tree {ch}")
    with open(os.path.join(root, "meshLibrary", "a", "foo.H")) as f:
        check(f.read() == '#include "barycentric_1.H"\n', "prepared file written")
    text = BC.changes_text(ch, "OpenFOAM-v2606.tgz", "ab" * 32)
    check("OpenFOAM-v2606.tgz" in text and "ab" * 32 in text and "meshLibrary/a/foo.H" in text and "OpenMP" in text,
          "changes text names the source and the changed files")
    z = os.path.join(tmp, "src.zip")
    sha = BC.make_source_zip(root, z, {"MYFOAM-CHANGES.txt": text})
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        check("MYFOAM-CHANGES.txt" in names and "$(FOAM_USER_LIBBIN)" in zf.read("cfmesh/meshLibrary/Make/files").decode()
              and "cfmesh/executables/cartesianMesh/cartesianMesh.C" in names, "source zip = prepared tree")
    with open(z, "rb") as f:
        check(sha == hashlib.sha256(f.read()).hexdigest(), "zip sha256")
    return root


def write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)


def read(p):
    with open(p, "rb") as f:
        return f.read()


def fake_runtime(rt):
    """openfoam\\OpenFOAM-v2606 skeleton: enough for foamenv's native environment and for install()."""
    write(os.path.join(rt, "openfoam", "OpenFOAM-v2606", "etc", "bashrc"), "# fake\n")
    os.makedirs(os.path.join(rt, "openfoam", "OpenFOAM-v2606", "platforms", "win64MingwDPInt32Opt", "bin"), exist_ok=True)
    return rt


def fake_out(out, files):
    """A build_cfmesh.py output folder with the given bin files (name -> bytes) and its manifest."""
    for n, data in files.items():
        write(os.path.join(out, "bin", n), data)
    write(os.path.join(out, "doc", "KAYNAK.txt"), "kaynak\n")
    BC.write_manifest(out, {"foam": "v2606", "wmoptions": "win64MingwDPInt32Opt", "source": "OpenFOAM-v2606.tgz",
                            "source_sha": "ab" * 32, "srczip": "cfmesh-src-v2606.zip", "srczip_sha": "cd" * 32,
                            "gcc": "g++ (test) 16.0", "built": "2026-12-20", "compressed": 123, "skipped": []})
    return out


def task4(tmp, root):
    # source pinning
    src = fake_source(tmp)
    sha = hashlib.sha256(read(src)).hexdigest()
    check(raises(lambda: BC.check_source(src, False), BC.BuildError), "unknown source refused")
    check(BC.check_source(src, True) == sha, "unpinned source: sha256 returned")
    saved = dict(BC.KNOWN_SOURCES)
    try:
        BC.KNOWN_SOURCES[os.path.basename(src)] = "00" * 32
        check(raises(lambda: BC.check_source(src, True), BC.BuildError), "pinned source with another hash refused")
        BC.KNOWN_SOURCES[os.path.basename(src)] = sha
        check(BC.check_source(src, False) == sha, "pinned source accepted")
    finally:
        BC.KNOWN_SOURCES.clear()
        BC.KNOWN_SOURCES.update(saved)

    check(BC.expected_programs(root) == ["cartesianMesh"], f"expected programs {BC.expected_programs(root)}")

    # collect
    plat = os.path.join(tmp, "plat")
    write(os.path.join(plat, "bin", "cartesianMesh.exe"), b"cm")
    write(os.path.join(plat, "bin", "junk.txt"), b"junk")
    write(os.path.join(plat, "lib", "libmeshLibrary.dll"), b"lib")
    got = BC.collect(plat, os.path.join(tmp, "o1"), ["cartesianMesh", "tetMesh"])
    check(got == (["cartesianMesh.exe", "libmeshLibrary.dll"], ["tetMesh"])
          and not os.path.exists(os.path.join(tmp, "o1", "bin", "junk.txt")), f"collect {got}")
    write(os.path.join(plat, "bin", "tetMesh.exe"), b"tm")
    got = BC.collect(plat, os.path.join(tmp, "o2"), ["cartesianMesh", "tetMesh"], skip=["tetMesh"])
    check(got == (["cartesianMesh.exe", "libmeshLibrary.dll"], ["tetMesh"])
          and not os.path.exists(os.path.join(tmp, "o2", "bin", "tetMesh.exe")), f"collect with skip {got}")
    check(raises(lambda: BC.collect(plat, os.path.join(tmp, "o3"), ["cartesianMesh"], skip=["cartesianMesh"]), BC.BuildError),
          "cartesianMesh cannot be skipped")
    # strip writes the stripped copy straight into <out>\bin (-o): the built file is never rewritten in place (a
    # virus scanner holding the fresh exe made strip's in-place rename fail and lose the file); a failing strip
    # leaves the file copied as built
    fake_strip = os.path.join(tmp, "fake_strip.py")
    write(fake_strip, "import sys\na = sys.argv[1:]\ndst, src = a[a.index('-o') + 1], a[-1]\n"
                      "if src.endswith('tetMesh.exe'): sys.exit(1)\n"
                      "open(dst, 'wb').write(b'S:' + open(src, 'rb').read())\n")
    got = BC.collect(plat, os.path.join(tmp, "o5"), ["cartesianMesh", "tetMesh"], strip=[sys.executable, fake_strip])
    o5 = os.path.join(tmp, "o5", "bin")
    check(got[0] == ["cartesianMesh.exe", "libmeshLibrary.dll", "tetMesh.exe"]
          and read(os.path.join(o5, "cartesianMesh.exe")) == b"S:cm" and read(os.path.join(o5, "libmeshLibrary.dll")) == b"S:lib"
          and read(os.path.join(plat, "bin", "cartesianMesh.exe")) == b"cm", "collect + strip: stripped into out, built file unchanged")
    check(read(os.path.join(o5, "tetMesh.exe")) == b"tm", "collect + failing strip: file copied as built")
    # a program a virus scanner removes right after the link (seen with FMSToVTK.exe): not collected, reported as
    # not built, the build goes on
    write(os.path.join(plat, "bin", "ghost.exe"), b"gh")
    write(fake_strip, "import os, sys\na = sys.argv[1:]\ndst, src = a[a.index('-o') + 1], a[-1]\n"
                      "if src.endswith('ghost.exe'):\n    os.remove(src)\n    sys.exit(1)\n"
                      "open(dst, 'wb').write(open(src, 'rb').read())\n")
    got = BC.collect(plat, os.path.join(tmp, "o6"), ["cartesianMesh", "ghost"], strip=[sys.executable, fake_strip])
    check("ghost.exe" not in got[0] and got[1] == ["ghost"] and "cartesianMesh.exe" in got[0],
          f"collect: a program that vanishes is reported as not built ({got})")
    a = BC._args(["--runtime", "r", "--source", "s", "--out", "o", "--skip", "tetMesh"])
    check("FMSToVTK" in a.skip and "tetMesh" in a.skip, f"FMSToVTK is left out by default ({a.skip})")
    os.remove(os.path.join(plat, "bin", "cartesianMesh.exe"))
    check(raises(lambda: BC.collect(plat, os.path.join(tmp, "o4"), ["cartesianMesh"]), BC.BuildError),
          "no cartesianMesh: refused")

    # manifest
    out = fake_out(os.path.join(tmp, "out"), {"cartesianMesh.exe": b"cm1", "libmeshLibrary.dll": b"lib1"})
    BC.write_manifest(out, {"foam": "v2606", "wmoptions": "win64MingwDPInt32Opt", "source": "OpenFOAM-v2606.tgz",
                            "source_sha": "ab" * 32, "srczip": "cfmesh-src-v2606.zip", "srczip_sha": "cd" * 32,
                            "gcc": "g++ (test) 16.0", "built": "2026-12-20", "compressed": 123,
                            "skipped": [("tetMesh", "not built")]})
    lines = read(os.path.join(out, "cfmesh-manifest.txt")).decode().splitlines()
    want = ["foam v2606", "wmoptions win64MingwDPInt32Opt", "source OpenFOAM-v2606.tgz sha256 " + "ab" * 32,
            "srczip cfmesh-src-v2606.zip sha256 " + "cd" * 32, "compressed 123", "skipped tetMesh not built",
            f"file {hashlib.sha256(b'cm1').hexdigest()} 3 bin/cartesianMesh.exe"]
    check(all(w in lines for w in want), f"manifest lines {lines}")

    big = os.path.join(tmp, "zeros.bin")
    write(big, bytes(1 << 20))
    check(BC.compressed_size([big]) < 100_000, "compressed size of 1 MB of zeros")

    # install into a (fake) runtime
    rt = fake_runtime(os.path.join(tmp, "rt"))
    of = os.path.join(rt, "openfoam", "OpenFOAM-v2606")
    site_bin = os.path.join(of, "site", "v2606", "platforms", "win64MingwDPInt32Opt", "bin")
    BC.install(out, rt)
    check(read(os.path.join(site_bin, "cartesianMesh.exe")) == b"cm1"
          and os.path.isfile(os.path.join(of, "site", "v2606", "cfmesh", "cfmesh-manifest.txt"))
          and os.path.isfile(os.path.join(of, "site", "v2606", "cfmesh", "KAYNAK.txt")), "first install")
    out2 = fake_out(os.path.join(tmp, "out2"), {"cartesianMesh.exe": b"cm2", "libmeshLibrary.dll": b"lib1"})
    BC.install(out2, rt)
    check(read(os.path.join(site_bin, "cartesianMesh.exe")) == b"cm2", "reinstall replaces its own file")
    write(os.path.join(site_bin, "pMesh.exe"), b"someone else's")
    out3 = fake_out(os.path.join(tmp, "out3"), {"cartesianMesh.exe": b"cm3", "pMesh.exe": b"pm"})
    check(raises(lambda: BC.install(out3, rt), BC.BuildError), "foreign file in the site bin: refused")
    check(read(os.path.join(site_bin, "pMesh.exe")) == b"someone else's" and read(os.path.join(site_bin, "cartesianMesh.exe")) == b"cm2",
          "refused install changed nothing")

    # build environment: targets in the work folder, never the user's OpenFOAM folder
    work = os.path.join(tmp, "work")
    env = BC.build_env(rt, work)
    user_dir = os.path.join("OpenFOAM", os.environ.get("USERNAME", "user") + "-v2606")
    check(os.path.normcase(env["FOAM_USER_LIBBIN"]).startswith(os.path.normcase(work))
          and os.path.normcase(env["FOAM_USER_APPBIN"]).startswith(os.path.normcase(work))
          and os.path.normcase(user_dir) not in os.path.normcase(env["PATH"]), "build env: user dirs in the work folder")
    # cfMesh v2606 builds into $(FOAM_MODULE_APPBIN/LIBBIN), which wmake (module-path-user) takes from the
    # environment before falling back to FOAM_USER_* (the work folder). myfoam-run.sh does not turn FOAM_MODULE_*
    # into POSIX paths, so a value left in the user's environment would send the build elsewhere: none may pass.
    mod = ("FOAM_MODULE_PREFIX", "FOAM_MODULE_APPBIN", "FOAM_MODULE_LIBBIN", "FOAM_MODULE_MPI_LIBBIN")
    os.environ.update({k: os.path.join(tmp, "elsewhere", k) for k in mod})
    try:
        env = BC.build_env(rt, work)
    finally:
        for k in mod:
            os.environ.pop(k, None)
    check(not [k for k in mod if k in env], "build env: no FOAM_MODULE_* (wmake falls back to the work folder)")

    # wmake rules: the build uses the rules the package ships (tools/native/rules/win64Mingw, runtime overlay), from
    # a copy of the runtime's wmake folder in the work folder; the runtime itself is not written to
    rt_wmake = os.path.join(of, "wmake")
    write(os.path.join(rt_wmake, "wmake"), "#!/bin/sh\n# fake wmake\n")
    write(os.path.join(rt_wmake, "rules", "General", "general"), "# general\n")
    write(os.path.join(rt_wmake, "rules", "win64Mingw", "c++"), "# old rule\n")
    wm = BC.prepare_wmake(rt, work)
    repo_rules = os.path.join(HERE, "..", "tools", "native", "rules", "win64Mingw")
    check(os.path.normcase(wm).startswith(os.path.normcase(work)) and os.path.isfile(os.path.join(wm, "wmake"))
          and os.path.isfile(os.path.join(wm, "rules", "General", "general"))
          and all(read(os.path.join(wm, "rules", "win64Mingw", f)) == read(os.path.join(repo_rules, f))
                  for f in os.listdir(repo_rules)), "wmake copy in the work folder with the repo's win64Mingw rules")
    check(read(os.path.join(rt_wmake, "rules", "win64Mingw", "c++")) == b"# old rule\n", "runtime wmake untouched")
    env = BC.build_env(rt, work, wm)
    path = [os.path.normcase(p) for p in env["PATH"].split(os.pathsep)]
    check(env["WM_DIR"] == wm and os.path.normcase(wm) in path and os.path.normcase(rt_wmake) not in path,
          "build env: WM_DIR and PATH use the wmake copy")
    # Windows names are case-insensitive: a quoted "Time.H" must find OpenFOAM's header before the system's time.h.
    # GCC drops an -iquote directory that is also given as -idirafter ("duplicates a system directory"), so the
    # rules give OpenFOAM's directories as -iquote only.
    for f in ("c", "c++"):
        txt = "\n".join(ln for ln in read(os.path.join(repo_rules, f)).decode().splitlines() if not ln.startswith("#"))
        check("-iquote" in txt and "-idirafter" not in txt, f"rule {f}: OpenFOAM headers as -iquote only")

    # a work folder that is not ours is never wiped
    w2 = os.path.join(tmp, "notours")
    write(os.path.join(w2, "keep.txt"), "mine")
    rc = BC.main(["--runtime", rt, "--source", src, "--out", os.path.join(tmp, "o5"), "--work", w2, "--unpinned"])
    check(rc == 2 and read(os.path.join(w2, "keep.txt")) == b"mine", f"foreign work folder: exit 2, untouched ({rc})")


def unit():
    tmp = tempfile.mkdtemp(prefix="mf-bcf-")
    try:
        root = task3(tmp)
        task4(tmp, root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unit()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nALL OK")
    sys.exit(1 if FAILS else 0)
