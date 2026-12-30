# Changelog

All notable changes to myFoam. Dates are in YYYY-MM-DD.

## 1.15.0 — 2026-12-30

- **Simulation Dictation (Text & Voice → CAD → Mesh → Solve → Report).**
  - **Top-bar Dictate modal (`Ctrl+K`):** describe a CFD or conjugate heat transfer problem in Turkish or English (text or microphone), review the validated `myfoam.plan.v1` plan and any explicitly surfaced missing-parameter `assumptions` as editable fields, and run the full pipeline — parametric 3D/2D CAD generation (`web/js/ai_cad.js`), thin-wall-safe parallel MPI meshing & region splitting (`server/aiexec.py`), multi-region boundary condition mapping with pre-flight checks, solver execution, engineering summary (`T_in`, `T_out`, `ΔT`, `Δp`, heat balance `Q`, forces, `y+`), and automatic HTML + DOCX report generation.
  - **Local & OpenAI-compatible LLM support (`server/aillm.py`):** works strictly on demand (zero startup network calls) with **Bionic / Custom OpenAI**, **Ollama**, **LM Studio**, and **`llama-server` (GGUF)**, with automatic `<think>` block stripping and 1-shot validation-repair retries.
  - **Voice Dictation (STT):** built-in browser microphone (`Web Speech API`) plus optional offline/local **Whisper** (`/v1/audio/transcriptions` and `whisper.cpp` `/inference` via `POST /api/ai/transcribe`) for Turkish and English spoken dictation directly into the prompt box.
  - **Expanded CHT solid material catalog (`server/catalog.py`):** added `ss304`, `ss316`, `brass`, `titanium`, and `insulation` alongside existing solids, supporting 1–3 concentric solid pipe/elbow/coil layers via watertight multi-region CAD partitions.
- **Phase 2 Training, Verification & Voice Benchmark Suite (`tools/ai_train/`):**
  - Deterministic TR+EN verified CFD dataset generator (`gen_dataset.py`), strict numeric-preserving hybrid natural-language paraphraser (`paraphrase_hybrid.py`), TRL-compatible `aispec.validate_plan()` GRPO reward verifier (`reward.py`), 60-case gold evaluation benchmark (`eval_benchmark.py`, `eval_suite.jsonl`), 10-case TR/EN voice test suite (`gen_voice_tests.py`, `eval_voice_tests.py`), and turnkey Colab A100/H100/L4 SFT+GRPO+GGUF fine-tuning notebooks for `Qwen3-8B`.
  - Synced `en`, `de`, `es`, and `zh` translations and added `test_ai_cad.mjs` and `test_ai_pipeline.py --unit` to CI.

## 1.14.0 — 2026-12-29

- **Complete UI redesign (Light theme & English by default).**
  - **Default theme & language:** fresh launches now open in the warm light theme (`#F6F4F0` drafting paper, `#161614` ink) and **English** (`en`), while dark mode (matte warm charcoal `#121211`, `#ECEBE6` ink) and all five languages (`en`, `tr`, `de`, `es`, `zh`) remain one click away in the top bar.
  - **Surface, colour & divider discipline:** ~90% neutral architectural surfaces, one single deep Prussian petrol accent (`#0F5C6E` light / `#4BA8BC` dark) reserved for primary actions and active states, zero purple/violet/indigo/pink gradients, zero neon glows, zero `backdrop-filter` glassmorphism, and flat hairline-divided sections eliminating nested card-in-card boxes.
  - **Offline technical typography:** bundled self-hosted **IBM Plex Sans** (400/500/600, Latin + Latin-Ext + Greek) and **IBM Plex Mono** (400/500/600, Latin + Latin-Ext) in `web/fonts/` (SIL OFL 1.1, works 100% offline), with `tabular-nums` across all numeric readouts, tables, coordinates and solver metrics, tight-tracked headings (`-0.025em`), wide-tracked mono uppercase eyebrows, and a 4px/8px spacing rhythm.
  - **Asymmetric workspace landing & topbar instrument rail:** replaced the generic welcome banner and symmetrical 4-card grid with an asymmetric two-column engineering start layout; replaced rounded topbar pill chips with a hairline-divided monospace telemetry strip.
  - **Iconography, charts, 2D sketcher & 3D palettes:** unified all icons to crisp `1.5px` line stroke with a new geometric streamline mark; removed decorative emojis; replaced purple/pink/neon chart, CAD zone, region, and 3D scene colours with high-contrast mineral/journal palettes; made the 2D CAD sketcher canvas fully theme-aware for light drafting paper.
  - **Windows launcher & icon:** updated the `myFoam.exe` splash window to match the warm light English theme and redrew the application icon without neon gradients.

## 1.13.0 — 2026-12-23

- **3D Shell (wall thickness) operation.** Hollow any closed body inward (keeping outer dimensions — enclosures, ducts,
  cups) or wrap it outward with a uniform solid wall (keeping the inner fluid volume — ideal for creating a solid pipe,
  bend, manifold or coil casing for conjugate heat transfer). Pick open faces directly in the 3D view (e.g. pipe
  inlets/outlets or a box lid) to leave them open (`web/js/cad/shell.js`).
- **3D Mirror (symmetry) operation.** Mirror a body across the XY, XZ or YZ plane (with an optional plane offset) and
  optionally merge the half-body with its reflection into one closed solid.
- **Align / Flush tool.** Seat a single body on the origin or the ground plane (Z = 0), or align and flush selected
  bodies against a fixed target body per axis (min, center, max, flush −/+ with an optional gap; `web/js/cad/align.js`).
- **New and upgraded ready CFD shapes** in *Add → CFD shapes* (all with named patches):
  - **Transition / diffuser**: circular ↔ rectangular, rect ↔ rect, or circle ↔ circle duct transition with optional
    eccentric axis offsets (`dy`, `dz`) and straight inlet/outlet collars.
  - **Manifold / distributor**: main header pipe with 2–32 evenly spaced branches and optional closed end cap.
  - **Helical pipe / coil**: helical flow volume around z with configurable coil radius, pipe diameter, pitch, turns
    and straight leads (zero CSG).
  - **T / Y-junction**: added branch angle (20°–160°, 90° = T, 30°–60° = Y) and branch position along the main pipe.
  - **NACA airfoil**: added optional flat finite trailing-edge thickness (`te`, % chord) for cleaner meshing.
- **Sketcher, Sweep & Loft upgrades:**
  - **Slot** and **Ellipse** drawing tools in the 2D sketch editor (slot adds automatic tangency/parallel constraints).
  - **Face-sketch projected reference edges**: creating a sketch on a 3D body face projects the face's boundary edges
    onto the sketch plane (dashed cyan) for endpoint/midpoint snapping and one-click *Copy as construction lines*.
  - **Sweep auto-alignment**: *Align profile to path start* (on by default on new sweeps) automatically centers and
    orients the profile perpendicular to the path start.
  - **Hollow & smooth Loft**: loft now supports matching holes across sections (hollow ducts/nozzles) and optional
    Catmull–Rom *Smooth transition* for 3+ sections.
  - **Direct surface upload** (*Upload STL / OBJ / VTK from computer…*) directly inside the CAD import dialog.
- **Reliability & workflow fixes across CAD, 2D, zones, parameters and studies:**
  - **3D Fillets:** detected overlapping setbacks on a narrow shared face so both edges are cleanly skipped with a note;
    computed sharp-edge lists in the Web Worker to avoid main-thread pauses; hid smooth tangent seams (`< 20°`) when
    chaining a second fillet on a rounded body; stopped child notes from leaking onto parent fillet/pattern/shell/mirror
    nodes.
  - **Sketch constraints:** scaled solver iteration limit adaptively for larger sketches (up to 200); accepted
    multi-equation constraints (`fix`, `coincident`) that reduce DOF by at least 1 instead of rejecting them as
    redundant; copied horizontal/vertical/parallel constraints onto newly split line pieces after trim; fixed glyph
    anchors when the first reference is the origin; cleared draft/selection state on undo/redo and constraint selection
    on box-select/blank click.
  - **Parameters & flow domain:** enforced `int`/`min`/`abs` field bounds in `applyParams` and `setExpr`; blocked
    writing `length` or out-of-range keys on arrays in `getPath`/`setPath`; added parameter expression bindings for
    porous `L` / direction and MRF axis / origin; added 3D *Ground clearance* (`gap`) and tangent-ground warning note;
    fixed follow-tunnel ghost preview and *Follow the body* freeze when `fitted` is not cached; stripped zone roles when
    a body becomes a child of an operation; rejected zero-thickness Venturi flanges and 360° self-overlapping bends.
  - **2D cases, zones & studies:** checked that `snappyHexMeshDict` references the 2D copy (`snappy2d`) and softened the
    snappy-tab message when a 2D slice is intentionally meshed in 3D; rejected tilted non-prism surfaces in 2D setup;
    fixed far-from-origin 2D cap tolerance; updated both `0/` and `0.orig/` in `mesh2DEmpty`; took an automatic snapshot
    before `mesh2d/setup`; placed `meshReport` after `mesh2DEmpty` and `cadZonesCheck`; flagged stale 2D records in the
    CAD *Steps* strip; validated closedness of 2D-clipped zone bodies; computed per-zone `nu` for viscous porous zones
    with differing densities; resolved expression-valued CAD parameter `baseValue` in Parametric Study; validated
    single-block literal-vertex `blockMeshDict` upfront at study creation; added `system/topoSetDict.cadZones` to
    `MESH_DICTS`; exposed public `FoamDoc.replace_span()`.
- **Updated User Manuals (TR & EN, Word + PDF).** Fully updated both manuals for 1.11.0–1.13.0 features (simplified CAD
  workflow, sketch constraints, 3D fillets/chamfers, shell, mirror, align, ready CFD shapes, measure tool, zone bodies,
  named parameters, 2D CAD cases, CAD parametric studies and bundled cfMesh).

## 1.12.0 — 2026-12-21

- **Simpler CAD panel.** A single *Add* menu holds everything that creates something: basic shapes, a sketch on a
  plane or a body face, a solid from a sketch (extrude, revolve, sweep, loft) and surface import. Next to it, only the
  operations that fit the current selection are shown: a sketch offers extrude, revolve and edit; two sketches sweep
  and loft; one body fillet, pattern, flow domain and duplicate; several bodies union, subtract, intersect and split
  into regions. The old rows of buttons, most of them greyed out for the selection, are gone.
- **Steps from drawing to mesh.** A *Steps* list at the top of the CAD panel shows where the model stands:
  ① geometry (closed or not, with the open and non-manifold edge count), ② flow domain (optional: the mesh step can
  build the box around the body), ③ face names (which patches exist, unnamed faces become a wall), ④ mesh. Each step
  has the button that does it, and *Send to mesh* writes the surface to `constant/triSurface` (a multi-region model
  with its regions) and opens the snappyHexMesh wizard in one click. The list remembers what was sent: after a change
  it says the mesh is out of date, and undo brings it back to "sent". Other surfaces in `constant/triSurface`, which
  the snappy wizard would also mesh, are named under the list.
- **Sketch toolbar** in titled groups (Draw, Edit, Constraints, Selected); hovering a tool shows its name, shortcut
  and how to use it. With entities selected, the side panel lists only the constraints that fit them (*Add
  constraint: Horizontal, Parallel, Equal…*), one click each.
- **Ready CFD shapes** in *Add → CFD shapes*, with their faces already named: a NACA 4-digit airfoil (code, chord,
  span, angle of attack; face `airfoil`), a straight pipe, a T-junction and a venturi / nozzle as flow volumes
  (`inlet`, `outlet`, `wall`; the T-junction's branch is `inlet2` or `outlet2`, mixing or splitting), and a finned
  heat sink (`base`, `heatsink`). The *Bend* got straight runs before and after the elbow.
- **2D cases from the CAD panel.** *Flow domain…* has a *2D* option: a slice of the given thickness around the
  body's mid-plane in z, with `back` / `front` faces. A sketch on the XY plane can also be extruded as a *2D flow
  domain* (subtract an obstacle from it as usual). The Steps list says "2D", and *Send to mesh* records the slice.
  The snappyHexMesh wizard then offers *2D (XY, one cell thick)*: it meshes the slice, `extrudeMesh` rebuilds the mesh
  one cell thick exactly in the slice, and `front` / `back` become `empty` in the mesh and in every field. Boundary
  layers work in 2D, parallel meshing works too, and the cell estimate gives the 2D count and the size of snappy's
  intermediate mesh. The Run panel adds the same steps (and leaves them out when continuing from the latest time).
  Sending the same model again with the same slice and size keeps the set-up and your snappyHexMesh settings, as in
  3D. A 3D export (including *Write bodies separately*) ends the 2D set-up, and a leftover 2D box is never meshed as
  3D by mistake. In 2D, *Ground* has a *Ground clearance*: a body whose underside is not flat (an airfoil, a
  cylinder) cannot sit on the ground, because it would touch it only along a line and the surface would not close.
- **Measure tool** in the CAD panel (*Measure* on the toolbar, or M): the distance between two points (a point near a
  corner snaps to it), an edge's length, a face's area and normal, the angle between two flat faces, a body's size,
  bounding box, volume and area, and the clearance between two bodies (shortest distance, or "touching" /
  "intersecting"). Results are listed and drawn in the scene, in the model's unit, until you clear them or close the
  tool (Esc).
- **Zone bodies: refinement, MRF and porous zones drawn in the CAD panel.** A top-level body can get a *Zone role*: a
  *refinement zone* (cells inside are refined to the given level), a *rotating zone (MRF)* (rpm, axis and centre —
  taken from a cylinder's or a revolve's own axis unless you enter them — plus an optional refinement level) or a
  *porous zone* (flow direction, a measured or required pressure drop Δp at a velocity U over a thickness L, inertial
  or viscous model, resistance factor across the flow, density). A zone body is drawn translucent in its colour, is
  never subtracted from the flow domain and is not part of the main surface: *Send to mesh* writes it as its own STL
  next to the main one and sets the case up — `refinementRegions` in snappyHexMeshDict, a cellZone made with `topoSet`
  after meshing (`system/topoSetDict.cadZones`), `MRF_<name>` in MRFProperties (faces entirely inside the zone rotate,
  the others are listed as `nonRotatingPatches`) and `porosity_<name>` in fvOptions with d / f computed from Δp and
  the case's ν. The *Mesh* and *Run* steps add `topoSet (CAD zones)` and a check that every cellZone got cells; a zone
  that got none is named in a warning as soon as the check ends, before the solver runs. The Zones panel marks these
  entries "from CAD", and removing the role (or the body) and sending again removes them; sending while a zone body
  is hidden asks first, naming the hidden zones. A warning appears when the selected solver does not read
  MRFProperties or fvOptions. Works in 2D too (the zone body must cut through the slice; an MRF axis must then be z).
- **Named model parameters.** The CAD panel's *Parameters* section holds named values (`D = 0.1`, `L = 10*D`); every
  dimension box of a body and every sketch dimension accepts an expression (`D/2`, `2*pi*0.1`, `sqrt(A)`) and stays
  linked to it. Changing a parameter updates every linked dimension in one undoable step; renaming one updates the
  expressions that use it, deleting one asks first and freezes the linked fields at their current values. Errors
  (unknown names, circular definitions) are shown on the parameter and the field.
- **A flow domain that follows the body.** A new *Flow domain…* box remembers its margins (*Follow the body* is on by
  default): when the body grows or shrinks — by hand or through a parameter — the box is rebuilt around it. Turning it
  off fixes the box at its current size.
- **CAD parameters in Parametric Study.** *CAD parameter (geometry)* varies a named parameter of a CAD model that has
  been sent to the case: for every combination of values the browser rebuilds the model and uploads it as the
  variant's geometry (zone bodies and the 2D slice included). Each variant is meshed again — the background box
  follows the new surface with the same cell size, box refinement regions move with it and `locationInMesh` is found
  again — then solved as usual; variants with only a boundary-condition change keep the base mesh. The study shows
  "waiting for geometry" with a progress bar while the geometries are generated (*Regenerate geometry* produces only
  the missing ones, e.g. after a page reload), and a combination whose model fails or whose face names differ from
  the base case stops the generation with the value named. Mixed studies (a CAD parameter × an inlet velocity) share
  one geometry per CAD value. Geometries are built from the model as it was last sent to the base case (*Send to
  mesh* keeps that copy), frozen into the study when it is created; if the model was edited since, the study editor
  says so. Limits: at most 50 geometries, one CAD model per study, snappyHexMesh cases with a single-block
  background box, not in multi-region (CHT) cases.
- Re-meshed study variants no longer report "binary field could not be fixed" for snappyHexMesh's `0/cellLevel` and
  `0/pointLevel`: the old mesh's level fields are removed with the old mesh.
- Menus (the *Add* menu, the model tree's row menus and the others) now close with Esc.
- Fixed: re-meshing after a snappyHexMesh run with boundary layers could read the old run's points
  (`0/polyMesh/points`, which snappyHexMesh writes even with `-overwrite`) and fail with "point is not inside the
  mesh"; every mesh job now removes them first.
- Fixed: in a light model with a hidden body or an unused sketch, *Save to triSurface* and the multi-region export
  could refuse forever with "the result has not been updated yet".
- **cfMesh in the Windows package.** The Mesh panel's cfMesh section (*Tools* tab: cartesianMesh, tetMesh, pMesh,
  cartesian2DMesh) now works in the Windows package too. cfMesh v2606 is built for Windows with the package's own
  tools and comes inside `myFoam.exe`, so the single-file update brings it (installs older than 1.8.0 need the full
  package). The *Mesher* list shows only the meshers that are installed. All cfMesh programs are included except
  `FMSToVTK` (an FMS → VTK converter myFoam does not use). Each release also publishes the built cfMesh source with
  myFoam's Windows changes (`cfmesh-src-v2606.zip`, GPL v3).
- Starting the Windows package is a little faster: when the runtime files carried by the exe are already in place,
  they are no longer compared one by one at every start, only checked to be there; a file that went missing (deleted
  by hand or by an antivirus program) is put back at the next start.
- Fixed (Windows, Compiler): a project file that includes `"Time.H"` itself, before any other OpenFOAM header, got
  the system's `time.h` and failed with errors about `Foam::Time`; OpenFOAM's headers are now found first. Include
  OpenFOAM headers with quotes (`#include "fvCFD.H"`), as OpenFOAM's own code does: `#include <fvCFD.H>` is no
  longer found.
- Fixed: meshes written by cfMesh could not be shown in the 3D view or the mesh summary: their faces are written in
  binary as a plain face list ("invalid literal for int()"), and their neighbour list has an entry for every face,
  with -1 for boundary faces ("'list' argument must have no negative elements"). Binary mesh files from OpenFOAM
  builds with 64-bit labels were also read as 32-bit.
- The user manuals in this release are still those of 1.10.0 and do not describe the features of 1.11.0 and 1.12.0
  yet.

## 1.11.0 — 2026-12-14

- **Sketch dimensions and constraints**: the sketch editor has a *Dimension* tool and geometric constraints —
  horizontal, vertical, coincident, point on curve, parallel, perpendicular, tangent, equal, concentric, midpoint,
  symmetric and fixed. A dimension takes its kind from what you pick: a line gives its length, a circle its diameter,
  an arc its radius, two points a distance (vertical, horizontal or aligned depending on where you place the label),
  a point and a line or circle a distance, two lines an angle. Type the value right after placing the label, drag the
  label to move it, double-click it to change it. Constraints apply to the selection or to the entities you click
  next; the x/y axes and the origin can be picked too. Drawing adds the obvious constraints by itself (horizontal and
  vertical lines, rectangle sides, ends snapped to a centre, the tangents of a fillet; *Auto constraints* turns this
  off), and fillets and chamfers keep the corner as a construction point so the dimensions on it survive.
- Dragging and numeric edits in a constrained sketch go through the solver: the sketch moves as little as possible,
  a fixed point stays put, typing a length or radius that a dimension drives changes the dimension, and a change the
  constraints do not allow is refused with the constraints involved. The status line shows the degrees of freedom
  left; fully defined entities turn green, conflicting or redundant constraints red. A dimension that would
  over-constrain the sketch can be added as a reference dimension (shown, not driving); a geometric constraint that
  conflicts or adds nothing is not added. The side panel lists the constraints of the selected entity.
- The sketch properties in the CAD panel show whether the sketch is fully defined and list its dimensions: changing
  one solves the sketch again and updates every solid built from it. Sketches without constraints work as before.
- **Fillets and chamfers on solids** (*Fillet / Chamfer* in the CAD panel): select a body, click its edges in the 3D
  view (or *All edges*) and give a radius or a chamfer distance. Outer edges are cut, inner edges are filled; edges
  that meet at a corner are mitred, and a corner where three rounded edges meet gets a spherical patch. The step sits
  in the model tree above the body, so changing the body's size or sketch updates the rounded result, and removing
  the step restores the body. An edge is remembered by the two faces that meet there, so it survives parametric
  changes; an edge that no longer exists, a radius too large for its faces, or an edge whose rounding would leave
  the surface open (it can happen where two curved faces meet) is skipped with a note instead of breaking the model,
  and a radius of zero leaves the body as it is. The new surfaces join the patch of a neighbouring face (skipping one
  named inlet or outlet) unless you name them yourself.
- Copying a body that sits inside an array or a fillet step puts the copy next to that step; it used to become a
  second child that the step ignored, so the copy did not appear.
- The user manuals in this release are those of 1.10.0 and do not describe sketch constraints and fillets yet.

## 1.10.0 — 2026-12-10

- **Multi-region models in CAD** (*Split into regions…*): bodies that overlap or touch are kept as separate regions
  that do not overlap, instead of being merged or consumed by a subtraction: the wall of a pipe stays a solid and the
  volume inside it a fluid. The body lower in the list keeps the shared volume and the ones above are cut by it.
  Every region has a name and a kind (fluid or solid) and is listed with its volume, its narrowest thickness and the
  area it shares with each neighbour; regions are coloured by kind in the 3D view and the shared faces appear as
  interfaces in the boundary list. A subtraction that was already made is converted in place from the properties of
  the operation or from the tree menu, and back; the command is also offered where the need shows up (two bodies
  selected, a single subtraction about to be exported, the flow-domain dialog). In that conversion the body that was
  cut out starts as the fluid, new splits start with the largest body on top, and a body that ends up empty because
  of the order, a model without any fluid region and a fluid without named inlet and outlet faces are reported.
- **Multi-region export**: one command writes the surface (a single STL in which every patch is a solid and every
  interface between two regions exists exactly once), the region list of the case and a point inside every region,
  placed where the region is widest. A single-region case is converted to a conjugate heat transfer case in place
  after a confirmation: the solver becomes `chtMultiRegionSimpleFoam` or `chtMultiRegionFoam`, the region
  dictionaries are written, the single-region field files are removed and a snapshot is taken first. Exporting again
  keeps the material, initial temperature and heat source of regions whose name and kind did not change, asks before
  it overrides a kind that was changed in the case, and tells when the existing mesh or snappyHexMeshDict belongs to
  the previous model.
- **Region mesh wizard**: for such a model the snappyHexMesh wizard builds the background box around the model,
  applies one refinement level to all surfaces and feature edges and proposes that level from the narrowest region
  (about four cells across it; fewer than two is marked as an error). *Generate mesh* then splits the mesh into
  regions, creates the region fields and checks the result. snappyHexMesh ends without an error even when two
  regions run into each other, so a region without cells, an interface left as a wall, a patch that ended up in
  another region, a patch of the model that is missing, a patch left over from the background box and an interface
  that was not formed now fail the job and name the cause. A background box that is kept must contain the model.
  Once the dictionary exists the tab shows the state of the regions, the resolution across the narrowest region and
  the way back to the wizard.
- **Mesh panel on multi-region cases**: the region points of the dictionary are listed in place of the single
  `locationInMesh` editor, which wrote a keyword that snappyHexMesh refuses next to `locationsInMesh`; *find
  automatically* and the pre-flight checks know both keywords (a region point outside the background box is reported
  before meshing, for conjugate heat transfer cases too), and the leak check that assumed a single point is skipped.
  Points written by hand in the dictionary are kept when a region is saved.
- **Regions panel**: single-region cases are pointed to the CAD route, a case whose regions come from CAD is sent to
  the region mesh wizard, mesh errors are shown as errors, and the region that receives the cells without a zone can
  be cleared.
- **Geometry panel**: the surface of a multi-region export is not scaled or moved in place, because the region points
  stored with it would no longer match; a surface that changed after the export is reported.
- **CAD panel**: dimensions, areas and volumes are labelled in the unit of the model, a body that contains the
  selected one is drawn translucent, and hidden bodies are named next to the export button.
- **Checks on the region model**: the thickness listed for a region and used by the wizard is the thinnest place of
  the region (a fin, a sheet, the gap between a body and a wall), no longer the thickness at its widest spot. A
  region that the bodies below it cut into separate volumes, and a model with more than one visible partition, stop
  the export with the reason, because one region point can fill only one volume. Bodies picked for a second split
  join the existing partition, a partition is not duplicated and cannot become the target of a sketch feature.
  Region and interface names are unique regardless of case.
- **CAD panel, found in review**: an export clicked while the model is still being recomputed is refused, so the
  surface and region points of the previous geometry are never written next to the new model; dissolving or
  deleting a node while several are selected no longer leaves the tree empty; *Split into regions…* in the export
  section no longer changes the selection; a Boolean or an array made on a body inside a partition keeps the name
  and kind of its region; regions hidden in the 3D view are shown again when another model is opened; a sketch can
  be placed on a face of a region.
- **Region surface**: models in which three faces meet along an edge (tubes whose caps are flush with the duct wall,
  fins) were reported as having open edges although the regions were closed; the edge repair now covers them. The
  region computation classifies the faces against the uncut bodies and keeps the geometry apart from names and
  kinds: a box with a sphere inside went from 0.4 s to 0.07 s, with a finer sphere from 6.4 s to 0.17 s, and
  renaming a region or changing its kind recomputes nothing.
- **Multi-region cases on the server**: a region whose kind changes gets new field files (the old ones made the
  solver stop at start-up); results in `processor*` folders count like time folders when a case is converted and
  the old decomposition is removed; every region gets a `decomposeParDict`, which `decomposePar -allRegions` needs
  for a parallel run; a copied case keeps its region set-up and the record of the export; an export is refused
  while a job runs and its inputs are checked before anything is changed; a `topoSetDict` that defines cell zones
  is put aside on export; the region check is part of the split steps everywhere, the Run panel included; a patch
  from a surface added by hand to snappyHexMeshDict is no longer taken for a leak into the background box.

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
