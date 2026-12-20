"""polyMesh readers (server/polymesh.py) on the ways OpenFOAM and cfMesh write a mesh: faces as ascii faceList,
binary faceCompactList (blockMesh, snappyHexMesh) or binary faceList (cfMesh: each face as "k(" + k binary labels +
")"), with 32- and 64-bit labels; neighbour with one entry per face and -1 for boundary faces (cfMesh). No OpenFOAM
needed.

    py -3 tests/test_polymesh_unit.py
"""
from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import polymesh as PM  # noqa: E402

FAILS = []


def check(cond, msg):
    if cond:
        print("ok:", msg)
    else:
        print("FAIL:", msg)
        FAILS.append(msg)


def header(fmt, cls, label=32):
    arch = f'    arch        "LSB;label={label};scalar=64";\n' if fmt == "binary" else ""
    return (f"FoamFile\n{{\n    version     2.0;\n    format      {fmt};\n{arch}    class       {cls};\n"
            f"    location    \"constant/polyMesh\";\n    object      faces;\n}}\n"
            "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n\n").encode()


def ascii_face_list(faces):
    body = f"\n{len(faces)}\n(\n" + "".join(f"{len(f)}({' '.join(map(str, f))})\n" for f in faces) + ")\n"
    return header("ascii", "faceList") + body.encode()


def binary_face_list(faces, label=32):
    fmt = "<%di" if label == 32 else "<%dq"
    out = bytearray(header("binary", "faceList", label) + f"\n{len(faces)}\n(\n".encode())
    for f in faces:
        out += f"\n{len(f)}\n(".encode() + struct.pack(fmt % len(f), *f) + b")\n"
    return bytes(out + b")\n\n")


def binary_compact(faces, label=32):
    fmt = "<%di" if label == 32 else "<%dq"
    offs = [0]
    for f in faces:
        offs.append(offs[-1] + len(f))
    verts = [v for f in faces for v in f]
    return (header("binary", "faceCompactList", label)
            + f"\n{len(offs)}\n(".encode() + struct.pack(fmt % len(offs), *offs) + b")\n"
            + f"\n{len(verts)}\n(".encode() + struct.pack(fmt % len(verts), *verts) + b")\n")


def two_cell_mesh(d, neighbour_full_length):
    """Two unit hexes along x: face 0 internal (owner 0 → neighbour 1), faces 1..10 a 'walls' patch. With
    neighbour_full_length the neighbour list has one entry per face, -1 for boundary faces (cfMesh writes it so)."""
    os.makedirs(d, exist_ok=True)
    P = [(i, j, k) for k in (0, 1) for j in (0, 1) for i in (0, 1, 2)]
    idx = {p: n for n, p in enumerate(P)}

    def quad(axis, val, lo, cell_centre):
        a, b = [ax for ax in range(3) if ax != axis]
        pts = []
        for ua, ub in ((0, 0), (1, 0), (1, 1), (0, 1)):
            p = [0, 0, 0]
            p[axis], p[a], p[b] = val, lo[a] + ua, lo[b] + ub
            pts.append(tuple(p))
        # outward (away from cell_centre) by the right-hand rule
        p0, p1, p2 = pts[0], pts[1], pts[2]
        n = [(p1[1] - p0[1]) * (p2[2] - p0[2]) - (p1[2] - p0[2]) * (p2[1] - p0[1]),
             (p1[2] - p0[2]) * (p2[0] - p0[0]) - (p1[0] - p0[0]) * (p2[2] - p0[2]),
             (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])]
        fc = [sum(p[i] for p in pts) / 4 for i in range(3)]
        if sum(n[i] * (fc[i] - cell_centre[i]) for i in range(3)) < 0:
            pts.reverse()
        return [idx[p] for p in pts]

    faces, owner = [quad(0, 1, (1, 0, 0), (0.5, 0.5, 0.5))], [0]
    for c, x0 in ((0, 0), (1, 1)):
        cc = (x0 + 0.5, 0.5, 0.5)
        for axis, val in ((0, x0), (0, x0 + 1), (1, 0), (1, 1), (2, 0), (2, 1)):
            if axis == 0 and val == 1:
                continue                                   # the internal face
            faces.append(quad(axis, val, (x0, 0, 0), cc))
            owner.append(c)
    neighbour = [1] + ([-1] * 10 if neighbour_full_length else [])

    def put(name, cls, body):
        with open(os.path.join(d, name), "wb") as f:
            f.write(header("ascii", cls).replace(b"object      faces", b"object      " + name.encode()) + body.encode())

    put("points", "vectorField", f"\n{len(P)}\n(\n" + "".join(f"({x} {y} {z})\n" for x, y, z in P) + ")\n")
    put("faces", "faceList", f"\n{len(faces)}\n(\n" + "".join(f"4({' '.join(map(str, f))})\n" for f in faces) + ")\n")
    put("owner", "labelList", f"\n{len(owner)}\n(\n" + "\n".join(map(str, owner)) + "\n)\n")
    put("neighbour", "labelList", f"\n{len(neighbour)}\n(\n" + "\n".join(map(str, neighbour)) + "\n)\n")
    put("boundary", "polyBoundaryMesh", "\n1\n(\n    walls\n    {\n        type wall;\n        nFaces 10;\n"
                                        "        startFace 1;\n    }\n)\n")


def main():
    tmp = tempfile.mkdtemp(prefix="mf-pmu-")
    try:
        # neighbour written with one entry per face (-1 = boundary face), as cfMesh does: OpenFOAM counts the
        # internal faces up to the first negative entry (polyMesh::initMesh)
        for full in (False, True):
            d = os.path.join(tmp, f"pm{int(full)}")
            two_cell_mesh(d, full)
            what = "neighbour with -1 for boundary faces" if full else "neighbour of internal faces"
            try:
                m = PM.Mesh(d)
                cc = m.cell_centres().round(9).tolist()
                check(m.nInternal == 1 and m.nCells == 2 and len(m.neighbour) == 1
                      and cc == [[0.5, 0.5, 0.5], [1.5, 0.5, 0.5]],
                      f"mesh, {what}: 1 internal face, 2 cells, centres {cc}")
            except Exception as e:  # noqa
                check(False, f"mesh, {what}: {type(e).__name__}: {e}"[:300])
        quads = [[2, 4, 5, 3], [2, 18, 20, 4], [3, 5, 21, 19], [40, 41, 42, 43]]
        mixed = [[0, 1, 2], [3, 4, 5, 6], [7, 8, 9, 10, 11, 12], [41, 40, 0], [5, 6, 7, 8]]
        # a label whose bytes are ")" (41), "(" (40) or digits must not end a face early
        cases = [("ascii faceList, quads", ascii_face_list(quads), quads),
                 ("ascii faceList, mixed", ascii_face_list(mixed), mixed),
                 ("binary faceCompactList", binary_compact(mixed), mixed),
                 ("binary faceList, quads", binary_face_list(quads), quads),
                 ("binary faceList, mixed sizes", binary_face_list(mixed), mixed),
                 ("binary faceList, 64-bit labels", binary_face_list(mixed, 64), mixed),
                 ("binary faceList, empty", binary_face_list([]), [])]
        for name, data, faces in cases:
            p = os.path.join(tmp, "faces")
            with open(p, "wb") as f:
                f.write(data)
            try:
                offs, verts = PM.read_faces(p)
                got = [verts[offs[i]:offs[i + 1]].tolist() for i in range(len(offs) - 1)]
                check(got == faces, f"{name}: {len(faces)} faces")
            except Exception as e:  # noqa
                check(False, f"{name}: {type(e).__name__}: {e}"[:300])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nALL OK")
    sys.exit(1 if FAILS else 0)
