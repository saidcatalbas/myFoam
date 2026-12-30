# myFoam

**A lightweight, complete web interface for OpenFOAM® v2606 — draw, mesh, set up, run, post-process and debug
CFD cases from one window. On Windows it runs out of the box: no WSL, no OpenFOAM installation, no admin rights.**

[Türkçe](README.tr.md) · [Changelog](CHANGELOG.md) · [Notices](NOTICE.md) · [Security](SECURITY.md) ·
User manual: English ([PDF](docs/manual/myFoam-Manual-EN.pdf), [Word](docs/manual/myFoam-Manual-EN.docx)) / Türkçe ([PDF](docs/manual/myFoam-Kilavuz-TR.pdf), [Word](docs/manual/myFoam-Kilavuz-TR.docx))

![CAD panel: Ahmed body in a wind tunnel](docs/screenshots/en/01-cad.png)

> The interface defaults to **English** and **light theme**, and is available in **English, Turkish, German, Spanish
> and Chinese** (plus matte dark mode) from the top bar. Guided tours (the **Guide** button) walk you through each panel.

## What it does

| Step | In myFoam |
|---|---|
| **Simulation Dictation (AI & Voice)** | Open **Dictate** (`Ctrl+K`) and describe a CFD or multi-layer CHT simulation in Turkish or English by typing or speaking (browser microphone or local Whisper STT). Connects strictly on demand to local/OpenAI-compatible models (**Ollama**, **LM Studio**, **Bionic**, **`llama-server` / GGUF**). Validates every plan against `myfoam.plan.v1` (`server/aispec.py`), exposes any omitted parameters as editable assumptions, then deterministically builds multi-region 3D/2D CAD, meshes in parallel, sets BCs across all regions, runs OpenFOAM, and generates engineering metrics (`T_out`, `Δp`, `Q`, `Cd/Cl`) + HTML/DOCX reports. Includes a fine-tuned local Qwen3-8B GGUF model ([Hugging Face](https://huggingface.co/saidcatalbas/myfoam-qwen3-8b-gguf)) and the Phase 2 SFT+GRPO training & benchmark toolkit (`tools/ai_train/`). |
| **CAD** | One *Add* menu for everything that creates geometry, and next to it only the operations that fit the selection; a **Steps** list (geometry → flow domain → face names → *Send to mesh*) shows what is left and takes the model to the snappyHexMesh wizard in one click. 2D sketches on the XY / XZ / YZ planes or on a body face (with projected face reference edges; lines, arcs, circles, rectangles, **slots, ellipses**, polygons, splines; fillet, chamfer, trim, mirror, offset; snapping, typed coordinates, DXF and point-list import) with **dimensions and geometric constraints** (horizontal, vertical, coincident, parallel, perpendicular, tangent, equal, concentric, symmetric, fixed…; degrees of freedom shown, change a dimension and the solids follow) turned into solids by extrude (with draft), revolve, **auto-aligned sweep** and **hollow / smooth loft**. Parametric solids (box, cylinder, sphere, cone, torus, pipe, wedge, bend, direct STL/OBJ/VTK upload) and **ready CFD shapes** with their faces named (NACA airfoil with optional finite trailing edge, straight pipe, T / Y-junction, venturi / nozzle, **circle ↔ rectangle transition / diffuser**, **manifold**, **helical coil**, finned heat sink), boolean union / subtract / intersect, patterns, transforms, **3D fillets and chamfers** on edges picked in 3D, **3D shell** (hollow inward or wrap outward for CHT pipe walls, with 3D open-face picking), **3D mirror** (optionally merging with the original) and **align / flush**. Name faces by clicking them in 3D; names become mesh patches. **Named parameters** (`D = 0.1`) and expressions (`D/2`) in every dimension box and sketch dimension; a **measure tool** (distance, edge, face area, angle, body size, clearance). Flow-domain (wind tunnel / channel) wizard; the domain **follows the body** when it changes size. **Zone bodies**: give a body a refinement, rotating (MRF) or porous role and *Send to mesh* sets up `refinementRegions`, the cellZone (`topoSet`), `MRFProperties` and the porosity entry in `fvOptions`. **2D cases**: a 2D flow domain (or a sketch extruded as one) is meshed one cell thick — snappyHexMesh, then extrudeMesh, with `front` / `back` set to `empty` in the mesh and the fields. Exports closed, multi-region STL. **Split into regions**: nested or touching bodies (a pipe wall and the fluid inside it) are kept as separate fluid and solid regions and exported as a multi-region (CHT) case in one step. |
| **Geometry** | STL/OBJ/VTK import, closedness and normal checks, unit conversion, surfaceCheck / surfaceFeatureExtract. |
| **Mesh** | blockMesh and snappyHexMesh wizards (refinement levels, layers from a target y+, `locationInMesh` by clicking in 3D), cfMesh (cartesianMesh, tetMesh, pMesh; in the Windows package too), mesh import from Fluent/Gmsh/STAR/…, checkMesh with bad cells shown in 3D, cell-count estimate before meshing, automatic **y+ report** after every meshing job. A region wizard meshes multi-region CAD models, splits the mesh and checks that every region and interface came out. |
| **Starter cases** | Ready, parameterised cases that mesh and run in one click: stirred tank with a sliding (AMI) rotor, oscillating and overset cylinders, a spring-mounted cylinder in vortex-induced vibration (6-DoF), particle-laden channel (MPPICFoam), methane–air counterflow flame (reactingFoam), cavitating venturi, condensation on a cold wall. |
| **Physics** | 20+ solver templates, laminar/RAS/LES models, transport and thermophysical properties, MRF, porosity, fvOptions. Moving meshes (solid-body rotation and oscillation, AMI, overset, mesh deformation, 6-DoF bodies), Lagrangian particle clouds, combustion and chemistry, cavitation and phase change, each with its own form. Switching solver or model keeps your boundary conditions. |
| **Conjugate heat transfer (CHT)** | Fluid and solid regions solved together (`chtMultiRegionSimpleFoam`, `chtMultiRegionFoam`): region list with materials and heat sources, cell zones from topoSet / snappyHexMesh seed points / imported meshes, one-click split into regions, thermally coupled interfaces, a region selector for every setup panel, temperature across all regions on one colour scale, thermal radiation (fvDOM / P1) with per-surface emissivity. Results: energy balance with a verdict, heat through every wall and interface, heat transfer coefficient h and Nusselt number, hottest point, wall heat flux in 3D. OpenFOAM's CHT tutorials run as is. |
| **Boundary / initial conditions** | Assign roles (velocity inlet, pressure outlet, wall, slip, symmetry…) and every field's BCs are generated; 65 BC types; physics checks with one-click fixes; turbulence calculator. |
| **Numerics / control** | Annotated fvSchemes / fvSolution editors with presets, 28 function-object templates, parallel decomposition. |
| **Run** | Serial or MPI-parallel runs with live residuals, Courant number and remaining time; pre-flight check; "write and stop"; convergence verdict. |
| **Results** | WebGL viewer: fields on surfaces, slices, clips, vectors, streamlines and iso-surfaces (computed by OpenFOAM), particles, moving meshes, probes, line plots, statistics, engineering summary (flow balance, pressure drop, y+, Cd/Cl), Cp / Cf along a surface cut, signal spectrum (FFT, Strouhal number), GIF / WebM animation export, VTK/EnSight export. |
| **Post-processing functions** | A catalogue of OpenFOAM function objects run with `postProcess` or `<solver> -postProcess` from a form: derived fields (vorticity, Q, λ2, gradients, Courant/Péclet numbers, total and static pressure, Cp), wall quantities (y+, wall shear stress, heat flux), forces and coefficients, surface and volume statistics, pressure drop, probes, line and surface sampling, streamlines, iso-surfaces and cutting planes; for a time range, in parallel and per CHT region. Tables are plotted and fields open in Results. |
| **Studies** | Parametric studies (any boundary value, viscosity, heat power, mesh size, dictionary entry or a **CAD model parameter** — the geometry is rebuilt and re-meshed for every value; full factorial or one at a time) run as variant copies, with a result table and plots. Mesh independence with the Grid Convergence Index (Celik et al. 2008). Side-by-side comparison of 2–4 cases. |
| **Report** | One-click HTML and Word (DOCX) report: case setup, mesh, convergence, engineering summary, charts and 3D views with captions. |
| **Validation** | Seven classic benchmark cases (lid-driven cavity vs. Ghia et al., Poiseuille, Blasius, cylinder Strouhal number, backward-facing step, composite wall) that build, run and compare themselves with the published data. |
| **Remote runs** | Send a case to a Linux workstation or HPC cluster over SSH (key login only), with or without SLURM / PBS; follow residuals and logs, then download the results. |
| **History** | Snapshots of a case's set-up, taken by hand or automatically before risky operations (template rewrite, solver or model switch, region changes); see what changed and restore all or some files. |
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
| ![Starter cases](docs/screenshots/en/12-starters.png) | ![Particle-laden channel (MPPICFoam)](docs/screenshots/en/13-particles.png) |
| ![Mesh independence (GCI)](docs/screenshots/en/14-gci.png) | ![Validation: lid-driven cavity, Re = 100](docs/screenshots/en/15-validation.png) |
| ![CHT energy balance and heat transfer coefficient](docs/screenshots/en/16-cht-balance.png) | ![Sketch editor: side profile of the Ahmed body](docs/screenshots/en/17-cad-sketch.png) |
| ![Solid from two extruded sketches](docs/screenshots/en/18-cad-solid.png) | ![Post-processing functions](docs/screenshots/en/19-post.png) |

## Download and run (Windows 10/11, 64-bit)

1. Download `myFoam-<version>-windows.zip` from the [Releases](../../releases) page (~430 MB, ~1.5 GB unpacked).
2. Extract it anywhere (a path without spaces, e.g. `C:\myFoam`, is best for the compiler).
3. Run `myFoam.exe`.

Everything is inside the folder (`runtime\`): OpenFOAM v2606 (OpenCFD's official Windows build), an embedded
Python with numpy, Microsoft MPI for parallel runs, cfMesh (built for Windows by myFoam) and MSYS2/GCC for
compiling your own code. The first start
can take ~30–60 s while Windows Defender scans the files; later starts take a few seconds. Windows may show an
"unknown publisher" warning because the exe is not code-signed: *More info → Run anyway*.

Your data: cases in `%USERPROFILE%\myFoam\cases`, settings in `%USERPROFILE%\.myfoam`. To uninstall, delete
the folder (and optionally `%LOCALAPPDATA%\myFoam`).

### Optional local AI model (Simulation Dictation)

myFoam ships without any bundled weights and uses **0 MB VRAM** at launch. If you want to use the fine-tuned
TR/EN Simulation Dictation model locally (`myfoam-qwen3-8b-q4_k_m.gguf`, 4.68 GiB, 95.0% held-out benchmark
accuracy), download it from [Hugging Face](https://huggingface.co/saidcatalbas/myfoam-qwen3-8b-gguf) or pull it
directly with Ollama:

```bash
ollama run hf.co/saidcatalbas/myfoam-qwen3-8b-gguf:Q4_K_M
```

Then open **Dictate** (`Ctrl+K`) → **Settings** and point myFoam at your local Ollama / LM Studio / Bionic /
`llama-server` endpoint.

## Updates

myFoam never goes online by itself. **Settings → Check for updates** asks GitHub for the latest release only
when you press it and shows the release notes. In the Windows package, **Download and install** then fetches the
new `myFoam.exe` next to the current one, checks its size and the SHA-256 digest GitHub publishes for the file
(no digest or a wrong one: nothing is installed), swaps it in (the old exe is kept as `myFoam.old.exe` until the
next start) and restarts myFoam. Your cases and settings are not touched.

By hand: every release also publishes the plain `myFoam.exe` (and `SHA256SUMS.txt`). Most updates change only
that file — download it from the [Releases](../../releases) page and replace the `myFoam.exe` in your myFoam
folder. Small fixes the `runtime\` folder needs travel inside the exe and are applied at its first start (the
runtime overlay, recorded in `runtime\.overlay-version`). When a release needs a new runtime (e.g. a new
OpenFOAM), its notes say so and the updater points you to the full zip instead. `MYFOAM_UPDATE_URL` points the
check at another release feed (a mirror; https only).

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

The server listens on `127.0.0.1` only, rejects requests whose `Host`/`Origin` is not local and, on a computer
shared by several users, refuses connections that come from another Windows/Linux user account.

## Docker (Linux, macOS)

The image holds Ubuntu 24.04, OpenFOAM v2606 from OpenCFD's apt repository and the myFoam server; the UI opens
in your own browser.

```bash
docker build -t myfoam .
docker run --rm -p 127.0.0.1:8642:8642 -v myfoam:/root/myFoam myfoam     # then open http://localhost:8642
```

- **Publish the port on `127.0.0.1` only**, as above. The API runs solvers and compiles code and has no login;
  `-p 8642:8642` would offer it to your whole network.
- Inside the container the server listens on `0.0.0.0`. myFoam allows that only when `MYFOAM_CONTAINER=1` is set
  (the image does) *and* it really runs in a container (`/.dockerenv` or `/run/.containerenv`). The
  `Host`/`Origin`/CSRF checks stay: open the UI as `http://localhost:<port>`, with the same port number outside
  and inside (another port: `-p 127.0.0.1:9000:9000 -e MYFOAM_PORT=9000`).
- The volume `/root/myFoam` keeps cases, source projects and settings. Add `-v myfoam-libs:/root/OpenFOAM` to keep
  the libraries and solvers you compile, and `--shm-size=2g` for bigger parallel runs.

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
python3 tests/test_validation.py     # benchmark cases against published data (a few minutes)
node tests/cad/test_kernel.mjs
node tests/cad/test_constraints.mjs  # sketch constraint solver
node tests/cad/test_fillet.mjs       # 3D fillets and chamfers
node tests/cad/test_workflow.mjs     # CAD panel: actions for the selection, steps to mesh
node tests/cad/test_shapes.mjs       # ready CFD shapes, 2D flow domains
python3 tests/test_mesh2d.py --unit  # 2D mesh set-up
python3 tests/test_cad_2d.py         # 2D case from CAD end to end (starts its own server)
node tests/cad/test_measure.mjs      # measure tool
node tests/cad/test_params.mjs       # model parameters and expressions, body-following flow domain
node tests/cad/test_zones.mjs        # zone bodies (refinement / MRF / porous) and the export package
python3 tests/test_cadzones.py       # zone bodies in the case: dictionaries, topoSet, cellZones (--unit: no OpenFOAM)
python3 tests/test_study_cad.py      # Parametric Study with a CAD parameter (--unit: no OpenFOAM)
python3 tests/test_build_cfmesh.py --unit  # cfMesh build script for the Windows package (no OpenFOAM)
python3 tests/test_cfmesh.py         # cfMesh end to end: meshDict, each mesher + checkMesh (SKIP without cfMesh)
python3 tests/test_polymesh_unit.py  # mesh face reader: ascii / binary face lists, 64-bit labels (no OpenFOAM)
```

On Windows, `tools\test-native.ps1 -Sandbox <dir> -Port <port> tests\test_x.py …` runs tests with the bundled
runtime in an isolated home folder. The full list is in [docs/REFERANS.md](docs/REFERANS.md#testler).

GitHub Actions ([.github/workflows/tests.yml](.github/workflows/tests.yml)) runs the fast tests on every push and
pull request — Ubuntu 24.04 with OpenFOAM v2606 from OpenCFD's apt repository: test cases, dictionary parser,
mesh readers, setup rules, update check, security, API smoke test, the CAD kernel, the sketch constraint solver, 3D fillets, the CAD panel rules, the CFD shapes and the 2D case path, the measure tool, model parameters, zone bodies and CAD parameters in studies, the cfMesh build script and cfMesh itself — plus a lint job
(`python -m compileall`, `node --check` on every `web/js` file). `tests/test_launcher.py` (Windows only) builds
`myFoam.exe` and checks the runtime overlay and the update-and-restart cycle.

## License

**myFoam's own code is in the public domain** ([The Unlicense](LICENSE)). The author does not license it and
sets no conditions: anyone may download, use, modify, rename and redistribute it — privately or commercially,
with or without changes — as they wish. Attribution is appreciated but not required. It comes with **no
warranty**; check CFD results before relying on them.

Third-party components in the Windows package (OpenFOAM, cfMesh, Python, numpy, MS-MPI, MSYS2/GCC) keep their own
licences — see [NOTICE.md](NOTICE.md).

This offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the OpenFOAM software
via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks.

## Author

Salih Said ÇATALBAŞ — saidcatalbas@gmail.com
