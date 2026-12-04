"""Remove personal details (home folder / user name, computer name) from text that leaves the computer:
exported zips, reports, diagnostics bundles.

OpenFOAM logs start with a banner that names the host and the full case path (e.g. C:/Users/<name>/myFoam/…), and
myFoam's own json files store absolute paths. scrub_text() replaces every spelling of the home folder with "~" and
the computer name with "<host>".
"""
from __future__ import annotations

import os
import re
import socket

_CACHE = {}


def _variants():
    if "v" in _CACHE:
        return _CACHE["v"]
    homes = set()
    for h in (os.path.expanduser("~"), os.environ.get("USERPROFILE"), os.environ.get("HOME")):
        if h and len(h) > 3:
            homes.add(os.path.normpath(h))
    pats = []
    for h in homes:
        fw = h.replace("\\", "/")
        pats.append(re.escape(h))
        pats.append(re.escape(fw))
        m = re.match(r"^([A-Za-z]):[\\/](.*)$", h)
        if m:   # C:\Users\x -> /c/Users/x (MSYS), /mnt/c/Users/x (WSL), c:/Users/x
            drive, rest = m.group(1), m.group(2).replace("\\", "/")
            pats.append(r"(?:/mnt)?/" + re.escape(drive.lower()) + "/" + re.escape(rest))
            pats.append(re.escape(drive.lower() + ":/" + rest))
            pats.append(re.escape(drive.lower() + ":\\" + m.group(2)))
            pats.append(re.escape(h.replace("\\", "\\\\")))   # JSON-escaped backslashes
    pats.sort(key=len, reverse=True)
    rx = re.compile("|".join(pats), re.IGNORECASE) if pats else None
    host = (socket.gethostname() or "").split(".")[0]
    hrx = None
    if len(host) >= 3:
        # always in OpenFOAM's banner ("Host   : NAME"); elsewhere only distinctive names (DESKTOP-1A2B3C), so a
        # host called e.g. "server" doesn't rewrite ordinary words
        bare = r"|\b" + re.escape(host) + r"\b" if (len(host) >= 6 and re.search(r"[\d-]", host)) else ""
        hrx = re.compile(r"(?<=Host)(\s*:\s*)" + re.escape(host) + r"\b" + bare, re.IGNORECASE)
    _CACHE["v"] = (rx, hrx)
    return _CACHE["v"]


def scrub_text(s):
    rx, hrx = _variants()
    if rx:
        s = rx.sub("~", s)
    if hrx:
        s = hrx.sub(lambda m: (m.group(1) or "") + "<host>", s)
    return s


def scrub_bytes(data):
    """Scrub a text file's bytes; binary data (NUL bytes) is returned unchanged."""
    if b"\x00" in data[:8192]:
        return data
    try:
        txt = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    out = scrub_text(txt)
    return out.encode("utf-8") if out != txt else data


TEXT_LIMIT = 32 << 20   # larger files (big ASCII fields) are copied unchanged


def zip_write(z, path, arcname):
    """ZipFile.write with personal details removed from text files."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size <= TEXT_LIMIT:
        with open(path, "rb") as f:
            data = f.read()
        clean = scrub_bytes(data)
        if clean is not data:
            z.writestr(arcname, clean)
            return
    z.write(path, arcname)
