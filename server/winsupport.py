"""Native Windows adjustments (no effect on Linux/WSL).

myFoam's server was written for Linux; on Windows it runs with the bundled mingw OpenFOAM build.
Imported first by app.py:
  * text files are read/written as UTF-8 (Turkish text, OpenFOAM files) instead of the ANSI code page
    (myFoam.exe also starts Python with -X utf8),
  * text files are written with LF line endings (OpenFOAM/Linux style, stable diffs),
  * relative paths use '/' (the UI and the case/tutorial/postProcessing listings expect POSIX-style
    relative paths; Windows APIs accept '/' as a separator).
"""

from __future__ import annotations

import os
import sys

WINDOWS = os.name == "nt"


def apply():
    if not WINDOWS:
        return
    import builtins
    import ntpath

    _open = builtins.open

    def _open_lf(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        if newline is None and "b" not in mode and any(c in mode for c in "wax+"):
            newline = "\n"
        if encoding is None and "b" not in mode:
            encoding = "utf-8"
        return _open(file, mode, buffering, encoding, errors, newline, closefd, opener)

    builtins.open = _open_lf

    _relpath = ntpath.relpath

    def _relpath_posix(path, start=None):
        return _relpath(path, start).replace("\\", "/")

    ntpath.relpath = _relpath_posix
    os.path.relpath = _relpath_posix
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


apply()
