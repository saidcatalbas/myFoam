"""OpenFOAM installation discovery, environment capture and user settings."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading

HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".myfoam")
WINDOWS = os.name == "nt"           # native Windows (bundled mingw OpenFOAM), otherwise Linux/WSL
EXE = ".exe" if WINDOWS else ""
SO = ".dll" if WINDOWS else ".so"     # shared library suffix (OpenFOAM maps libX.so → libX.dll on Windows)
SETTINGS_FILE = os.path.join(CONF_DIR, "settings.json")

DEFAULTS = {
    "foam_bashrc": None,            # auto: prefer v2606
    "cases_root": os.path.join(HOME, "myFoam", "cases"),
    "default_np": max(1, (os.cpu_count() or 2) // 2),
    "theme": "dark",
    "preflight_block": False,       # pre-flight issues only notify; never stop a run unless enabled
    "recent": [],
}

_lock = threading.Lock()
_env_cache = {}


def load_settings():
    os.makedirs(CONF_DIR, exist_ok=True)
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE) as f:
            s.update(json.load(f))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    os.makedirs(CONF_DIR, exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def _win_roots():
    """Candidate OpenFOAM-vXXXX directories of the native Windows (mingw) build."""
    roots = []
    env_root = os.environ.get("MYFOAM_OPENFOAM")       # set by myFoam.exe → bundled runtime
    if env_root:
        roots.append(env_root)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for base in (os.path.join(here, "runtime"), os.path.join(os.path.dirname(here), "runtime")):
        roots += glob.glob(os.path.join(base, "openfoam", "OpenFOAM-v*"))
    appdata = os.environ.get("APPDATA", "")
    for vendor in ("Keysight-OpenCFD", "ESI-OpenCFD"):
        roots += glob.glob(os.path.join(appdata, vendor, "OpenFOAM", "v*", "msys64", "home", "ofuser", "OpenFOAM", "OpenFOAM-v*"))
    for pf in (os.environ.get("ProgramFiles", r"C:\Program Files"),):
        roots += glob.glob(os.path.join(pf, "ESI-OpenCFD", "OpenFOAM", "v*", "msys64", "home", "ofuser", "OpenFOAM", "OpenFOAM-v*"))
    return [r for r in roots if os.path.isdir(os.path.join(r, "platforms"))]


def find_installations():
    """Return list of {bashrc, name, version, flavour}."""
    if WINDOWS:
        out, seen = [], set()
        for root in _win_roots():
            rr = os.path.normcase(os.path.realpath(root))
            if rr in seen:
                continue
            seen.add(rr)
            name = os.path.basename(root)
            ver = name.replace("OpenFOAM-", "")
            out.append({"bashrc": os.path.join(root, "etc", "bashrc"), "root": root, "name": name,
                        "version": ver, "flavour": "esi"})
        return out
    pats = [
        "/usr/lib/openfoam/openfoam*/etc/bashrc",
        "/opt/openfoam*/etc/bashrc",
        "/opt/OpenFOAM*/etc/bashrc",
        "/opt/OpenFOAM/OpenFOAM-*/etc/bashrc",
        os.path.join(HOME, "OpenFOAM/OpenFOAM-*/etc/bashrc"),
        os.path.join(HOME, "openfoam*/etc/bashrc"),
        "/usr/local/openfoam*/etc/bashrc",
    ]
    seen = set()
    out = []
    for p in pats:
        for b in sorted(glob.glob(p)):
            rb = os.path.realpath(b)
            if rb in seen:
                continue
            seen.add(rb)
            root = os.path.dirname(os.path.dirname(b))
            name = os.path.basename(root)
            m = re.search(r"(v?\d{4}|\d+(?:\.\d+)?)$", name.replace("openfoam", "").replace("OpenFOAM-", ""))
            ver = m.group(1) if m else name
            flavour = "esi" if re.match(r"v?\d{4}$", ver) else "foundation"
            if flavour == "esi" and not ver.startswith("v"):
                ver = "v" + ver
            out.append({"bashrc": b, "root": root, "name": name, "version": ver, "flavour": flavour})
    # newest ESI first
    out.sort(key=lambda x: (x["flavour"] != "esi", x["version"]), reverse=False)
    esi = sorted([x for x in out if x["flavour"] == "esi"], key=lambda x: x["version"], reverse=True)
    other = [x for x in out if x["flavour"] != "esi"]
    return esi + other


def default_bashrc(settings=None):
    settings = settings or load_settings()
    inst = find_installations()
    if settings.get("foam_bashrc") and os.path.exists(settings["foam_bashrc"]) and \
            (not WINDOWS or any(os.path.normcase(x["bashrc"]) == os.path.normcase(settings["foam_bashrc"]) for x in inst)):
        return settings["foam_bashrc"]
    for x in inst:
        if x["version"] == "v2606":
            return x["bashrc"]
    return inst[0]["bashrc"] if inst else None


def msmpi_bin():
    """Directory holding mpiexec.exe + msmpi.dll (bundled portable MS-MPI or a system install), or None."""
    cands = [os.environ.get("MYFOAM_MSMPI", ""), os.environ.get("MSMPI_BIN", "")]
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    cands.append(os.path.join(pf, "Microsoft MPI", "Bin"))
    for d in cands:
        if d and os.path.isfile(os.path.join(d, "mpiexec.exe")):
            sysdll = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "msmpi.dll")
            if os.path.isfile(os.path.join(d, "msmpi.dll")) or os.path.isfile(sysdll):
                return d
    return None


def _win_env(bashrc):
    """Native Windows: build the OpenFOAM environment the way setEnvVariables-vXXXX.bat does."""
    root = os.path.dirname(os.path.dirname(bashrc))
    plat = os.path.join(root, "platforms")
    types = sorted(d for d in os.listdir(plat) if os.path.isdir(os.path.join(plat, d, "bin"))) if os.path.isdir(plat) else []
    wmo = next((t for t in types if t.endswith("Opt")), types[0] if types else "win64MingwDPInt32Opt")
    name = os.path.basename(root)                      # OpenFOAM-v2606
    ver = name.split("-", 1)[1] if "-" in name else name
    tp = ""
    for c in (os.path.join(os.path.dirname(root), "ThirdParty-" + ver), os.path.join(root, "ThirdParty")):
        if os.path.isdir(c):
            tp = c
            break
    user = os.environ.get("USERNAME", "user")
    env = {k: v for k, v in os.environ.items()}
    for k in list(env):
        if k.startswith(("WM_", "FOAM_")) or k in ("MPI_ARCH_PATH",):
            env.pop(k)
    appbin = os.path.join(plat, wmo, "bin")
    libbin = appbin            # mingw build: DLLs live next to the executables (Pstream variants in bin\dummy, bin\mpi)
    user_dir = os.path.join(HOME, "OpenFOAM", f"{user}-{ver}")
    mpi = msmpi_bin()
    env.update({
        "WM_PROJECT": "OpenFOAM", "WM_PROJECT_VERSION": ver, "WM_PROJECT_DIR": root,
        "WM_THIRD_PARTY_DIR": tp, "WM_OPTIONS": wmo, "WM_ARCH": "win64", "WM_COMPILER": "Mingw",
        "WM_PRECISION_OPTION": "DP", "WM_LABEL_SIZE": "32", "WM_COMPILE_OPTION": "Opt", "WM_OSTYPE": "MSwindows",
        "WM_PROJECT_USER_DIR": user_dir,
        "FOAM_ETC": os.path.join(root, "etc"), "FOAM_APPBIN": appbin, "FOAM_LIBBIN": libbin,
        "FOAM_SRC": os.path.join(root, "src"), "FOAM_APP": os.path.join(root, "applications"),
        "FOAM_SOLVERS": os.path.join(root, "applications", "solvers"),
        "FOAM_UTILITIES": os.path.join(root, "applications", "utilities"),
        "FOAM_TUTORIALS": os.path.join(root, "tutorials"),
        "FOAM_USER_APPBIN": os.path.join(user_dir, "platforms", wmo, "bin"),
        "FOAM_USER_LIBBIN": os.path.join(user_dir, "platforms", wmo, "lib"),
        "FOAM_SITE_APPBIN": os.path.join(root, "site", ver, "platforms", wmo, "bin"),
        "FOAM_SITE_LIBBIN": os.path.join(root, "site", ver, "platforms", wmo, "lib"),
        "FOAM_RUN": os.path.join(user_dir, "run"),
        "FOAM_SIGFPE": "true", "HOME": HOME,
        "WM_DIR": os.path.join(root, "wmake"),
    })
    tplib = os.path.join(tp, "platforms", wmo, "lib") if tp else ""
    # bundled build tools: MSYS2 subset (bash, make, sed …) + mingw64 GCC; tools\cmd holds wmake.cmd for dynamicCode
    tools = os.environ.get("MYFOAM_TOOLS", "")
    if tools and os.path.isfile(os.path.join(tools, "usr", "bin", "bash.exe")):
        env["MYFOAM_BASH"] = os.path.join(tools, "usr", "bin", "bash.exe")
        env["MYFOAM_RUNSH"] = os.path.join(tools, "myfoam-run.sh")
        # myfoam-run.sh routes tutorial changeDictionary calls through server/tutorialfix.py (regex workaround)
        env["MYFOAM_PYTHON"] = sys.executable
        env["MYFOAM_SERVER"] = os.path.dirname(os.path.abspath(__file__))
    else:
        tools = ""
    sys_path = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]

    def path_for(pstream):
        # serial runs use the dummy Pstream (no MPI needed); parallel runs swap in the MS-MPI one
        parts = [env["FOAM_USER_APPBIN"], env["FOAM_SITE_APPBIN"], appbin, env["FOAM_USER_LIBBIN"],
                 env["FOAM_SITE_LIBBIN"], os.path.join(libbin, pstream), libbin]
        if tplib:
            parts += [os.path.join(tplib, pstream), tplib]
        if pstream == "mpi" and mpi:
            parts.append(mpi)
        parts += [os.path.join(root, "bin"), os.path.join(root, "wmake")]
        if tools:
            parts += [os.path.join(tools, "cmd"), os.path.join(tools, "mingw64", "bin")]
        parts = [p for p in parts if os.path.isdir(p) or p in (env["FOAM_USER_APPBIN"], env["FOAM_USER_LIBBIN"])] + sys_path
        if tools:
            parts.append(os.path.join(tools, "usr", "bin"))
        return os.pathsep.join(parts)

    env["PATH"] = path_for("dummy")
    env["FOAM_MPI"] = "dummy"
    if mpi:
        env["MSMPI_BIN"] = mpi + "\\"
        env["MYFOAM_MPI_PATH"] = path_for("mpi")
    return env


def mpi_env(env):
    """Environment for an MPI (parallel) run: native Windows swaps in the MS-MPI Pstream library."""
    if WINDOWS and env.get("MYFOAM_MPI_PATH"):
        e = dict(env)
        e["PATH"] = env["MYFOAM_MPI_PATH"]
        e["FOAM_MPI"] = "msmpi"
        # busy-poll like OpenMPI does by default; MS-MPI's adaptive waiting costs ~15 ms per blocking call
        e.setdefault("MSMPI_PROGRESS_SPIN_LIMIT", "100000000")
        e.setdefault("MSMPI_DISABLE_SOCK", "1")        # one machine: shared memory, no TCP listeners
        return e
    return env


def capture_env(bashrc):
    """Source the OpenFOAM bashrc once and return the resulting environment."""
    with _lock:
        if bashrc in _env_cache:
            return _env_cache[bashrc]
        if WINDOWS:
            env = _win_env(bashrc)
            _env_cache[bashrc] = env
            return env
        cmd = f'source "{bashrc}" >/dev/null 2>&1; env -0'
        r = subprocess.run(["bash", "-c", cmd], capture_output=True, timeout=60)
        env = {}
        for item in r.stdout.split(b"\0"):
            if b"=" in item:
                k, v = item.split(b"=", 1)
                env[k.decode(errors="replace")] = v.decode(errors="replace")
        env.setdefault("HOME", HOME)
        env["FOAM_SIGFPE"] = env.get("FOAM_SIGFPE", "true")
        # make OpenMPI happy inside WSL / containers
        env.setdefault("OMPI_MCA_btl_vader_single_copy_mechanism", "none")
        env.setdefault("OMPI_MCA_rmaps_base_oversubscribe", "1")
        _env_cache[bashrc] = env
        return env


class FoamEnv:
    def __init__(self):
        self.reload()

    def reload(self):
        self.settings = load_settings()
        self.installations = find_installations()
        self.bashrc = default_bashrc(self.settings)
        self.env = capture_env(self.bashrc) if self.bashrc else dict(os.environ)
        self.version = self.env.get("WM_PROJECT_VERSION", "?")
        self.project_dir = self.env.get("WM_PROJECT_DIR", "")
        self.tutorials = self.env.get("FOAM_TUTORIALS", "")
        self.appbin = self.env.get("FOAM_APPBIN", "")
        self._apps = None
        os.makedirs(self.settings["cases_root"], exist_ok=True)

    @property
    def ok(self):
        return bool(self.bashrc and self.appbin and os.path.isdir(self.appbin))

    def apps(self):
        if self._apps is None:
            apps = set()
            for d in (self.appbin, self.env.get("FOAM_USER_APPBIN", ""), self.env.get("FOAM_SITE_APPBIN", "")):
                if d and os.path.isdir(d):
                    for f in os.listdir(d):
                        if WINDOWS:
                            if f.lower().endswith(".exe"):
                                apps.add(f[:-4])
                        else:
                            apps.add(f)
            self._apps = sorted(apps)
        return self._apps

    def which(self, prog):
        return shutil.which(prog, path=self.env.get("PATH", ""))

    def resolve(self, cmd, env=None):
        """Windows: CreateProcess searches the *parent's* PATH, so resolve argv[0] with the OpenFOAM PATH.
        Shell scripts (wmake, foamNewBC, Allrun …) run through the bundled sh."""
        if not WINDOWS or not cmd:
            return list(cmd)
        path = (env or self.env).get("PATH", "")
        exe = cmd[0]
        if os.path.isabs(exe) and os.path.isfile(exe):
            full = exe
        else:
            full = shutil.which(exe, path=path)
        if full and full.lower().endswith((".exe", ".bat", ".cmd", ".com")):
            return [full] + list(cmd[1:])
        script = full or shutil.which(exe, path=path, mode=os.F_OK)
        if not script:
            for d in path.split(os.pathsep):
                p = os.path.join(d, exe)
                if d and os.path.isfile(p):
                    script = p
                    break
        e = env or self.env
        if script and e.get("MYFOAM_BASH") and os.path.isfile(e.get("MYFOAM_RUNSH", "")):
            # bundled MSYS2 bash; the wrapper turns WM_*/FOAM_* into POSIX paths and puts make/g++ first
            return [e["MYFOAM_BASH"], e["MYFOAM_RUNSH"].replace("\\", "/"), script.replace("\\", "/")] + list(cmd[1:])
        sh = shutil.which("bash", path=path) or shutil.which("sh", path=path)
        if script and sh:
            return [sh, script.replace("\\", "/")] + list(cmd[1:])
        return [full or exe] + list(cmd[1:])

    def info(self):
        mpirun = (shutil.which("mpiexec", path=mpi_env(self.env).get("PATH", "")) if WINDOWS else None) or self.which("mpirun")
        return {
            "ok": self.ok,
            "version": self.version,
            "bashrc": self.bashrc,
            "projectDir": self.project_dir,
            "tutorials": self.tutorials,
            "installations": self.installations,
            "nproc": os.cpu_count() or 1,
            "mpirun": mpirun,
            "settings": self.settings,
            "wsl": "microsoft" in _uname().lower(),
            "native": WINDOWS,
            "distro": os.environ.get("WSL_DISTRO_NAME", "") or ("Windows (yerli)" if WINDOWS else ""),
            "numApps": len(self.apps()),
            "paraview": bool(self.which("paraview") or self.which("paraFoam")),
        }


def _uname():
    try:
        return " ".join(os.uname())
    except AttributeError:
        return ""


def win_path(path):
    """Translate a WSL path to a Windows path (\\\\wsl.localhost\\Distro\\...)."""
    if path.startswith("/mnt/") and len(path) > 6 and path[6] in "/":
        return path[5].upper() + ":\\" + path[7:].replace("/", "\\")
    if path.startswith("/mnt/") and len(path) == 6:
        return path[5].upper() + ":\\"
    distro = os.environ.get("WSL_DISTRO_NAME")
    if distro:
        return "\\\\wsl.localhost\\" + distro + path.replace("/", "\\")
    return path
