"""Remove tutorial cases and application sources whose file paths are too long for Windows.

Windows tools (Explorer's zip extraction, Python without the LongPathsEnabled policy …) fail beyond
260 characters. The release folder can be unpacked anywhere (C:\\Users\\<name>\\Downloads\\…), so files
deeper than LIMIT characters below runtime\\ are dropped as whole units: a tutorial case
(tutorials/<area>/<solver>/<case>) or an application (applications/<solvers|utilities>/<group>/<app>).
Headers in src\\**\\lnInclude are never removed (needed for compiling), only reported; an original-layout
source directory under src\\ (kept for cloning boundary conditions) is removed as a whole.

    python prune_long_paths.py <runtime-dir> [limit=150]
"""
import os
import shutil
import sys


def long_name(p):
    p = os.path.abspath(p)
    return p if p.startswith("\\\\?\\") else "\\\\?\\" + p


def main():
    rt = os.path.abspath(sys.argv[1])
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    units = {}
    worst = {}
    for dirpath, dirs, files in os.walk(long_name(rt)):
        for f in files:
            full = os.path.join(dirpath, f)[4:]
            rel = os.path.relpath(full, rt)
            if len(rel) <= limit:
                continue
            parts = rel.split(os.sep)
            unit = None
            for top, marker in (("tutorials", "system"), ("applications", "Make")):
                if top not in parts:
                    continue
                i = parts.index(top)
                # smallest enclosing unit: a case (has system/) or an application (has Make/)
                for j in range(len(parts) - 1, i + 1, -1):
                    cand = os.sep.join(parts[:j])
                    if os.path.isdir(long_name(os.path.join(rt, cand, marker))):
                        unit = cand
                        break
                if unit is None:
                    unit = os.sep.join(parts[: min(len(parts) - 1, i + 5)])
                break
            if unit is None and "src" in parts and "lnInclude" not in parts and "Make" not in parts:
                # original-layout source dir (boundary condition kept for cloning): only that directory
                unit = os.sep.join(parts[:-1])
            if unit:
                units[unit] = units.get(unit, 0) + 1
            else:
                worst[rel] = len(rel)
    removed = 0
    for unit, n in sorted(units.items()):
        target = os.path.join(rt, unit)
        if os.path.isdir(target):
            shutil.rmtree(long_name(target))
            removed += 1
            print(f"silindi ({n} uzun yol): {unit}")
    for rel, n in sorted(worst.items(), key=lambda x: -x[1])[:10]:
        print(f"UYARI kaldı ({n}): {rel}")
    longest = 0
    for dirpath, dirs, files in os.walk(long_name(rt)):
        for f in files:
            longest = max(longest, len(os.path.relpath(os.path.join(dirpath, f)[4:], rt)))
    print(f"{removed} birim silindi; runtime içindeki en uzun yol artık {longest} karakter")


if __name__ == "__main__":
    main()
