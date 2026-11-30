# Changelog

All notable changes to myFoam. Dates are in YYYY-MM-DD.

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
