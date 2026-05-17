"""CFD result visualization — produces PNG plates from converged OpenFOAM cases.

Renders are pure-Python (PyVista + VTK) and run headless. The Docker container
is needed only to run `foamToVTK` (converts OpenFOAM case → VTK files); the
render module itself takes a `.vtk` path and produces a PNG.

Pipeline integration: `step_render` in smoke_test.sh handles the foamToVTK
invocation (Docker), then calls render functions from this module on the
resulting VTK files.

Plates produced (per case, written to `<case_dir>/_plates/`):
- `velocity_with_streamlines.png` — |U| contour with streamlines overlaid
- `velocity_contour.png` — |U| only (cleaner, easier to read)
- `tke_contour.png` — turbulent kinetic energy
- `velocity_quiver.png` — velocity vectors as arrows on a regular grid (direction view)
- `zone_overlay.png` — zones.json regions overlaid on the domain (subtask 10, Slate A;
  subtask 15: a zone whose bbox strictly contains another zone's bbox renders
  outline-only with its label above the bbox top, instead of filled — keeps the
  contained zones' fills readable)
- `fish_compatibility.png` — per-cell biological compatibility for the assessed
  species/life_stage (subtask 10, Slate B; rendered when thresholds are available).
  As of subtask 12, the adult `attraction_flow_min` lower-bound penalty is scoped
  to the `entrance` zone when zones.json is supplied; falls back to global
  application with a warning when no entrance zone is declared. Juvenile is
  unaffected — no `attraction_flow_min` to scope.
- `driver_failures.png` — verdict-driver failure overlay (subtask 11, Slate C;
  rendered post-assess by the biology runner when ≥1 localizable driver failed).
  As of subtask 21, feature_predicate driver failures (subtask 19b) are
  highlighted by painting matching feature bboxes — saturated for pocket
  failures (the cells whose union mean is too high), desaturated for jet
  failures (candidate jet regions that don't qualify as a coherent
  attraction stream).
- `velocity_paths.png` — combined streamlines + quiver side-by-side (subtask
  21). Replaces the separate `velocity_with_streamlines.png` /
  `velocity_quiver.png` / `velocity_contour.png` plates in the report
  catalog; engineers see flow path AND vector direction in one figure.

Future (Phase 3 UI): the same VTK files this module reads are also consumed
by `vtk.js` in the browser for an interactive 3D audit viewer — see
`docs/future/ui_vision.md`. Don't change the foamToVTK output format
without updating both this module and the browser viewer.
"""

from fishflow.render.plates import (
    PlateSet,
    render_all_plates,
    render_driver_failures,
    render_fish_compatibility,
    render_jet_compatibility,
    render_pocket_compatibility,
    render_tke_contour,
    render_velocity_contour,
    render_velocity_paths_combined,
    render_velocity_quiver,
    render_velocity_with_streamlines,
    render_zone_overlay,
)

__all__ = [
    "PlateSet",
    "render_all_plates",
    "render_driver_failures",
    "render_fish_compatibility",
    "render_jet_compatibility",
    "render_pocket_compatibility",
    "render_tke_contour",
    "render_velocity_contour",
    "render_velocity_paths_combined",
    "render_velocity_quiver",
    "render_velocity_with_streamlines",
    "render_zone_overlay",
]
