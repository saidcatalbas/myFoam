# Changelog

All notable changes to myFoam. Dates are in YYYY-MM-DD.

## 1.9.0 — 2026-12-10

- **Sketches in CAD**: a 2D sketch editor on the XY, XZ or YZ plane (with an offset) or on the plane of a picked
  body face. Lines, arcs (three-point and centre), circles, rectangles, regular polygons, splines and points;
  construction geometry; fillet, chamfer, trim, mirror, offset of a closed loop, move/copy and rotate; snapping to
  end, mid, centre, quadrant and intersection points and to the grid, with horizontal/vertical inference; typed
  coordinates (`x y`, `@dx dy`, `@length<angle`); numeric editing of the selection; undo/redo; point-list and DXF
  import. Closed loops become regions with holes and islands; open ends, branches and crossings are marked.
- **Solids from sketches**: extrude (one side, reversed, symmetric or two distances, with draft), revolve (about a
  sketch axis or a construction line), sweep (profile along a path) and loft (through ordered sections), each
  joined, cut or intersected with an existing body. Solids follow sketch changes; side faces are named after the
  sketch entities, so patch names survive edits. Old point-list profiles can be converted into sketches.
- **Post-processing functions** (new panel): a catalogue of OpenFOAM function objects set up from forms and run with
  `postProcess` or `<solver> -postProcess` — derived fields (vorticity, Q, λ2, gradients, Courant, Péclet and Mach
  numbers, total pressure, Cp), wall quantities (y+, wall shear stress, heat flux, heat transfer coefficient), forces
  and coefficients, surface and volume statistics, pressure drop, histograms, time averages, probes, line and
  surface sampling, streamlines, iso-surfaces, cutting planes and any `-func` of the installed OpenFOAM. Time
  selection, parallel runs on decomposed cases, CHT regions, dictionary preview, adding a function to
  `controlDict`; tables are plotted, fields open in Results.
- **Initial conditions**: the *Make uniform* button and the new *uniformInternal* fix of the diagnostics panel replace
  an internal value list that no longer fits the mesh (for example after re-meshing) with a uniform value taken from a
  fixed-value boundary, or zero of the field's type; the old file is backed up. The diagnostics now name this size
  mismatch ("field size does not match the mesh") with the file and line instead of the generic solver error.
- **Run monitor**: the remaining-time estimate uses the solver's execution time per step (it was based on the wrong
  column and could be off by orders of magnitude); the status line and the residual chips are translated.
- **Progress of single-time jobs**: a post-processing or force run at one time (start = end) showed "%NaN" in the
  console bar, the run panel and the validation cards; it now shows 100 % once that time is reached.
- **Post-processing tables**: per-component min/max vectors (wall shear stress, fieldMinMax in component mode) no longer
  get a magnitude column, which belonged to no face and could make "min" larger than "max".
- **User manuals** rewritten (Turkish and English, Word and PDF): Times New Roman 12 pt, figures at 600 dpi, new
  chapters on sketches and post-processing, and the Ahmed body example rebuilt from sketches and re-run.

## 1.8.0 — 2026-12-04

- **CHT results**: an energy balance for multi-region cases (heat sources, enthalpy flow through inlets and outlets,
  external walls, stored heat in transient runs) with a verdict; heat through every wall and interface, mean and
  peak heat flux, wall temperatures, heat transfer coefficient h and Nusselt number (reference temperature and
  length editable); per-region temperatures with the hottest point marked in 3D; wall heat flux as a 3D field.
- **Thermal radiation** for CHT: fvDOM (recommended) or P1 per fluid region, emissivity per wall and interface with
  material defaults and surface-finish presets; fields, couplings, solver settings and schemes are written for you.
- **Starter cases**: a third tab in *New case* lists ready, parameterised cases that mesh and run in one click —
  stirred tank with a sliding (AMI) rotor, oscillating cylinder (mesh deformation), overset cylinder, spring-mounted
  cylinder in vortex-induced vibration (6-DoF), particle-laden channel (MPPICFoam), methane–air counterflow flame
  (reactingFoam), cavitating venturi (interPhaseChangeFoam) and condensation on a cold wall.
- **Moving meshes**: a *Moving mesh* section in Physics & Models (solid-body rotation and oscillation of a cell zone
  or the whole mesh, overset zones, AMI pairs, deforming and 6-DoF information) with a 3D preview of the zone and
  axis; Results show the moved mesh at every time.
- **Particles, combustion, cavitation, phase change**: own setup sections for Lagrangian clouds (injection, size
  distribution, wall interaction), combustion and chemistry (model, reactions), cavitation models and phase change;
  Results draw the particles in 3D, coloured by diameter, velocity or any cloud field.
- **Parametric studies** (new panel): vary boundary values, viscosity, heat power, mesh size or any dictionary entry,
  full factorial or one at a time; variants run as copies next to the case, results are collected into a sortable
  table, CSV and plots. **Mesh independence** with the Grid Convergence Index (Celik et al. 2008) from 3–5 generated
  meshes, with a plain-language verdict.
- **Compare** (new panel): 2–4 cases side by side — residuals, engineering summary with % differences, a field along
  a line and difference fields on a shared mesh.
- **Report** (new panel): one-click HTML and Word (DOCX) report with case setup, mesh, convergence, engineering
  summary, charts and captioned 3D views, in the interface language. Charts added to a report are drawn on white
  even when the interface uses the dark theme.
- Results: **animation export** (GIF or WebM over a time range), **Cp / Cf along a surface cut**, and a **signal
  spectrum** (FFT, dominant frequency, Strouhal number) for any postProcessing time series, also in Plots.
- **Validation cases** (new panel): seven benchmarks that build, run and grade themselves against published data —
  lid-driven cavity Re 100 / 1000 (Ghia et al. 1982), plane Poiseuille flow, Blasius flat plate, cylinder at Re 100
  (Strouhal number, drag), turbulent backward-facing step (Driver & Seegmiller 1985), two-layer composite wall (CHT).
- **Remote runs** (new panel): send a case to a Linux workstation or cluster over SSH (key login only), run it
  directly or through SLURM / PBS, follow residuals and logs, cancel, and download the results.
- **History** (new panel): snapshots of a case's set-up, by hand or automatically before risky operations; see the
  differences and restore all or some files.
- **Guided tours**: the **Guide** button (**Rehber** in Turkish) in the top bar walks through the panels step by step.
- **More languages**: German, Spanish and Chinese next to Turkish and English (language menu in the top bar).
- **Updates in place**: *Settings → Check for updates* (only when pressed) can download the new `myFoam.exe`, check
  its SHA-256 and restart; small runtime fixes travel inside the exe. Every release also publishes the plain
  `myFoam.exe` and `SHA256SUMS.txt`.
- **Security and privacy**: on a shared computer the server refuses connections from other user accounts; responses
  forbid framing and MIME sniffing; set/zone names, tutorial paths and coded-object paths are validated; case zips
  and reports replace the home folder with `~` and the computer name with `<host>`.
- Development: GitHub Actions runs the fast tests on every push; a Dockerfile runs myFoam on Linux and macOS.

## 1.7.0 — 2026-11-30

- **Conjugate heat transfer (CHT)**: `chtMultiRegionSimpleFoam` (steady) and `chtMultiRegionFoam` (transient) are now
  full templates. The new-case wizard defines fluid and solid regions with materials and heat sources, optionally
  with a ready "channel + solid blocks" mesh.
- New **Multi-Region (CHT)** panel: region list, solid materials (aluminium, copper, steel, FR-4…), volumetric heat
  sources, the cell zones of the mesh, one-click *split into regions* (`splitMeshRegions`), interface overview and
  snappyHexMesh seed points per region (`locationsInMesh`).
- Region scope: a **Region** selector in the top bar; Physics, Boundary Conditions, Initial Conditions, Schemes and
  Solution Settings show and edit the selected region's files. Region interfaces are coupled thermally
  (`turbulentTemperatureRadCoupledMixed`); solid regions get their own roles (adiabatic, fixed temperature, heat flux,
  external convection) and optional contact resistance on interfaces.
- Results: all regions on one colour scale (boundaries and slices), probes and line plots that run through solid and
  fluid, a per-region temperature summary. Parallel runs decompose and reconstruct every region.
- Pre-flight checks for multi-region cases (missing region meshes, fields, uncoupled interfaces, stale split).
- OpenFOAM tutorials on native Windows: the package's lost symbolic links (empty files, mostly in the CHT tutorials)
  are refilled when a tutorial is copied; a tutorial's own `Allrun.pre` is offered as the first run step; shell
  scripts get clean (CR-free) output from OpenFOAM utilities; `changeDictionary` regex keys are expanded so the
  Windows build does not crash. The `multiRegionHeater` tutorial runs as is.

## 1.6.0 — 2026-11-29

- English interface: an **EN** button in the top bar switches the whole interface (menus, panels, dialogs,
  server messages and diagnostics, plot labels) to English; it then reads **TR** and switches back. The choice is
  remembered. Translations live in `web/js/i18n/en.json`, built from the source strings by `tools/i18n`.
- New user manuals (Turkish and English) written as plain academic documents, with English screenshots for the
  English manual and README.
- Numbers and dates are formatted for the selected interface language.

## 1.5.2 — 2026-11-29

- Results panel opens with an empty 3D view; a new **View** switch (Empty / Mesh / Result field) lets you choose
  what to show. Slices, arrows and markers created there are removed when you leave the panel.
- Leaving the Mesh panel removes its 3D helpers (blockMesh box, refinement boxes, locationInMesh marker).
- Released into the public domain (The Unlicense); notices for third-party components and trademarks.
- Security hardening from a code audit (see `SECURITY.md`).

## 1.5.1 — 2026-11-29

- Windows launcher finds the bundled runtime next to the exe, in extracted release folders (including
  Explorer's "Extract all" nesting) and in remembered locations; if none is found it asks instead of silently
  falling back to WSL.
- `--plan` / `--selftest` check modes no longer collide with a running instance.

## 1.5.0 — 2026-11-25

- CAD: much faster booleans on large STL files (bounding-box prefilter, lazy BSP, hybrid classification),
  calculation in a Web Worker, flow-domain (wind tunnel / channel) wizard, bend primitive, partial revolve,
  face groups, model units and version history.
- Mesh: snappyHexMesh log diagnostics (wrong region, leaks, layer collapse), cell-count estimate, mesh history,
  parallel snappy, automatic internal-flow meshing of CAD flow domains.
- Setup: solver/model switch keeps boundary conditions; absolute pressure for compressible and buoyant solvers.
- Run and results: convergence verdict, engineering summary (flow balance, pressure drop, y+, Cd/Cl), job
  re-attach after a server restart, log rotation, faster line plots and probes on large meshes.

## 1.4.1 — 2026-11-25

- Name CAD faces by clicking them in 3D (also on boolean results); names become snappyHexMesh patches.
- Place `locationInMesh` by clicking a surface in 3D, with a live check of the chosen point.

## 1.4.0 — 2026-11-25

- CAD panel: parametric solids, boolean union / subtract / intersect, patterns, transforms, closed STL export.
- Automatic mesh summary and y+ estimate after every meshing job.

## 1.3.0 — 2026-11-25

- Native Windows runtime: OpenFOAM v2606 (official mingw build), embedded Python + numpy, MS-MPI and
  MSYS2/GCC bundled. No WSL, installation, admin rights or internet needed. Compiling own code works on Windows.

## 1.2.0 — 2026-11-24

- Compiler panel: wmake projects (own boundary conditions, function objects, solvers), coded entries with test
  compilation and error mapping, user library discovery.

## 1.1.0 — 2026-11-24

- Boundary-layer / y+ designer, wall analysis, blockMesh grading, physics checks for boundary conditions,
  zones and selection tools (topoSet preview, MRF, porosity, sources), Windows launcher `myFoam.exe`.

## 1.0.0 — 2026-11-23

- First version: web GUI for the whole OpenFOAM workflow (case, geometry, mesh, physics, boundary and initial
  conditions, schemes, solution, run, results, plots, files) with its own diagnostics engine.
