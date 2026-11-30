# myFoam

**A lightweight, complete web interface for OpenFOAM® v2606 — draw, mesh, set up, run, post-process and debug
CFD cases from one window. On Windows it runs out of the box: no WSL, no OpenFOAM installation, no admin rights.**

[Türkçe](README.tr.md) · [Changelog](CHANGELOG.md) · [Notices](NOTICE.md) · [Security](SECURITY.md) ·
User manual: [English](docs/manual/myFoam-Manual-EN.docx) / [Türkçe](docs/manual/myFoam-Kilavuz-TR.docx)

![CAD panel: Ahmed body in a wind tunnel](docs/screenshots/en/01-cad.png)

> The interface is available in **Turkish and English**: the **EN** / **TR** button in the top bar switches the
> language at any time.

## What it does

| Step | In myFoam |
|---|---|
| **CAD** | Parametric solids (box, cylinder, sphere, cone, torus, pipe, wedge, bend, extruded/revolved profile, STL import), boolean union / subtract / intersect, patterns, transforms. Name faces by clicking them in 3D; names become mesh patches. Flow-domain (wind tunnel / channel) wizard. Exports closed, multi-region STL. |
| **Geometry** | STL/OBJ/VTK import, closedness and normal checks, unit conversion, surfaceCheck / surfaceFeatureExtract. |
| **Mesh** | blockMesh and snappyHexMesh wizards (refinement levels, layers from a target y+, `locationInMesh` by clicking in 3D), mesh import from Fluent/Gmsh/STAR/…, checkMesh with bad cells shown in 3D, cell-count estimate before meshing, automatic **y+ report** after every meshing job. |
| **Physics** | 20+ solver templates, laminar/RAS/LES models, transport and thermophysical properties, MRF, porosity, fvOptions. Switching solver or model keeps your boundary conditions. |
| **Conjugate heat transfer (CHT)** | Fluid and solid regions solved together (`chtMultiRegionSimpleFoam`, `chtMultiRegionFoam`): region list with materials and heat sources, cell zones from topoSet / snappyHexMesh seed points / imported meshes, one-click split into regions, thermally coupled interfaces, a region selector for every setup panel, temperature across all regions on one colour scale. OpenFOAM's CHT tutorials run as is. |
| **Boundary / initial conditions** | Assign roles (velocity inlet, pressure outlet, wall, slip, symmetry…) and every field's BCs are generated; 65 BC types; physics checks with one-click fixes; turbulence calculator. |
| **Numerics / control** | Annotated fvSchemes / fvSolution editors with presets, 28 function-object templates, parallel decomposition. |
| **Run** | Serial or MPI-parallel runs with live residuals, Courant number and remaining time; pre-flight check; "write and stop"; convergence verdict. |
| **Results** | WebGL viewer: fields on surfaces, slices, clips, vectors, streamlines and iso-surfaces (computed by OpenFOAM), probes, line plots, statistics, engineering summary (flow balance, pressure drop, y+, Cd/Cl), VTK/EnSight export. |
| **Diagnostics** | Own debugging engine: reads logs and dictionaries, explains the error in plain language, points to the file, line, patch and 3D location, and fixes it in one click when possible. |
| **Compiler** | Write your own boundary conditions, function objects and solvers (wmake projects) and coded entries — also on Windows, with g++ errors mapped back to your code. |

Lossless editing: forms change only the entry you edit inside OpenFOAM dictionaries; comments, `#include` and
`$macro` lines stay, and every file is backed up before it is changed.

## Screenshots

| | |
|---|---|
| ![snappyHexMesh wizard](docs/screenshots/en/02-snappy-wizard.png) | ![Mesh and y+ report](docs/screenshots/en/03-mesh-yplus.png) |
| ![Boundary conditions](docs/screenshots/en/04-boundary.png) | ![Live run](docs/screenshots/en/05-run.png) |
| ![Pressure and velocity](docs/screenshots/en/06-results.png) | ![Streamlines](docs/screenshots/en/07-streamlines.png) |
| ![Engineering summary](docs/screenshots/en/08-engineering.png) | ![Diagnostics](docs/screenshots/en/09-diagnostics.png) |
| ![Conjugate heat transfer: heated block in an air channel](docs/screenshots/en/11-cht.png) | ![Compiler](docs/screenshots/en/10-compiler.png) |

## Download and run (Windows 10/11, 64-bit)

1. Download `myFoam-<version>-windows.zip` from the [Releases](../../releases) page (~430 MB, ~1.5 GB unpacked).
2. Extract it anywhere (a path without spaces, e.g. `C:\myFoam`, is best for the compiler).
3. Run `myFoam.exe`.

Everything is inside the folder (`runtime\`): OpenFOAM v2606 (OpenCFD's official Windows build), an embedded
Python with numpy, Microsoft MPI for parallel runs, and MSYS2/GCC for compiling your own code. The first start
can take ~30–60 s while Windows Defender scans the files; later starts take a few seconds. Windows may show an
"unknown publisher" warning because the exe is not code-signed: *More info → Run anyway*.

Your data: cases in `%USERPROFILE%\myFoam\cases`, settings in `%USERPROFILE%\.myfoam`. To uninstall, delete
the folder (and optionally `%LOCALAPPDATA%\myFoam`).

## Run from source

The server is plain Python 3 (standard library + numpy); the UI is plain JavaScript ES modules — no build step,
no CDN, no npm packages.

**Linux or WSL with OpenFOAM v2606 installed** (`/usr/lib/openfoam/openfoam2606`, or set it in Settings):

```bash
sudo apt install python3 python3-numpy
./start.sh 8642          # then open http://localhost:8642
```

**Windows, native:** take the `runtime\` folder from a release and start the server from this checkout:

```bat
tools\dev-native.cmd 8643 C:\myFoam\runtime
```

**Windows launcher:** `powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1` builds `myFoam.exe` with
the C# compiler that ships with Windows (.NET Framework 4); the app files are embedded in the exe.
`tools\build_release.ps1` assembles the release folder and zip, `tools\native\build_runtime.ps1` rebuilds the
runtime from the official downloads (checksums are verified).

The server listens on `127.0.0.1` only and rejects requests whose `Host`/`Origin` is not local.

## Project layout

```
server/      HTTP + JSON API, OpenFOAM dictionary parser/writer, mesh and field readers (numpy),
             job runner, log parser, diagnostics, templates, CAD/STL tools, compiler helpers
web/         index.html, css/, js/ (panels, WebGL viewer, plots, editor, CAD kernel)
tools/       Windows launcher (C#), build and release scripts, native runtime build, WSL distro builder
tests/       parser, mesh, template-to-solver, API, CAD kernel and results tests
docs/        manuals and screenshots
```

A detailed technical reference (in Turkish) is in [docs/REFERANS.md](docs/REFERANS.md).

## Tests

```bash
python3 tests/make_testcases.py      # copies a few OpenFOAM tutorials into ~/myFoam/testcases
python3 tests/test_foamdict_unit.py
python3 tests/test_api_smoke.py      # starts its own server
python3 tests/test_cht.py            # conjugate heat transfer end to end (starts its own server)
node tests/cad/test_kernel.mjs
```

On Windows, `tools\test-native.ps1 -Sandbox <dir> -Port <port> tests\test_x.py …` runs tests with the bundled
runtime in an isolated home folder. The full list is in [docs/REFERANS.md](docs/REFERANS.md#testler).

## License

**myFoam's own code is in the public domain** ([The Unlicense](LICENSE)). The author does not license it and
sets no conditions: anyone may download, use, modify, rename and redistribute it — privately or commercially,
with or without changes — as they wish. Attribution is appreciated but not required. It comes with **no
warranty**; check CFD results before relying on them.

Third-party components in the Windows package (OpenFOAM, Python, numpy, MS-MPI, MSYS2/GCC) keep their own
licences — see [NOTICE.md](NOTICE.md).

This offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the OpenFOAM software
via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks.

## Author

Salih Said ÇATALBAŞ — saidcatalbas@gmail.com
