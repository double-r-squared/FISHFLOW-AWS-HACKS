"""Plate rendering — turn a VTK file into PNG figures.

Pure rendering module. Takes a VTK path, produces PNGs. No Docker, no OpenFOAM,
no agent code — easily testable and reusable.

Conventions:
- Top-down view (XY plane) for 2D depth-averaged cases (our MVP geometry)
- Colormaps: viridis for velocity (perceptually uniform, color-blind safe),
  inferno for TKE (high-contrast, conveys "intensity")
- All plates 1200x800 px — readable when embedded in PDF reports at half page

Plates produced (subtask 10 update):
- velocity_contour, velocity_with_streamlines, velocity_quiver — flow-field views
- tke_contour — turbulence
- zone_overlay — zones.json regions overlaid on the domain (Slate A)
- fish_compatibility — per-cell biological compatibility for the assessed
  species/life_stage (Slate B). Velocity-only for the MVP — TKE / vorticity
  penalties may be layered in later (multiplicative).
"""

from __future__ import annotations

import dataclasses
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyvista as pv

# Headless rendering — no X server / display needed
pv.OFF_SCREEN = True


PLATE_SIZE = (1200, 800)


@dataclass(frozen=True)
class PlateSet:
    """Paths to the rendered plates for a case."""
    velocity_contour: Path
    velocity_with_streamlines: Path
    tke_contour: Path
    velocity_quiver: Path | None = None  # optional; added in Phase A+ runs
    zone_overlay: Path | None = None              # subtask 10 — Slate A (deprecated)
    fish_compatibility: Path | None = None        # subtask 10 — Slate B (deprecated)
    pocket_compatibility: Path | None = None      # subtask 26 — pocket-rest threshold colormap
    jet_compatibility: Path | None = None         # subtask 27 / 29-redesign — sustainable-swim check (monotonic)
    outlet_attraction: Path | None = None         # subtask 29 — rotated near-outlet slice (replaces entrance_attraction.png)
    velocity_paths: Path | None = None            # subtask 21 — combined streamlines+quiver

    def all_paths(self) -> list[Path]:
        paths = [self.velocity_contour, self.velocity_with_streamlines, self.tke_contour]
        for opt in (self.velocity_quiver, self.zone_overlay,
                    self.fish_compatibility, self.pocket_compatibility,
                    self.jet_compatibility, self.outlet_attraction,
                    self.velocity_paths):
            if opt is not None:
                paths.append(opt)
        return paths


def _load_with_velocity_magnitude(vtk_path: Path) -> pv.UnstructuredGrid:
    """Read VTK and add a `U_magnitude` scalar to both point and cell data."""
    mesh = pv.read(str(vtk_path))
    if "U" in mesh.point_data:
        mesh.point_data["U_magnitude"] = np.linalg.norm(mesh.point_data["U"], axis=1)
    if "U" in mesh.cell_data:
        mesh.cell_data["U_magnitude"] = np.linalg.norm(mesh.cell_data["U"], axis=1)
    return mesh


def _aspect_aware_window_size(
    mesh, target_width: int = 1200, title_pad: int = 60, cbar_pad: int = 110,
) -> tuple[int, int]:
    """Pick a PyVista window size whose aspect ratio matches the mesh.

    PyVista's ``view_xy()`` framing pads the mesh inside whatever window
    the plotter was created with. Using a fixed (1200, 800) window for a
    6×2.5m mesh produced massive vertical whitespace bands that PIL crop
    couldn't reach because the title + colorbar + axis triad reach the
    full vertical extent. Sizing the window to the mesh's xy aspect ratio
    (plus reserved padding for title + colorbar) eliminates the gaps at
    the source. ``target_width`` sets the plot's horizontal pixel budget;
    ``title_pad`` reserves space at the top for the figure title;
    ``cbar_pad`` reserves space at the bottom for the colorbar + axis triad.
    """
    bounds = mesh.bounds  # (xmin, xmax, ymin, ymax, zmin, zmax)
    x_extent = max(bounds[1] - bounds[0], 1e-9)
    y_extent = max(bounds[3] - bounds[2], 1e-9)
    aspect = x_extent / y_extent
    plot_height_px = int(target_width / aspect)
    return (target_width, plot_height_px + title_pad + cbar_pad)


def _save_plot(plotter: pv.Plotter, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    plotter.screenshot(str(output), return_img=False)
    plotter.close()
    _trim_whitespace(output)


def _draw_baffle_outlines(
    ax,
    vtk_path: Path,
    *,
    edgecolor: str = "#000000",
    facecolor: str = "none",
    linewidth: float = 1.4,
) -> int:
    """Subtask 33 (D4): overlay black rectangle outlines on each baffle patch.

    Reads ``VTK/baffle_*/`` patch files alongside the case-volume VTK and
    draws a matplotlib Rectangle for each baffle's xy bbox on top of the
    field render. Returns the number of baffles drawn so callers can log
    or assert on it.

    Default styling: solid black 1.4pt, no fill — visually distinct from
    streamline / quiver / contourf layers below. Caller can tune via
    kwargs if a specific plate needs lighter / heavier weight.
    """
    from matplotlib.patches import Rectangle
    case_dir = Path(vtk_path).parent.parent
    vtk_root = case_dir / "VTK"
    if not vtk_root.is_dir():
        return 0
    n = 0
    for d in sorted(vtk_root.iterdir()):
        if not d.is_dir() or "baffle" not in d.name:
            continue
        files = sorted(d.glob("*.vtk"))
        if not files:
            continue
        try:
            mesh = pv.read(str(files[-1]))
        except Exception:
            continue
        b = mesh.bounds
        x0, x1, y0, y1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
        ax.add_patch(Rectangle(
            (x0, y0), x1 - x0, y1 - y0,
            edgecolor=edgecolor, facecolor=facecolor,
            linewidth=linewidth, zorder=10,
        ))
        n += 1
    return n


def _side_colorbar(fig, ax, mappable, label: str = "",
                   ticks=None, tick_labels=None, size: str = "3%",
                   pad: float = 0.12, side: str = "right"):
    """Add a side colorbar tied to the plot axes height.

    Convention (per Nate's 2026-05-08 layout direction): all colormap
    plates have the colorbar on the RIGHT and the map on the LEFT,
    height-matched to the axes via ``make_axes_locatable``. The plate
    is then saved with ``bbox_inches='tight'`` so the figure crops
    snugly around plot + colorbar with no wasted vertical or horizontal
    whitespace.
    """
    from mpl_toolkits.axes_grid1 import make_axes_locatable
    divider = make_axes_locatable(ax)
    cax = divider.append_axes(side, size=size, pad=pad)
    kwargs = {}
    if ticks is not None:
        kwargs["ticks"] = ticks
    cbar = fig.colorbar(mappable, cax=cax, **kwargs)
    if label:
        cax.set_ylabel(label, fontsize=10)
        cax.yaxis.set_label_position(side)
    if side == "left":
        cax.yaxis.tick_left()
    if tick_labels is not None:
        cax.set_yticklabels(tick_labels)
    return cbar, cax


# Subtask 27 (Z1): the regular-grid sampling and wall-distance helpers moved
# into `fishflow.metrics.geometry` so the engine and render share one
# definition. Render keeps thin wrappers for backwards compatibility — the
# rest of plates.py imports them by name.
from fishflow.metrics.geometry import (
    sample_field_on_grid as _sample_field_on_grid,
    wall_distance_grid as _wall_distance_grid,
)


def _figure_for_mesh(mesh, target_width_in: float = 12.0,
                     title_pad_in: float = 0.5,
                     side_pad_in: float = 1.4):
    """Create a matplotlib figure sized to the mesh's xy aspect ratio.

    target_width_in is the *plot* width budget; the figure is wider by
    side_pad_in to accommodate the left colorbar + tick labels, and
    taller by title_pad_in for the title above the plot.
    """
    import matplotlib.pyplot as plt
    bounds = mesh.bounds
    x_extent = max(bounds[1] - bounds[0], 1e-9)
    y_extent = max(bounds[3] - bounds[2], 1e-9)
    aspect = x_extent / y_extent
    plot_height = target_width_in / aspect
    fig_width = target_width_in + side_pad_in
    fig_height = plot_height + title_pad_in
    return plt.subplots(figsize=(fig_width, fig_height), dpi=120)


def _trim_whitespace(png_path: Path, pad_px: int = 12) -> None:
    """Crop near-white borders from a PyVista off-screen screenshot.

    PyVista's ``view_xy()`` framing pads the mesh inside the plotter's
    window-sized canvas. When the mesh aspect ratio doesn't match the
    canvas (PLATE_SIZE 1200x800 = 1.5:1 vs chamfered 2-pool 6x2.5m =
    2.4:1), the resulting PNG has substantial white letterbox bars
    that compress the actual flow visualization when scaled to fit a
    half-page-tall report layout.

    PIL bounding-box detection on the difference from a pure-white
    background trims those bars; ``pad_px`` adds a small margin back
    so axis ticks / colorbar text don't get cropped flush to the edge.
    """
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return  # PIL not installed; leave the PNG untouched.
    try:
        img = Image.open(png_path)
        if img.mode != "RGB":
            img = img.convert("RGB")
        bg = Image.new(img.mode, img.size, (255, 255, 255))
        diff = ImageChops.difference(img, bg)
        bbox = diff.getbbox()
    except Exception:
        return
    if bbox is None:
        return  # entirely white image — nothing to trim
    w, h = img.size
    left, top, right, bottom = bbox
    if (right - left) >= w - 2 and (bottom - top) >= h - 2:
        return  # nothing meaningful to crop (image already tight)
    left = max(0, left - pad_px)
    top = max(0, top - pad_px)
    right = min(w, right + pad_px)
    bottom = min(h, bottom + pad_px)
    img.crop((left, top, right, bottom)).save(png_path)


def render_velocity_contour(vtk_path: Path, output: Path, title: str = "") -> Path:
    """Render |U| contour, top-down view, viridis colormap.

    Matplotlib-based (subtask 25 layout convention): plot fills the figure
    tightly per the mesh aspect; colorbar on the LEFT, height-matched to
    the plot axes via make_axes_locatable.
    """
    import matplotlib.pyplot as plt
    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    X, Y, U, valid = _sample_field_on_grid(mesh, "U_magnitude")
    fig, ax = _figure_for_mesh(mesh)
    if title:
        ax.set_title(title, fontsize=12)
    cf = ax.contourf(X, Y, np.where(valid, U, np.nan), levels=20, cmap="viridis")
    _side_colorbar(fig, ax, cf, label="|U| (m/s)")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


def render_velocity_with_streamlines(
    vtk_path: Path,
    output: Path,
    n_streamlines: int = 25,
    title: str = "",
) -> Path:
    """Velocity contour with 2D streamlines, top-down view, viridis colormap.

    Matplotlib-based (subtask 25 layout convention): plot tight to figure;
    colorbar on the right, height-matched to plot. Velocity sampled on a
    regular grid; streamlines drawn via matplotlib.streamplot (2D
    integration on the depth-averaged velocity field — equivalent to
    PyVista's 3D integration for our 2D-thin meshes).
    """
    import matplotlib.pyplot as plt
    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    # Sample velocity components on a regular grid
    n_x = 200
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]
    n_y = max(20, int(round(n_x * y_extent / max(x_extent, 1e-9))))
    x_grid = np.linspace(bounds[0], bounds[1], n_x)
    y_grid = np.linspace(bounds[2], bounds[3], n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)
    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)
    if "U" not in sampled.point_data:
        raise ValueError(f"No 'U' field on {vtk_path}")
    U = np.asarray(sampled["U"]).reshape(X.shape + (3,))
    Ux = U[..., 0]
    Uy = U[..., 1]
    Umag = np.sqrt(Ux**2 + Uy**2)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
        Umag = np.where(valid, Umag, np.nan)
    fig, ax = _figure_for_mesh(mesh)
    if title:
        ax.set_title(title, fontsize=12)
    cf = ax.contourf(X, Y, Umag, levels=20, cmap="viridis", alpha=0.85)
    # streamplot expects monotonic 1D x and y arrays + 2D U/V
    Ux_plot = np.where(np.isfinite(Umag), Ux, 0.0)
    Uy_plot = np.where(np.isfinite(Umag), Uy, 0.0)
    try:
        ax.streamplot(
            x_grid, y_grid, Ux_plot, Uy_plot,
            density=1.6, color="white", linewidth=0.8, arrowsize=0.8,
        )
    except Exception:
        pass  # degenerate field; skip streamlines, keep contour
    _side_colorbar(fig, ax, cf, label="|U| (m/s)")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


def render_velocity_quiver(
    vtk_path: Path,
    output: Path,
    title: str = "",
    n_x: int = 40,
) -> Path:
    """Velocity vector field as quiver arrows on a regular grid, top-down.

    Sampled velocity at a uniform grid via PyVista, drawn with matplotlib's
    quiver(). Arrow color encodes magnitude; arrow direction shows local flow
    direction. Useful for spotting recirculation, slot-jet orientation,
    stagnation regions — things streamlines obscure.

    n_x sets the grid density along x; y is sampled to keep cells roughly
    square in mesh coordinates.
    """
    import matplotlib.pyplot as plt

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds  # (xmin, xmax, ymin, ymax, zmin, zmax)
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]
    n_y = max(8, int(round(n_x * y_extent / x_extent)))

    # Inset 2% from boundaries to avoid sampling exactly on the wall
    inset_x = 0.02 * x_extent
    inset_y = 0.02 * y_extent
    x_grid = np.linspace(bounds[0] + inset_x, bounds[1] - inset_x, n_x)
    y_grid = np.linspace(bounds[2] + inset_y, bounds[3] - inset_y, n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)

    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)

    if "U" not in sampled.point_data:
        raise ValueError(f"No 'U' vector field sampled from {vtk_path}")
    U = np.asarray(sampled["U"]).reshape(X.shape + (3,))
    Ux = U[..., 0]
    Uy = U[..., 1]
    Umag = np.sqrt(Ux**2 + Uy**2)

    # vtkValidPointMask is 1 for cells inside the mesh, 0 for outside (baffles, etc.)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
    else:
        valid = np.ones_like(X, dtype=bool)

    fig, ax = plt.subplots(figsize=(PLATE_SIZE[0] / 100, PLATE_SIZE[1] / 100), dpi=100)
    if title:
        ax.set_title(title, fontsize=12)

    # Background: faint velocity-magnitude contour for context
    cf = ax.contourf(X, Y, np.where(valid, Umag, np.nan), levels=20, cmap="viridis", alpha=0.4)

    # Paint invalid (baffle) cells explicitly white — without this the
    # contourf's color interpolation across small baffle NaN gaps in
    # high-velocity regions (e.g. the top-middle baffle adjacent to the
    # slot-jet ribbon) visually drowns the baffle.
    ax.contourf(X, Y, valid.astype(float),
                levels=[-0.5, 0.5], colors=["white"], zorder=2)

    # Foreground: quiver arrows colored by magnitude. Index-mask invalid
    # cells (zero-length-arrow heads at baffle cells leaked through when
    # using np.where(valid, Ux, 0.0)).
    q = ax.quiver(
        X[valid], Y[valid], Ux[valid], Uy[valid], Umag[valid],
        cmap="viridis",
        pivot="middle",
        scale=None,         # auto-scale
        scale_units="xy",
        width=0.003,
        headwidth=4,
        headlength=4,
    )
    _side_colorbar(fig, ax, cf, label="|U| (m/s)")

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


def render_tke_contour(vtk_path: Path, output: Path, title: str = "") -> Path:
    """TKE (k field) contour, top-down view, inferno colormap.

    Matplotlib-based (subtask 25 layout convention): plot tight to figure;
    colorbar on the right, height-matched to plot.
    """
    import matplotlib.pyplot as plt
    mesh = pv.read(str(vtk_path))
    if "k" not in mesh.point_data and "k" not in mesh.cell_data:
        raise ValueError(f"No 'k' field in {vtk_path}; cannot render TKE plate")
    bounds = mesh.bounds
    X, Y, K, valid = _sample_field_on_grid(mesh, "k")
    fig, ax = _figure_for_mesh(mesh)
    if title:
        ax.set_title(title, fontsize=12)
    cf = ax.contourf(X, Y, np.where(valid, K, np.nan), levels=20, cmap="inferno")
    _side_colorbar(fig, ax, cf, label="TKE k (m²/s²)")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# ── Subtask 10: Slate A — zone overlay ────────────────────────────────────────

# Stable color assignment for canonical zone names so different runs of the
# same mesh produce visually-comparable plates. Names not listed here cycle
# through the matplotlib `tab10` palette.
_ZONE_COLORS: dict[str, str] = {
    "entrance": "#1f77b4",     # blue
    "pool_body": "#2ca02c",    # green
    "slot": "#ff7f0e",         # orange
    "pool_1": "#9ecae1",       # light blue
    "pool_2": "#a1d99b",       # light green
}
_FALLBACK_PALETTE = (
    "#9467bd", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
)


def _zone_color(name: str, idx: int) -> str:
    if name in _ZONE_COLORS:
        return _ZONE_COLORS[name]
    return _FALLBACK_PALETTE[idx % len(_FALLBACK_PALETTE)]


# ── Subtask 15: container vs terminal zone classification ─────────────────────

def _zone_xy_bbox(zone, mesh_bounds: tuple[float, ...]) -> tuple[float, float, float, float]:
    """Resolve a zone's xy bbox, substituting mesh extent for unconstrained axes."""
    if zone.x_range is not None:
        x0, x1 = zone.x_range
    else:
        x0, x1 = mesh_bounds[0], mesh_bounds[1]
    if zone.y_range is not None:
        y0, y1 = zone.y_range
    else:
        y0, y1 = mesh_bounds[2], mesh_bounds[3]
    return float(x0), float(x1), float(y0), float(y1)


def _bbox_contains(outer: tuple[float, float, float, float],
                   inner: tuple[float, float, float, float]) -> bool:
    """True iff `inner` is fully inside (or equal to) `outer` on both axes."""
    ox0, ox1, oy0, oy1 = outer
    ix0, ix1, iy0, iy1 = inner
    return (ox0 <= ix0 and ix1 <= ox1 and oy0 <= iy0 and iy1 <= oy1)


def _classify_zones(zones, mesh_bounds: tuple[float, ...]) -> dict[str, str]:
    """Map zone_name → "container" | "terminal" by pure 2D bbox geometry.

    A zone is a *container* iff at least one OTHER declared zone's xy bbox is
    fully inside it. Equal bboxes between two distinct zones flag a config
    error: log to stderr and treat both as terminal so the renderer doesn't
    silently hide either.
    """
    bboxes = {z.name: _zone_xy_bbox(z, mesh_bounds) for z in zones}
    classification: dict[str, str] = {name: "terminal" for name in bboxes}

    for outer_name, outer_bbox in bboxes.items():
        for inner_name, inner_bbox in bboxes.items():
            if outer_name == inner_name:
                continue
            if _bbox_contains(outer_bbox, inner_bbox):
                # Equal-bbox check: if inner also contains outer, this is a
                # config error (two zones with identical bboxes). Don't classify
                # either as container; render both terminal.
                if _bbox_contains(inner_bbox, outer_bbox):
                    print(
                        f"WARNING: zones {outer_name!r} and {inner_name!r} have "
                        "identical bboxes — rendering both as terminal. Fix "
                        "the duplicate in zones.json.",
                        file=sys.stderr,
                    )
                    continue
                classification[outer_name] = "container"
                break
    return classification


def render_zone_overlay(
    vtk_path: Path,
    zones_json_path: Path,
    output: Path,
    title: str = "",
    features: list | None = None,
) -> Path:
    """Top-down render of the mesh with zones from zones.json overlaid.

    Each zone is drawn as a semi-transparent filled rectangle (from its
    bbox) with a distinctive color, labeled by name. The faint velocity
    contour is shown for spatial context. A flow-direction arrow points
    left-to-right (FishFlow convention).

    If `zones_json_path` is missing or declares no zones, renders a "no
    zones declared" plate — still useful as a visual confirmation that
    adult zone-scoped rules cannot run on this mesh.

    Subtask 21: when `features` is provided (a list of Feature dicts from
    `metrics.features`, populated by the extractor's feature-detection
    layer in subtask 19b), each detected feature is overlaid on top of the
    zone bboxes. Zones drop to a faint dotted style so the engineer sees
    both *what was declared* (zones — search constraints) and *what was
    detected* (features — the actual measurement units). Feature outlines:
    valid pockets in green, valid jets in red/orange, too_small features
    in muted grey with "(too small)" annotation.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from fishflow.metrics.extractor import load_zones_from_json

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds  # (xmin, xmax, ymin, ymax, zmin, zmax)
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]

    # Faint velocity background for context (sampled grid, like quiver)
    n_x = 80
    n_y = max(8, int(round(n_x * y_extent / max(x_extent, 1e-9))))
    x_grid = np.linspace(bounds[0], bounds[1], n_x)
    y_grid = np.linspace(bounds[2], bounds[3], n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)
    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)
    Umag = np.asarray(sampled["U_magnitude"]).reshape(X.shape) if "U_magnitude" in sampled.point_data else np.zeros_like(X)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
        Umag = np.where(valid, Umag, np.nan)

    fig, ax = plt.subplots(figsize=(PLATE_SIZE[0] / 100, PLATE_SIZE[1] / 100), dpi=100)
    if title:
        ax.set_title(title, fontsize=12)
    ax.contourf(X, Y, Umag, levels=20, cmap="Greys", alpha=0.35)

    # Draw mesh outline
    ax.add_patch(Rectangle(
        (bounds[0], bounds[2]), x_extent, y_extent,
        fill=False, edgecolor="black", linewidth=1.5,
    ))

    # Load zones
    zones = load_zones_from_json(Path(zones_json_path)) if Path(zones_json_path).is_file() else []

    if not zones:
        ax.text(
            (bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2,
            "No zones declared for this mesh\n(adult zone-scoped rules unavailable)",
            ha="center", va="center", fontsize=14, color="firebrick",
            bbox={"facecolor": "white", "edgecolor": "firebrick", "alpha": 0.8, "pad": 8},
        )
    else:
        # Subtask 15: classify each zone as container (fully encloses ≥1 other
        # zone — render outline-only with label outside the bbox) or terminal
        # (no contained zones — render filled translucent as before).
        classification = _classify_zones(zones, bounds)
        # Vertical offset for "label outside" placement (5% of mesh y-extent).
        label_offset = 0.05 * y_extent

        for idx, zone in enumerate(zones):
            x0, x1, y0, y1 = _zone_xy_bbox(zone, bounds)
            color = _zone_color(zone.name, idx)
            cx = (x0 + x1) / 2
            kind = classification.get(zone.name, "terminal")

            # Subtask 21: when features are present, drop zones to a faint
            # dotted style so detected features visually dominate. The zone
            # bboxes still convey "search constraints" but don't compete with
            # features for the engineer's eye.
            zone_alpha = 0.10 if features else 0.30
            zone_lw = 1.2 if features else 2.5
            zone_linestyle = ":" if features else "-"

            if kind == "container":
                # Outline-only — no fill, thicker edge so it stands out from
                # the terminal zones' translucent fills underneath.
                ax.add_patch(Rectangle(
                    (x0, y0), x1 - x0, y1 - y0,
                    facecolor="none", edgecolor=color,
                    linewidth=zone_lw, linestyle=zone_linestyle,
                ))
                # Label-outside placement. Default: above the bbox top edge.
                # Edge cases: if there's no room above (bbox top at/near mesh
                # top), drop below the bbox bottom. If there's no room either
                # way (zone spans full y-extent), tuck inside at top-center.
                room_above = (bounds[3] - y1) >= label_offset
                room_below = (y0 - bounds[2]) >= label_offset
                if room_above:
                    label_y = y1 + label_offset * 0.6
                    label_va = "bottom"
                elif room_below:
                    label_y = y0 - label_offset * 0.6
                    label_va = "top"
                else:
                    label_y = y1 - label_offset * 0.4
                    label_va = "top"
                ax.text(
                    cx, label_y, zone.name,
                    ha="center", va=label_va,
                    fontsize=11, fontweight="bold", color="black",
                    bbox={"facecolor": "white", "edgecolor": color,
                          "alpha": 0.9, "pad": 4, "linewidth": 1.5},
                    clip_on=False,
                )
            else:
                # Terminal — translucent fill + interior label (legacy).
                ax.add_patch(Rectangle(
                    (x0, y0), x1 - x0, y1 - y0,
                    facecolor=color, edgecolor=color,
                    alpha=zone_alpha, linewidth=zone_lw,
                    linestyle=zone_linestyle,
                ))
                cy = (y0 + y1) / 2
                ax.text(
                    cx, cy, zone.name,
                    ha="center", va="center",
                    fontsize=11, fontweight="bold", color="black",
                    bbox={"facecolor": "white", "edgecolor": color,
                          "alpha": 0.8, "pad": 4},
                )

    # Subtask 21 — overlay detected features (pockets / jets) when supplied.
    # Drawn on top of the zone bboxes (which were dimmed to dotted above).
    legend_handles_features: list = []
    if features:
        from matplotlib.patches import Patch
        # Counter per type for label numbering ("pocket #1, #2, …").
        type_counters: dict[str, int] = {}
        for f in features:
            ftype = f.get("feature_type", "unknown")
            valid = f.get("validity") == "valid"
            type_counters[ftype] = type_counters.get(ftype, 0) + 1
            idx = type_counters[ftype]
            color, short_name, sub_label = _feature_overlay_style(ftype, valid)
            bbox = f.get("bbox_xy")
            if not bbox or len(bbox) != 4:
                continue
            fx0, fx1, fy0, fy1 = bbox
            ax.add_patch(Rectangle(
                (fx0, fy0), fx1 - fx0, fy1 - fy0,
                facecolor="none", edgecolor=color,
                linewidth=2.0 if valid else 1.5,
                linestyle="-" if valid else "--",
                alpha=0.95 if valid else 0.65,
                zorder=5,
            ))
            cx_f = (fx0 + fx1) / 2
            cy_f = (fy0 + fy1) / 2
            stat_text = _feature_stat_blurb(f)
            label_text = f"{short_name} #{idx}" + (f"\n{stat_text}" if stat_text else "")
            if not valid:
                label_text += "\n(too small)"
            ax.text(
                cx_f, cy_f, label_text,
                ha="center", va="center",
                fontsize=8, fontweight="bold", color="black",
                bbox={"facecolor": "white", "edgecolor": color,
                      "alpha": 0.85, "pad": 3, "linewidth": 1.0},
                zorder=6,
            )
            legend_handles_features.append(Patch(
                facecolor="none", edgecolor=color,
                linewidth=2.0 if valid else 1.5,
                linestyle="-" if valid else "--",
                label=f"{sub_label} ({short_name} #{idx})",
            ))

    # Flow direction arrow (left→right convention)
    arrow_y = bounds[3] + 0.04 * y_extent
    ax.annotate(
        "flow", xy=(bounds[0] + 0.85 * x_extent, arrow_y),
        xytext=(bounds[0] + 0.05 * x_extent, arrow_y),
        arrowprops={"arrowstyle": "->", "lw": 2, "color": "navy"},
        fontsize=10, color="navy", ha="left", va="center",
        annotation_clip=False,
    )

    if legend_handles_features:
        # Legend describing the feature outlines (zones already labeled in-place)
        ax.legend(
            handles=legend_handles_features,
            loc="lower center", bbox_to_anchor=(0.5, -0.15),
            fontsize=8, frameon=True, ncol=2,
        )

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3] + 0.10 * y_extent)

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# Subtask 21 — feature-overlay styling
def _feature_overlay_style(feature_type: str, valid: bool) -> tuple[str, str, str]:
    """Return (color, short_name, legend_sublabel) for a feature outline."""
    if feature_type == "low_velocity_pocket":
        if valid:
            return ("#2ca02c", "pocket", "valid pocket (low V)")
        return ("#888888", "pocket", "too-small pocket")
    if feature_type == "high_velocity_jet":
        if valid:
            return ("#d62728", "jet", "valid jet (high V)")
        return ("#888888", "jet", "too-small jet")
    return ("#7f7f7f", feature_type, feature_type)


def _feature_stat_blurb(f: dict) -> str:
    """One-line stat summary for the feature label."""
    ftype = f.get("feature_type", "")
    if ftype == "low_velocity_pocket":
        m = f.get("mean")
        if m is not None:
            return f"V_mean={float(m):.3f}"
    if ftype == "high_velocity_jet":
        p = f.get("p95")
        if p is not None:
            return f"p95={float(p):.3f}"
    return ""


# ── Subtask 10: Slate B — fish-compatibility colormap ─────────────────────────

# Anchor points for the compatibility colormap. score → color.
# Score 1.0 = comfortable (dark green), 0.0 = exceeds burst (deep red).
_COMPAT_ANCHORS = (
    (0.00, "#7a1818"),   # deep red — V > burst
    (0.30, "#e8842b"),   # orange — between design and burst
    (0.50, "#f0ad4e"),   # yellow — at design_max_in_slot
    (0.70, "#5cb85c"),   # green — between sustained and 0.5×sustained
    (1.00, "#1f6e2c"),   # dark green — comfortable, V ≤ 0.5 × sustained
)


def _compatibility_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list(
        "fish_compatibility",
        [(s, c) for s, c in _COMPAT_ANCHORS],
        N=256,
    )


def _compatibility_score(v_mag: float, thresholds: dict) -> float:
    """Return a [0, 1] biological compatibility score for velocity v_mag.

    Bands (read top→bottom — the threshold values come from
    `velocity_thresholds_mps` in the species thresholds.json):

        V ≤ 0.5 × sustained_swim_max          → 1.0      (comfortable)
        0.5 × sustained ≤ V ≤ sustained        → 1.0 → 0.7 (linear)
        sustained ≤ V ≤ design_max_in_slot     → 0.7 → 0.5 (linear)
        design_max_in_slot ≤ V ≤ burst_swim_max → 0.5 → 0.3 (linear)
        V > burst_swim_max                      → 0.0      (exceeds capacity)

    The breakpoints map to the colormap anchors above so a score of 0.5 lands
    on the visible "yellow at design_max_in_slot" boundary, 0.7 on the
    sustained-swim boundary, and so on.

    Subtask 17 update: the prior `attraction_flow_min` per-cell lower-bound
    penalty has been removed. As of subtask 16 the rule reads
    `zones.entrance.velocity_magnitude.p95 ≥ 2.0 m/s` — a zone-aggregate
    percentile that has no faithful per-cell visualization. Slate B is now
    just the calibrated upper-bound colormap; the attraction rule surfaces
    via the verdict engine and Slate C legend text.
    """
    velocity = thresholds.get("velocity_thresholds_mps", {})
    sustained = float(velocity["sustained_swim_max"]["value"])
    design = float(velocity["design_max_in_slot"]["value"])
    burst = float(velocity["burst_swim_max"]["value"])

    v = max(0.0, float(v_mag))

    if v >= burst:
        score = 0.0
    elif v >= design:
        # 0.5 → 0.3 between design and burst
        frac = (v - design) / max(burst - design, 1e-9)
        score = 0.5 - 0.2 * frac
    elif v >= sustained:
        # 0.7 → 0.5 between sustained and design
        frac = (v - sustained) / max(design - sustained, 1e-9)
        score = 0.7 - 0.2 * frac
    elif v >= 0.5 * sustained:
        # 1.0 → 0.7 between 0.5×sustained and sustained
        frac = (v - 0.5 * sustained) / max(0.5 * sustained, 1e-9)
        score = 1.0 - 0.3 * frac
    else:
        score = 1.0

    return float(max(0.0, min(1.0, score)))


def render_fish_compatibility(
    vtk_path: Path,
    thresholds_json_path: Path,
    output: Path,
    species_name: str = "",
    life_stage: str = "",
    title: str = "",
    zones_json_path: Path | None = None,
) -> Path:
    """Top-down render with per-cell biological compatibility colormap.

    Cells colored by `_compatibility_score(|U|, thresholds)`. Threshold
    contour lines drawn on top: solid at sustained_swim_max, dashed at
    burst_swim_max. Velocity-only (TKE / vorticity penalties deferred per
    subtask 10).

    Subtask 17 update: Slate B no longer carries an attraction-flow
    per-cell penalty. The adult `attraction_flow_min` rule shape changed in
    subtask 16 from per-cell minimum (mean ≥ 1.2) to zone-aggregate
    percentile (`zones.entrance.velocity_magnitude.p95 ≥ 2.0`), and a
    zone-percentile aggregate has no faithful per-cell visualization —
    capping cells where V_local < threshold misrepresents the rule
    semantics. Slate B is now the calibrated upper-bound colormap and
    nothing else; the attraction rule surfaces via the verdict engine and
    Slate C legend text. The `zones_json_path` argument is retained for
    API stability and future zone-aware coloring (deferred to converge-
    and-detect) but is no longer consumed for the attraction penalty.
    """
    import json
    import matplotlib.pyplot as plt

    thresholds = json.loads(Path(thresholds_json_path).read_text(encoding="utf-8"))
    velocity = thresholds.get("velocity_thresholds_mps", {})
    sustained = float(velocity["sustained_swim_max"]["value"])
    design = float(velocity["design_max_in_slot"]["value"])
    burst = float(velocity["burst_swim_max"]["value"])

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]

    # Sample to a regular grid (matches quiver pattern)
    n_x = 200
    n_y = max(20, int(round(n_x * y_extent / max(x_extent, 1e-9))))
    x_grid = np.linspace(bounds[0], bounds[1], n_x)
    y_grid = np.linspace(bounds[2], bounds[3], n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)
    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)
    if "U_magnitude" not in sampled.point_data:
        raise ValueError(f"No 'U_magnitude' sampled from {vtk_path}")
    Umag = np.asarray(sampled["U_magnitude"]).reshape(X.shape)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
    else:
        valid = np.ones_like(X, dtype=bool)

    # Subtask 17: single-step compatibility score from the calibrated upper-bound
    # bands. The attraction-flow lower-bound penalty was removed when subtask 16
    # changed that rule's shape from per-cell minimum to zone-aggregate p95.
    score_grid = np.vectorize(
        lambda v: _compatibility_score(v, thresholds)
    )(Umag)
    score_grid = np.where(valid, score_grid, np.nan)

    fig, ax = plt.subplots(figsize=(PLATE_SIZE[0] / 100, PLATE_SIZE[1] / 100), dpi=100)
    if title:
        ax.set_title(title, fontsize=12)
    cmap = _compatibility_cmap()
    cf = ax.contourf(X, Y, score_grid, levels=np.linspace(0.0, 1.0, 21),
                     cmap=cmap, vmin=0.0, vmax=1.0)

    # Threshold contour lines on the underlying velocity field
    Umag_for_contour = np.where(valid, Umag, np.nan)
    contour_kwargs = {"colors": "black", "linewidths": 1.2}
    try:
        cs1 = ax.contour(X, Y, Umag_for_contour, levels=[sustained],
                         linestyles="solid", **contour_kwargs)
        ax.clabel(cs1, fmt=f"sustained {sustained:g} m/s", inline=True, fontsize=8)
    except Exception:
        pass
    try:
        cs2 = ax.contour(X, Y, Umag_for_contour, levels=[burst],
                         linestyles="dashed", **contour_kwargs)
        ax.clabel(cs2, fmt=f"burst {burst:g} m/s", inline=True, fontsize=8)
    except Exception:
        pass

    # Tie the colorbar height to the plot's axes height (not figure height).
    # The plot has aspect 6:2.5 ≈ 2.4:1 (wide, short) under set_aspect('equal');
    # a default-positioned colorbar would render ~2.4× taller than the plot,
    # leaving the green/yellow/orange/red bands visually disconnected from
    # the spatial regions they encode. make_axes_locatable forces the
    # colorbar axes to match the plot axes height; bbox_inches="tight" on
    # save then crops the unused vertical space so the final image is
    # wider-and-shorter — both plot and colorbar visible at full resolution.
    # No `label=` on the colorbar — the figure title already says
    # "... — Fish compatibility (adult chinook)"; a sideways-rotated
    # "Compatibility (adult chinook)" along the colorbar would just repeat it.
    from mpl_toolkits.axes_grid1 import make_axes_locatable
    divider = make_axes_locatable(ax)
    cax = divider.append_axes("right", size="3%", pad=0.12)
    # Tick labels carry the verbal anchor (comfortable / sustained / etc.);
    # the redundant "1.0 —", "0.7 —", etc. numeric prefixes are dropped per
    # Nate's 2026-05-08 polish — the score scale is implied by the colormap
    # gradient. Endpoint anchors "1" and "0" are added as separate text
    # annotations above and below the colorbar so the reader still sees the
    # 0–1 scoring range without it being repeated 5 times.
    cbar = fig.colorbar(cf, cax=cax, ticks=[0.0, 0.3, 0.5, 0.7, 1.0])
    cbar.ax.set_yticklabels([
        f"exceeds burst ({burst:g})",
        "burst-only",
        f"design ({design:g})",
        f"sustained ({sustained:g})",
        "comfortable",
    ])
    # Endpoint "1" (top) and "0" (bottom) labels — slim, bold, centered
    # above and below the colorbar (NOT to its left, which would put them
    # inside the main plot area). transAxes uses cax's local coords.
    cax.text(0.5, 1.04, "1", transform=cax.transAxes,
             ha="center", va="bottom", fontsize=11, fontweight="bold")
    cax.text(0.5, -0.04, "0", transform=cax.transAxes,
             ha="center", va="top", fontsize=11, fontweight="bold")

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# ── Pocket-rest compatibility plate ────────────────────────────────────────────
#
# Cannibalised from `render_fish_compatibility` (the swim-capacity colormap)
# but anchored on the species' resting-pool velocity threshold instead. The
# swim-capacity plate is keyed off `velocity_thresholds_mps` (sustained_swim_max,
# design_max_in_slot, burst_swim_max — the upper-bound bands that say "can the
# fish swim through this cell"). This plate is keyed off `design_max_in_pool`'s
# value (~0.30 m/s for adult chinook — the resting-pool average-velocity
# criterion from NMFS-2023 §5.9.2.3.3) — the upper bound that says "can the
# fish hold position and rest in this cell". Using the same colormap so the
# two plates read consistently: green = good for the rule, red = bad.
#
# Threshold band design:
#     V ≤ 0.5 × pocket_max  → 1.0  (well below threshold — strong resting habitat)
#     0.5–1.0 × pocket_max  → 1.0 → 0.7 (linear; at threshold = 0.7)
#     1.0–2.0 × pocket_max  → 0.7 → 0.5 (linear; 2× threshold = 0.5)
#     2.0–3.0 × pocket_max  → 0.5 → 0.3 (linear; pocket-detection seed lives here)
#     V > 3 × pocket_max    → 0.0  (well above threshold — no resting possible)
#
# Highlights places of interest more directly than the hand-authored bbox
# zones do — engineers see exactly where the resting-velocity budget is met
# without needing to know which cells fall in which zone bbox.

def _pocket_score(v_mag: float, pocket_max: float) -> float:
    """[0, 1] resting-suitability score for velocity v_mag against pocket_max."""
    if pocket_max <= 0:
        return 0.0
    v = max(0.0, float(v_mag))
    if v >= 3.0 * pocket_max:
        return 0.0
    if v >= 2.0 * pocket_max:
        frac = (v - 2.0 * pocket_max) / max(pocket_max, 1e-9)
        return float(max(0.0, min(1.0, 0.5 - 0.2 * frac)))
    if v >= pocket_max:
        frac = (v - pocket_max) / max(pocket_max, 1e-9)
        return float(max(0.0, min(1.0, 0.7 - 0.2 * frac)))
    if v >= 0.5 * pocket_max:
        frac = (v - 0.5 * pocket_max) / max(0.5 * pocket_max, 1e-9)
        return float(max(0.0, min(1.0, 1.0 - 0.3 * frac)))
    return 1.0


def render_pocket_compatibility(
    vtk_path: Path,
    thresholds_json_path: Path,
    output: Path,
    species_name: str = "",
    life_stage: str = "",
    title: str = "",
) -> Path:
    """Top-down render with per-cell resting-pocket compatibility colormap.

    Threshold-anchored sister to ``render_fish_compatibility`` — cells colored
    by ``_pocket_score(|U|, pocket_max)`` where pocket_max is the species'
    resting-pool average-velocity criterion (``design_max_in_pool``). Fills
    the same visual role as zone bboxes for "where does resting habitat
    actually exist" but at per-cell resolution rather than rectangular bbox
    granularity.

    The black contour line lassos the **strong-resting** band — V ≤ 0.5 ×
    pocket_max — visually highlighting strong-resting islands within the
    broader below-threshold field. Engineers reading the plate see at a
    glance which sub-regions are strongest candidates for fish to actually
    hold position rather than just "below the rule's pass/fail line".
    """
    import json
    import matplotlib.pyplot as plt

    thresholds = json.loads(Path(thresholds_json_path).read_text(encoding="utf-8"))
    # Subtask 28: lasso velocity ceiling moved into
    # `pocket_count_minimum.filter_params.pocket_velocity_max_mps`. Use the
    # extractor's resolver for backwards-compatibility (it falls back to the
    # legacy `design_max_in_pool.value` when threshold files haven't migrated).
    from fishflow.metrics.extractor import _resolve_pocket_velocity_max
    pocket_max = _resolve_pocket_velocity_max(thresholds)
    if pocket_max is None:
        raise ValueError(
            f"pocket_count_minimum (or legacy design_max_in_pool) not present in "
            f"{thresholds_json_path}; pocket-compatibility plate requires a "
            "resting-pool threshold"
        )
    # Wall-clearance threshold: a fish doesn't truly rest pressed against a
    # baffle. Body-width plus fin clearance + lateral-line standoff scales
    # roughly as ~0.2 × fork_length (FL=0.85m → 0.17m for adult chinook;
    # FL=0.075m → 0.015m for juvenile). Below this distance from a wall the
    # cell's resting suitability is penalised even at zero velocity.
    fork_length_mm = (
        thresholds.get("size_assumptions", {})
        .get("fork_length_mm", {})
        .get("typical")
    )
    clearance_min_m = (float(fork_length_mm) / 1000.0 * 0.2
                       if fork_length_mm else 0.10)

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    X, Y, Umag, valid = _sample_field_on_grid(mesh, "U_magnitude")
    Umag = np.where(valid, Umag, np.nan)

    # Wall-distance penalty: clip(d / clearance_min, 0, 1). Cells that touch
    # the wall (d=0) score zero regardless of velocity; cells past
    # clearance_min get full credit.
    wall_d = _wall_distance_grid(valid, X, Y)
    wall_factor = np.clip(wall_d / max(clearance_min_m, 1e-9), 0.0, 1.0)

    score_grid = np.vectorize(lambda v: _pocket_score(v, pocket_max))(
        np.where(valid, Umag, 0.0)
    )
    score_grid = score_grid * wall_factor
    score_grid = np.where(valid, score_grid, np.nan)

    fig, ax = plt.subplots(figsize=(PLATE_SIZE[0] / 100, PLATE_SIZE[1] / 100), dpi=100)
    if title:
        ax.set_title(title, fontsize=12)
    cmap = _compatibility_cmap()
    cf = ax.contourf(X, Y, score_grid, levels=np.linspace(0.0, 1.0, 21),
                     cmap=cmap, vmin=0.0, vmax=1.0)

    # Subtask 51 (2026-05-14): two-tier lasso overlay from the canonical
    # detector. No more duplicated lasso logic — both the render plate's
    # contour AND the extractor's PocketSummary list come from one source
    # of truth (`detect_resting_components`). Counts + areas + lasso
    # positions cannot drift.
    #
    # Styles:
    #   - Strong tier valid:    solid black (preferred resting; diagnostic)
    #   - Broader tier valid:   dotted black (tolerable resting; verdict-scored)
    #   - Either tier disqualified (validity = "too_uniform"): gray dotted at
    #     low alpha (detector found it but biology disqualified — uniform
    #     slow zone, not a true pocket).
    from fishflow.metrics.geometry import detect_resting_components
    rule_block = thresholds.get("velocity_thresholds_mps", {}).get(
        "pocket_count_minimum", {}
    )
    fp_block = rule_block.get("filter_params", {}) if isinstance(rule_block, dict) else {}
    strong_mult = float(fp_block.get("strong_resting_multiplier", 0.5))
    broader_mult = float(fp_block.get("broader_resting_multiplier", 1.0))
    fl_m = (
        float(fork_length_mm) / 1000.0
        if fork_length_mm else 0.40
    )
    try:
        (
            strong_comps, broader_comps,
            X_det, Y_det, _Umag_det, _valid_det,
            _strong_mask_det, _broader_mask_det,
        ) = detect_resting_components(
            mesh, pocket_max=pocket_max, fork_length_m=fl_m,
            strong_multiplier=strong_mult, broader_multiplier=broader_mult,
        )
    except Exception:
        strong_comps = []
        broader_comps = []
        X_det = Y_det = None

    # Per-broader area-ratio + validity (mirror the extractor's logic so the
    # render's gray-deemphasized lasso matches the extractor's
    # `validity = "too_uniform"` pockets exactly).
    area_ratio_cutoff = float(fp_block.get("area_ratio_too_uniform_cutoff", 0.7))
    from fishflow.metrics.geometry import pair_strong_into_broader
    pairs = pair_strong_into_broader(strong_comps, broader_comps)
    broader_strong_area: dict[int, float] = {}
    for si, bi in pairs:
        if bi < 0:
            continue
        broader_strong_area[bi] = (
            broader_strong_area.get(bi, 0.0)
            + float(strong_comps[si].area_m2)
        )
    broader_disqualified = set()
    for bi, b in enumerate(broader_comps):
        if b.area_m2 <= 0.0:
            continue
        ratio = broader_strong_area.get(bi, 0.0) / float(b.area_m2)
        if ratio > area_ratio_cutoff:
            broader_disqualified.add(bi)
    strong_disqualified = {
        si for si, bi in pairs if bi in broader_disqualified
    }

    def _build_mask_from_components(components, indices):
        if not components or X_det is None:
            return None
        m = np.zeros(X_det.shape, dtype=bool)
        for idx in indices:
            m |= components[idx].grid_mask
        return m.astype(np.float32) if m.any() else None

    strong_valid_idx = [
        si for si in range(len(strong_comps))
        if si not in strong_disqualified
    ]
    broader_valid_idx = [
        bi for bi in range(len(broader_comps))
        if bi not in broader_disqualified
    ]
    disqualified_idx_b = list(broader_disqualified)
    disqualified_idx_s = list(strong_disqualified)

    mask_strong_valid = _build_mask_from_components(strong_comps, strong_valid_idx)
    mask_broader_valid = _build_mask_from_components(broader_comps, broader_valid_idx)
    mask_disqualified = None
    # Combine disqualified strong + broader cells into a single mask so
    # the gray-deemphasized lasso traces the OUTER envelope (broader)
    # while the inner strong region is visible underneath the colormap.
    if disqualified_idx_b or disqualified_idx_s:
        m = np.zeros(X_det.shape, dtype=bool)
        for bi in disqualified_idx_b:
            m |= broader_comps[bi].grid_mask
        # Strong-tier disqualified cells are a subset of the matched
        # broader's cells (or orphans without a broader parent — rare).
        # Either way OR-ing them in is safe.
        for si in disqualified_idx_s:
            m |= strong_comps[si].grid_mask
        if m.any():
            mask_disqualified = m.astype(np.float32)

    def _plot_lasso(mask: np.ndarray | None, *, color: str, linestyle: str,
                    linewidth: float, alpha: float = 1.0):
        if mask is None or X_det is None:
            return
        try:
            cs = ax.contour(X_det, Y_det, mask, levels=[0.5], colors="none")
            all_segs = list(cs.allsegs[0])
            cs.remove()
            for seg in all_segs:
                if seg.size == 0:
                    continue
                # Width filter already applied at the component level by
                # the detector — no need to re-filter here.
                ax.plot(seg[:, 0], seg[:, 1], color=color,
                        linewidth=linewidth, linestyle=linestyle,
                        alpha=alpha)
        except Exception:
            pass

    # Draw order: disqualified first (under) → broader (middle) → strong
    # (top), so solid strong contours visually rest "on top of" the
    # dotted broader envelope they're nested inside.
    _plot_lasso(mask_disqualified, color="gray", linestyle=":",
                linewidth=1.0, alpha=0.5)
    _plot_lasso(mask_broader_valid, color="black", linestyle=":",
                linewidth=1.0, alpha=0.85)
    _plot_lasso(mask_strong_valid, color="black", linestyle="-",
                linewidth=1.4)

    from mpl_toolkits.axes_grid1 import make_axes_locatable
    divider = make_axes_locatable(ax)
    cax = divider.append_axes("right", size="3%", pad=0.12)
    cbar = fig.colorbar(cf, cax=cax, ticks=[0.0, 0.3, 0.5, 0.7, 1.0])
    cbar.ax.set_yticklabels([
        f"≥ 3× threshold ({3 * pocket_max:.2g})",
        f"2× threshold ({2 * pocket_max:.2g})",
        f"at threshold ({pocket_max:g})",
        "below threshold",
        "strong resting",
    ])
    cax.text(0.5, 1.04, "1", transform=cax.transAxes,
             ha="center", va="bottom", fontsize=11, fontweight="bold")
    cax.text(0.5, -0.04, "0", transform=cax.transAxes,
             ha="center", va="top", fontsize=11, fontweight="bold")

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# ── Subtask 32: three-layer composite for jet / outlet plates ─────────────────
#
# Both the jet-compatibility and outlet-attraction plates render a three-layer
# composite that always shows informative content:
#
#   1. Background (always visible): grey wash + dark-grey isovel contour lines
#      at biologically-meaningful V values.
#   2. Stream identification (always present): adaptive mask V ≥
#      ``_STREAM_FRACTION_OF_MAX × max(V_valid)`` — the high-velocity ribbon
#      relative to whatever the flow regime happens to deliver. At low Q the
#      stream is identified by being relatively faster than its surroundings,
#      not by clearing an absolute threshold.
#   3. Stream coloring: cells in the stream colored by where their V sits in
#      the rule's biological band, using a plate-specific
#      ``LinearSegmentedColormap`` with anchor stops at threshold V values
#      and a fixed normalisation ``(0, burst_swim_max)`` so colors are
#      comparable across Q runs.
#
# The colorbar axis is **real V (m/s)**, not abstract score — tick anchors
# at the threshold V values, no 1/0 endpoint annotations.

# Fraction-of-max stream identification. 0.5 lands the stream around
# the upper half of the flow regime; tunable inline if replay validation
# shows the fraction needs adjusting.
# Subtask 43 (2026-05-13): the stream detector + its fraction-of-max
# constant moved to ``fishflow.metrics.geometry`` as the public
# ``identify_stream_mask`` + ``STREAM_FRACTION_OF_MAX``. Render path and
# extractor path now share one definition — single source of truth for
# "the jet." Re-exported here at the legacy underscore-private names so
# existing in-file callers keep working without churn.
from fishflow.metrics.geometry import (
    STREAM_FRACTION_OF_MAX as _STREAM_FRACTION_OF_MAX,
    identify_stream_mask as _identify_stream_mask,
)


def _render_grey_field_with_contours(
    ax,
    X: np.ndarray,
    Y: np.ndarray,
    V: np.ndarray,
    valid: np.ndarray,
    *,
    isovel_levels: list[float],
    background_color: str = "#e8e8e8",
    isovel_color: str = "#666666",
) -> None:
    """Layer 1 — light grey wash where the mesh is valid + dark-grey isovel
    contour lines on top. Always renders; the stream-coloring layer overdraws
    on the stream mask only.
    """
    grey_layer = np.where(valid, 0.0, np.nan)
    ax.contourf(
        X, Y, grey_layer,
        levels=[-0.5, 0.5],
        colors=[background_color],
    )
    if not valid.any():
        return
    Vmasked = np.where(valid, V, np.nan)
    iso_levels = sorted({lv for lv in isovel_levels if np.isfinite(lv)})
    if not iso_levels:
        return
    iso = ax.contour(
        X, Y, Vmasked,
        levels=iso_levels,
        colors=[isovel_color],
        linewidths=0.8,
    )
    try:
        ax.clabel(iso, inline=True, fontsize=8, fmt=lambda v: f"{v:.1f} m/s")
    except Exception:
        pass


def _jet_compatibility_cmap(burst: float, sustained: float, design: float):
    """Subtask 32: monotonic blue→green→yellow→red colormap for the jet
    compatibility (sustainable-swim) plate. Anchor stops are positioned at
    fractional V/burst so the colors land at the threshold V values when
    the plot is normalised over ``(0, burst)``. Single-ended: slow flow
    (V≈0) reads blue/safe; only fast flow reads warm.
    """
    from matplotlib.colors import LinearSegmentedColormap
    s = sustained / burst   # ≈ 0.299 for adult chinook (2.0 / 6.7)
    d = design / burst      # ≈ 0.358 for adult chinook (2.4 / 6.7)
    s = float(max(0.0, min(1.0, s)))
    d = float(max(s + 1e-3, min(1.0, d)))
    stops = [
        (0.0, "#1f3b80"),   # deep blue — slow / no swim challenge
        (s,    "#1f6e2c"),  # green — at sustained_swim_max
        (d,    "#daa520"),  # yellow — at design_max_in_slot
        (1.0,  "#7a1818"),  # deep red — at burst_swim_max
    ]
    return LinearSegmentedColormap.from_list("fishflow_jet_compat", stops, N=256)


def _outlet_attraction_cmap(
    burst: float, attraction_min: float, design: float,
):
    """Subtask 32: diverging red→yellow→green→yellow→red colormap for the
    outlet attraction plate. Anchor stops:

      0                            → red    (undetectable)
      0.5 × attraction_min         → yellow (approaching detectable)
      attraction_min               → green  (band starts)
      design_max_in_slot           → green  (band ends)
      0.5 × (design + burst)       → yellow (approaching too-fast)
      burst                        → red    (bounced)

    Plateau between attraction_min and design_max_in_slot reads "in the
    attraction band" (NMFS sweet spot). Visually distinct from the
    monotonic jet-compatibility map so the engineer can tell at a glance
    which biology is being scored.
    """
    from matplotlib.colors import LinearSegmentedColormap

    half_low = 0.5 * attraction_min
    half_high = 0.5 * (design + burst)
    # Normalise to the (0, burst) axis used by the colorbar. Clamp to [0, 1].
    def _f(v: float) -> float:
        return float(max(0.0, min(1.0, v / burst)))
    p_half_low = _f(half_low)
    p_amin = _f(attraction_min)
    p_design = _f(design)
    p_half_high = _f(half_high)
    # Ensure stops stay strictly increasing (defensive against edge configs).
    eps = 1e-3
    p_half_low = max(eps, p_half_low)
    p_amin = max(p_half_low + eps, p_amin)
    p_design = max(p_amin + eps, p_design)
    p_half_high = max(p_design + eps, p_half_high)
    p_half_high = min(1.0 - eps, p_half_high)
    stops = [
        (0.0, "#7a1818"),               # deep red — undetectable
        (p_half_low, "#daa520"),        # yellow — approaching detectable
        (p_amin, "#1f6e2c"),            # green — band start
        (p_design, "#1f6e2c"),          # green — band end (plateau)
        (p_half_high, "#daa520"),       # yellow — approaching too-fast
        (1.0, "#7a1818"),               # deep red — bounced
    ]
    return LinearSegmentedColormap.from_list(
        "fishflow_outlet_attraction", stops, N=256,
    )


def _color_stream_by_band(
    ax,
    X: np.ndarray,
    Y: np.ndarray,
    V: np.ndarray,
    stream_mask: np.ndarray,
    *,
    cmap,
    vmin: float,
    vmax: float,
):
    """Layer 3 — overlay colored cells on the stream-mask region, colored by
    V mapped through ``cmap`` over the fixed range ``(vmin, vmax)``. Returns
    the QuadContourSet (for colorbar attachment) or None when the mask is
    empty.
    """
    if not stream_mask.any():
        return None
    masked = np.where(stream_mask, V, np.nan)
    levels = np.linspace(vmin, vmax, 41)
    return ax.contourf(
        X, Y, masked,
        levels=levels,
        cmap=cmap, vmin=vmin, vmax=vmax,
        extend="both",
    )


def _attach_real_v_colorbar(
    fig,
    ax,
    mappable,
    *,
    burst: float,
    tick_anchors: list[tuple[float, str]],
):
    """Subtask 32 + 33: right-side colorbar pinned to real V (m/s).

    ``tick_anchors`` is a list of ``(V_value, threshold_name)`` pairs. The
    threshold-name is preserved in the API for caller diagnostics but is
    NOT shown on the colorbar — subtask 33 moves threshold-name context
    into the figure caption to free up horizontal plate space and snap
    the plot area to match the velocity_quiver / TKE colorbar convention
    (size="3%" pad=0.12, numeric ticks only).

    Falls through gracefully when ``mappable`` is None: renders an empty
    colorbar slot so the plate's footprint stays consistent across Q runs.
    """
    from mpl_toolkits.axes_grid1 import make_axes_locatable
    divider = make_axes_locatable(ax)
    cax = divider.append_axes("right", size="3%", pad=0.12)
    if mappable is None:
        cax.set_axis_off()
        return cax, None
    ticks = [v for v, _ in tick_anchors]
    labels = [f"{v:g}" for v, _ in tick_anchors]
    cbar = fig.colorbar(mappable, cax=cax, ticks=ticks)
    cbar.ax.set_yticklabels(labels)
    cbar.ax.set_ylabel("|U| (m/s)", rotation=270, labelpad=12, fontsize=9)
    cbar.ax.tick_params(labelsize=9)
    return cax, cbar


# ── Jet compatibility plate (sustainable-swim check, subtask 32 redesign) ─────

def render_jet_compatibility(
    vtk_path: Path,
    thresholds_json_path: Path,
    output: Path,
    species_name: str = "",
    life_stage: str = "",
    title: str = "",
) -> Path:
    """Top-down render of the sustainable-swim check (Z3 + subtask 32 polish).

    Three-layer composite:
      1. grey wash + isovel contours at sustained / design / burst (always),
      2. stream mask via fraction-of-max V (always present),
      3. stream cells colored by the monotonic blue→green→yellow→red
         jet-compatibility colormap pinned to ``(0, burst_swim_max)``.

    Engineers always see the velocity structure plus the stream interpretation
    — at low Q the stream is identified relative to its (slow) surroundings
    and colored blue ("slow but safe").

    Raises ValueError if the species' thresholds lack ``sustained_swim_max``.
    """
    import json
    import matplotlib.pyplot as plt

    thresholds = json.loads(Path(thresholds_json_path).read_text(encoding="utf-8"))
    velocity = thresholds.get("velocity_thresholds_mps", {})
    sustained_block = velocity.get("sustained_swim_max")
    if not isinstance(sustained_block, dict) or "value" not in sustained_block:
        raise ValueError(
            f"sustained_swim_max not present in {thresholds_json_path}; "
            "jet-compatibility (sustainable-swim) plate requires it"
        )
    sustained = float(sustained_block["value"])
    design = float(velocity["design_max_in_slot"]["value"])
    burst = float(velocity["burst_swim_max"]["value"])

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    X, Y, Umag, valid = _sample_field_on_grid(mesh, "U_magnitude")

    fig, ax = _figure_for_mesh(mesh)
    if title:
        ax.set_title(title, fontsize=12)

    # Layer 1 — grey-with-contours background.
    _render_grey_field_with_contours(
        ax, X, Y, Umag, valid,
        isovel_levels=[sustained, design, burst],
    )

    # Layer 2 — stream mask via fraction-of-max V.
    stream_mask = _identify_stream_mask(Umag, valid)

    # Layer 3 — stream colored by the jet-compatibility colormap.
    cmap = _jet_compatibility_cmap(burst=burst, sustained=sustained, design=design)
    cf = _color_stream_by_band(
        ax, X, Y, Umag, stream_mask,
        cmap=cmap, vmin=0.0, vmax=burst,
    )

    _attach_real_v_colorbar(
        fig, ax, cf,
        burst=burst,
        tick_anchors=[
            (0.0, ""),
            (sustained, "sustained"),
            (design, "design"),
            (burst, "burst"),
        ],
    )

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])

    # Subtask 47-followup: overlay STL-measured slot(s) as architect-style
    # measurement annotations (black line + perpendicular endcaps).
    _overlay_slot_measurements(ax, Path(vtk_path).parent.parent)

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


def _overlay_slot_measurements(ax, case_dir: Path) -> None:
    """Draw STL-measured slots on a plate as architect-style measurement
    annotations: black line connecting the slot's upper and lower baffle
    extrema, with short perpendicular endcap stoppers at each end. Reads
    ``case_dir/geometric_descriptors.json``; silently no-ops when absent
    (legacy case dirs / template-mesh cases).

    Future: see ``docs/future/measurements_summary_slate.md`` — the slot
    annotation, pocket lassos, and any future detected-feature outlines
    may eventually consolidate into a single end-of-report "measurements"
    slate, leaving the per-rule plates uncluttered.
    """
    import json
    descriptors_path = Path(case_dir) / "geometric_descriptors.json"
    if not descriptors_path.is_file():
        return
    try:
        descriptors = json.loads(descriptors_path.read_text())
    except Exception:
        return
    slots = descriptors.get("slots") or []
    if not slots:
        return
    for slot in slots:
        upper = slot.get("upper_edge_xy")
        lower = slot.get("lower_edge_xy")
        if not (upper and lower):
            continue
        ux, uy = float(upper[0]), float(upper[1])
        lx, ly = float(lower[0]), float(lower[1])
        # Main measurement line.
        ax.plot([ux, lx], [uy, ly], color="black", linewidth=1.4,
                solid_capstyle="butt", zorder=20)
        # Perpendicular endcap stoppers — length = 0.18 × slot width on
        # each side of the line endpoint (total cap = 0.36 × width).
        dx, dy = lx - ux, ly - uy
        length = (dx * dx + dy * dy) ** 0.5
        if length <= 0:
            continue
        # Unit perpendicular: rotate (dx, dy)/length by 90°.
        px, py = -dy / length, dx / length
        cap_half = 0.18 * length
        for ex, ey in ((ux, uy), (lx, ly)):
            ax.plot(
                [ex - px * cap_half, ex + px * cap_half],
                [ey - py * cap_half, ey + py * cap_half],
                color="black", linewidth=1.4, solid_capstyle="butt", zorder=20,
            )
        # Width label at midpoint, offset perpendicular to the line so it
        # sits beside (not on top of) the measurement.
        mx, my = 0.5 * (ux + lx), 0.5 * (uy + ly)
        label_offset = 1.2 * cap_half
        width_val = slot.get("width_m")
        if width_val is not None:
            ax.text(
                mx + px * label_offset,
                my + py * label_offset,
                f"{float(width_val):.3f} m",
                color="black", fontsize=8.5, ha="center", va="center",
                bbox=dict(facecolor="white", edgecolor="none",
                          alpha=0.85, pad=1.5),
                zorder=21,
            )


# ── Outlet attraction plate (Z3 + subtask 32 polish) ──────────────────────────

def render_outlet_attraction(
    vtk_path: Path,
    thresholds_json_path: Path,
    output: Path,
    species_name: str = "",
    life_stage: str = "",
    title: str = "",
    slice_x_extent_m: float = 0.5,
) -> Path:
    """Subtask 29 (Z3) + subtask 32 polish — rotated near-outlet slice with
    diverging attraction colormap.

    Renders the last ``slice_x_extent_m`` of the channel along x, rotated 90°
    so cross-channel y maps to the horizontal axis (full plate width) and
    streamwise x maps to the vertical axis (slice height; flow appears
    top-to-bottom via inverted x-axis).

    Three-layer composite:
      1. grey wash + isovel contours at attraction_min / design / burst,
      2. stream mask via fraction-of-max V (always present),
      3. stream cells colored by the diverging red→yellow→green→yellow→red
         outlet-attraction colormap pinned to ``(0, burst)``.

    The contour edge at attraction_min on the stream layer visualizes the
    ``attraction_width_m`` metric the verdict scores against — band start
    and end positions read directly off the horizontal axis.

    Raises ValueError if thresholds lack ``outlet_attraction``.
    """
    import json
    import matplotlib.pyplot as plt

    thresholds = json.loads(Path(thresholds_json_path).read_text(encoding="utf-8"))
    velocity = thresholds.get("velocity_thresholds_mps", {})
    rule_block = velocity.get("outlet_attraction")
    if not isinstance(rule_block, dict):
        raise ValueError(
            f"outlet_attraction not present in {thresholds_json_path}; "
            "outlet-attraction plate requires the Z3 patch_attraction rule"
        )
    attraction_min = float(rule_block.get("velocity_min_mps", 0.0))
    if attraction_min <= 0:
        raise ValueError(
            "outlet_attraction.velocity_min_mps must be > 0; "
            "got " + repr(rule_block.get("velocity_min_mps"))
        )
    design = float(velocity["design_max_in_slot"]["value"])
    burst = float(velocity["burst_swim_max"]["value"])

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    x_lo = max(bounds[0], bounds[1] - slice_x_extent_m)
    x_hi = bounds[1]

    # Sample on a focused grid covering the slice. n_y matches the full-domain
    # plates (~200 across cross-channel); n_x scales to the slice's smaller
    # streamwise extent so cells are roughly square.
    y_extent = bounds[3] - bounds[2]
    x_extent = max(x_hi - x_lo, 1e-9)
    n_y = 200
    n_x = max(20, int(round(n_y * x_extent / max(y_extent, 1e-9))))
    x_grid = np.linspace(x_lo, x_hi, n_x)
    y_grid = np.linspace(bounds[2], bounds[3], n_y)
    Xg, Yg = np.meshgrid(x_grid, y_grid, indexing="xy")
    Zg = np.full_like(Xg, (bounds[4] + bounds[5]) / 2.0)
    sample_pts = np.column_stack([Xg.ravel(), Yg.ravel(), Zg.ravel()])
    sampled = pv.PolyData(sample_pts).sample(mesh)
    if "U_magnitude" not in sampled.point_data:
        raise ValueError(
            f"U_magnitude missing from sampled mesh — VTK at {vtk_path}"
        )
    Umag = np.asarray(sampled["U_magnitude"]).reshape(Xg.shape)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(Xg.shape).astype(bool)
    else:
        valid = np.ones_like(Xg, dtype=bool)

    # Wide-and-short rotated layout: horizontal axis = y (cross-channel,
    # full extent ~2.5 m); vertical axis = x (slice extent ~0.5 m). Aspect
    # of the plot region matches y_extent / x_extent so cells stay square.
    aspect = y_extent / max(x_extent, 1e-9)
    target_width_in = 12.0
    plot_height_in = target_width_in / aspect
    fig_width = target_width_in + 1.4   # right colorbar pad
    fig_height = plot_height_in + 0.7   # title + xlabel pad
    fig, ax = plt.subplots(figsize=(fig_width, fig_height), dpi=120)
    if title:
        ax.set_title(title, fontsize=12)

    # Layer 1 — grey-with-contours background. NB: Yg → horizontal, Xg → vertical.
    _render_grey_field_with_contours(
        ax, Yg, Xg, Umag, valid,
        isovel_levels=[attraction_min, design, burst],
    )

    # Layer 2 — stream mask via fraction-of-max V on the slice.
    stream_mask = _identify_stream_mask(Umag, valid)

    # Layer 3 — stream colored by the diverging attraction colormap.
    cmap = _outlet_attraction_cmap(
        burst=burst, attraction_min=attraction_min, design=design,
    )
    cf = _color_stream_by_band(
        ax, Yg, Xg, Umag, stream_mask,
        cmap=cmap, vmin=0.0, vmax=burst,
    )

    _attach_real_v_colorbar(
        fig, ax, cf,
        burst=burst,
        tick_anchors=[
            (0.0, ""),
            (attraction_min, "attraction min"),
            (design, "design"),
            (burst, "burst"),
        ],
    )

    ax.set_xlabel("y (m) — cross-channel")
    ax.set_ylabel("x (m) — flow ↓")
    ax.set_aspect("auto")
    ax.set_xlim(bounds[2], bounds[3])
    ax.set_ylim(x_hi, x_lo)  # outlet at bottom, upstream at top

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# ── Subtask 11: Slate C — driver-failure overlay ──────────────────────────────

# Driver-category → opaque color for the failing-cell overlay. Picked from
# tab10 most-saturated entries; survives grayscale via distinct luminance.
_DRIVER_FAILURE_COLORS: dict[str, str] = {
    "velocity_magnitude": "#d62728",        # red
    "turbulent_kinetic_energy": "#e377c2",  # magenta
    "vorticity_magnitude": "#ff7f0e",       # orange
    "shear_strain_rate": "#1f77b4",         # blue (future)
}
_DRIVER_FAILURE_FALLBACK = "#7f7f7f"        # gray for unknown fields


def _driver_color(metric_field: str) -> str:
    return _DRIVER_FAILURE_COLORS.get(metric_field, _DRIVER_FAILURE_FALLBACK)


def _localize_driver(driver: dict) -> dict | None:
    """Map a failed driver dict into a localizable spec, or None if aggregate-only.

    Returns a dict with keys:
        kind       — "pXX" | "max" | "vfat" | "cluster_proxy" | "feature_predicate"
        field      — e.g. "velocity_magnitude" (which VTK array to mask on)
        threshold  — numeric V at which a cell counts as failing (or 0.0 for
                     feature_predicate where the cells come from feature.cell_indices)
        legend     — short human-readable comparison string
        For feature_predicate: also `feature_type`, `zone`, `valid_only` (bool —
        whether to highlight only valid features or all matching ones).
    Returns None for aggregate (mean / zone-mean / lower-bound attraction) rules
    that have no per-cell mask.
    """
    metric = driver.get("metric", "")
    threshold = driver.get("threshold_value")
    units = driver.get("units", "")
    zone = driver.get("zone_name")
    rule_kind = driver.get("rule_kind")

    # Subtask 21 — feature_predicate driver: highlight cells of matching
    # features. The engine's metric label is shaped like
    #   "low_velocity_pocket__pool_body__union_mean"
    #   "high_velocity_jet__entrance__max_p95"
    #   "<feature_type>__<zone>__no_valid_features"   (no-valid-features sentinel)
    # We localize via feature_type + zone + a "valid_only" hint that decides
    # whether to color only valid features (saturated — the failure lives in
    # those cells) or all matching features (desaturated — no qualifying
    # feature exists, so engineers see candidate regions).
    if rule_kind == "feature_predicate":
        ftype, fzone, agg = _parse_feature_metric_label(metric, zone)
        if ftype is None:
            return None
        # Pocket failure: union_mean over valid pockets too high → highlight
        # the valid pockets' cells (saturated red — the resting region exists
        # but its average velocity exceeds the resting standard).
        # Jet failure: jet too weak OR no valid jet → highlight any matching
        # jet cells (desaturated, since a "would-have-been jet" exists at the
        # candidate locations but doesn't qualify).
        if ftype == "low_velocity_pocket":
            valid_only = True
            color_mode = "saturated"
        else:
            valid_only = False  # show all candidate jet cells, valid or not
            color_mode = "desaturated"
        return {
            "kind": "feature_predicate",
            "feature_type": ftype,
            "zone": fzone,
            "valid_only": valid_only,
            "color_mode": color_mode,
            "field": _feature_field_for(ftype),
            "threshold": float(threshold) if threshold is not None else 0.0,
            "units": units,
            "legend": _feature_predicate_legend(ftype, fzone, agg, threshold, units),
        }

    # Zone-scoped rules in the engine today are mean-style; per-cell masking
    # would require zone bbox awareness here. Treat as non-localizable for
    # the first cut.
    if zone is not None:
        return None

    # Determine the underlying field by stripping the trailing stat suffix
    # (e.g. "velocity_magnitude_p95" → field="velocity_magnitude", kind="p95").
    for stat_kind, suffix in (
        ("p95", "_p95"), ("p99", "_p99"), ("p90", "_p90"), ("p50", "_p50"),
        ("max", "_max"), ("mean", "_mean"),
    ):
        if metric.endswith(suffix):
            field = metric[: -len(suffix)]
            if stat_kind == "mean":
                return None  # aggregate
            return {
                "field": field,
                "threshold": float(threshold),
                "kind": stat_kind,
                "units": units,
                "legend": f"{field}: V > {float(threshold):g} {units} ({stat_kind})",
            }

    # vfat: metric looks like "<field>_vfat_above_<num>"
    marker = "_vfat_above_"
    if marker in metric:
        field, _, num = metric.partition(marker)
        try:
            anchor = float(num)
        except ValueError:
            return None
        return {
            "field": field,
            "threshold": anchor,
            "kind": "vfat",
            "units": units,
            "legend": f"{field}: V > {anchor:g} (vfat anchor; >10% of cells failing)",
        }

    return None


def _parse_feature_metric_label(metric: str, zone: str | None) -> tuple[str | None, str | None, str | None]:
    """Parse `<feature_type>__<zone>__<aggregation>` from a feature_predicate metric.

    Falls back to using the driver's `zone_name` field if metric parsing fails.
    Returns (feature_type, zone, aggregation_or_None).
    """
    parts = (metric or "").split("__")
    if len(parts) >= 3:
        return parts[0], parts[1], "__".join(parts[2:])
    if zone:
        return None, zone, None
    return None, None, None


def _feature_field_for(feature_type: str) -> str:
    """The VTK array name a feature_type's cells were thresholded on."""
    if feature_type in ("low_velocity_pocket", "high_velocity_jet"):
        return "velocity_magnitude"
    return "velocity_magnitude"


def _feature_predicate_legend(
    feature_type: str, zone: str | None, agg: str | None,
    threshold, units: str,
) -> str:
    if feature_type == "low_velocity_pocket":
        return (f"{zone}: valid-pocket {agg or 'mean'} "
                f"vs ≤ {float(threshold):g} {units}")
    if feature_type == "high_velocity_jet":
        return (f"{zone}: jet {agg or 'p95'} "
                f"vs ≥ {float(threshold):g} {units}")
    return f"{feature_type} in {zone}"


def _failing_cells_mask(mesh: pv.DataSet, spec: dict) -> np.ndarray | None:
    """Boolean mask over `mesh` cells for a localized driver spec.

    Reads the field array from cell_data; for `velocity_magnitude` falls back
    to magnitude of the U vector. Returns None if the field isn't present.
    """
    field = spec["field"]
    threshold = spec["threshold"]
    if field == "velocity_magnitude":
        if "U_magnitude" in mesh.cell_data:
            arr = np.asarray(mesh.cell_data["U_magnitude"])
        elif "U" in mesh.cell_data:
            arr = np.linalg.norm(np.asarray(mesh.cell_data["U"]), axis=1)
        else:
            return None
    else:
        # Try direct cell_data, then a few aliases that match foamToVTK names
        candidates = [field]
        if field == "turbulent_kinetic_energy":
            candidates += ["k"]
        if field == "vorticity_magnitude":
            candidates += ["mag(vorticity)"]
        if field == "q_criterion":
            candidates += ["Q"]
        arr = None
        for name in candidates:
            if name in mesh.cell_data:
                arr = np.asarray(mesh.cell_data[name])
                break
        if arr is None:
            return None
        if arr.ndim != 1:
            return None
    return arr > threshold


def _paint_feature_predicate_failure(
    ax, X, Y, drv: dict, spec: dict, features: list, legend_handles: list,
    valid_grid_mask,
) -> None:
    """Slate C feature_predicate painter — highlights failing-feature cells.

    For pockets: paints saturated red over each matching valid pocket's bbox
    (the cells whose union mean exceeds threshold). For jets: paints
    desaturated overlay over ANY matching jet's bbox — including too_small
    ones — to show "would-have-been jet" candidate regions when no valid jet
    qualifies.

    Painting is via filled rectangles on the feature bbox plus a thicker
    outline; the regular sampling grid doesn't carry cell-identity so we
    can't paint exact cells without a separate cell-to-grid mapping. The
    feature bbox is the right summary unit for failure visualization (each
    feature is a contiguous component anyway).
    """
    import numpy as np
    from matplotlib.patches import Patch, Rectangle
    from matplotlib.colors import to_rgba

    ftype = spec.get("feature_type")
    fzone = spec.get("zone")
    valid_only = spec.get("valid_only", True)
    color_mode = spec.get("color_mode", "saturated")

    matching = [
        f for f in features
        if f.get("feature_type") == ftype
        and (fzone is None or fzone in (f.get("overlapping_zones") or ()))
        and (not valid_only or f.get("validity") == "valid")
    ]
    if not matching:
        # No features matched — record in legend as text only
        legend_handles.append(Patch(
            facecolor="white", edgecolor="black", linestyle="--",
            label=(f"{drv.get('threshold_name')} — {spec['legend']} "
                   "(no candidate features detected)"),
        ))
        return

    base_color = _DRIVER_FAILURE_COLORS.get("velocity_magnitude", "#d62728")
    # Saturated for pockets (the actual failing cells); desaturated for jets
    # (candidate cells that don't qualify as a valid attraction stream).
    if color_mode == "saturated":
        face_alpha = 0.55
        edge_alpha = 0.95
        edge_lw = 2.5
    else:  # desaturated
        face_alpha = 0.25
        edge_alpha = 0.70
        edge_lw = 1.8

    for f in matching:
        bbox = f.get("bbox_xy")
        if not bbox or len(bbox) != 4:
            continue
        x0, x1, y0, y1 = bbox
        ax.add_patch(Rectangle(
            (x0, y0), x1 - x0, y1 - y0,
            facecolor=to_rgba(base_color, alpha=face_alpha),
            edgecolor=to_rgba(base_color, alpha=edge_alpha),
            linewidth=edge_lw,
            linestyle="-" if color_mode == "saturated" else "--",
            zorder=4,
        ))

    legend_label = f"{drv.get('threshold_name')} — {spec['legend']}"
    if color_mode == "desaturated":
        legend_label += " (candidate region; no qualifying feature)"
    legend_handles.append(Patch(
        facecolor=to_rgba(base_color, alpha=face_alpha),
        edgecolor=to_rgba(base_color, alpha=edge_alpha),
        linestyle="-" if color_mode == "saturated" else "--",
        label=legend_label,
    ))


def render_driver_failures(
    vtk_path: Path,
    drivers: list[dict],
    output: Path,
    title: str = "",
    geometry_name: str = "",
    features: list | None = None,
) -> Path | None:
    """Render the verdict-driver-failure overlay (Slate C).

    `drivers` is a list of driver dicts from `BiologyVerdict.drivers` (or
    equivalently `engine_verdict.to_dict()["drivers"]`). Failed, localizable
    drivers are highlighted as opaque colored regions on a muted velocity
    background. Aggregate-mean / zone-aggregate failures are listed in the
    legend but not painted.

    Subtask 21: when `features` is supplied (list of Feature dicts from
    `metrics.features`), feature_predicate driver failures highlight the
    cells of the matching features:
      * pocket failure (union_mean too high) → saturated overlay on valid
        pocket cells (the resting region exists; its mean is too high)
      * jet failure (no qualifying jet) → desaturated overlay on any
        candidate jet cells (cells passing the seed test but the area
        criterion isn't met or the p95 isn't strong enough)

    Returns the output path, or None when there's nothing to render
    (zero failed drivers, or all failures are aggregate-only — caller skips
    the plate cleanly).
    """
    import matplotlib.pyplot as plt
    from matplotlib.colors import to_rgba
    from matplotlib.patches import Patch

    failed = [d for d in drivers if d.get("status") == "failed"]
    if not failed:
        return None

    localized: list[tuple[dict, dict]] = []
    aggregate_only: list[str] = []
    for drv in failed:
        spec = _localize_driver(drv)
        if spec is None:
            aggregate_only.append(
                f"{drv.get('threshold_name')} ({drv.get('metric')})"
            )
        else:
            localized.append((drv, spec))

    if not localized:
        # Caller should skip; surface why so the audit trail is clear.
        print(
            "render_driver_failures: no localizable failed drivers — "
            f"skipping plate. Aggregate-only: {aggregate_only}",
        )
        return None

    mesh = _load_with_velocity_magnitude(vtk_path)
    bounds = mesh.bounds
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]

    # Sample a regular grid for the muted velocity background (matches the
    # quiver / compatibility plates' resolution).
    n_x = 200
    n_y = max(20, int(round(n_x * y_extent / max(x_extent, 1e-9))))
    x_grid = np.linspace(bounds[0], bounds[1], n_x)
    y_grid = np.linspace(bounds[2], bounds[3], n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)
    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)
    Umag = np.asarray(sampled["U_magnitude"]).reshape(X.shape) if "U_magnitude" in sampled.point_data else np.zeros_like(X)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
        Umag = np.where(valid, Umag, np.nan)
    else:
        valid = np.ones_like(X, dtype=bool)

    fig, ax = plt.subplots(figsize=(PLATE_SIZE[0] / 100, PLATE_SIZE[1] / 100), dpi=100)
    plate_title = title
    if not plate_title:
        n = len(failed)
        plural = "s" if n != 1 else ""
        prefix = f"{geometry_name} — " if geometry_name else ""
        plate_title = f"{prefix}Verdict driver failures ({n} driver{plural} failed)"
    ax.set_title(plate_title, fontsize=12)

    # Muted background contour
    ax.contourf(X, Y, Umag, levels=20, cmap="Greys", alpha=0.45)

    # Per-driver overlay — sample each field on the same grid, mask, paint opaque.
    legend_handles: list[Patch] = []
    for drv, spec in localized:
        field = spec["field"]
        threshold = spec["threshold"]

        # Subtask 21 — feature_predicate failures: cells come directly from
        # the failing features' cell_indices, not from a per-cell threshold
        # mask. Paint via Rectangle/contour outlines tied to feature bboxes
        # because the regular sampling grid doesn't preserve cell identity.
        if spec.get("kind") == "feature_predicate":
            _paint_feature_predicate_failure(
                ax, X, Y, drv, spec, features or [],
                legend_handles, valid,
            )
            continue

        # Resolve the per-grid scalar
        if field == "velocity_magnitude":
            scalar_grid = Umag
        else:
            # Sample the field onto the same grid (best-effort).
            if field in mesh.cell_data or field in mesh.point_data:
                arr_name = field
            elif field == "turbulent_kinetic_energy" and "k" in (set(mesh.cell_data) | set(mesh.point_data)):
                arr_name = "k"
            elif field == "vorticity_magnitude" and "mag(vorticity)" in (set(mesh.cell_data) | set(mesh.point_data)):
                arr_name = "mag(vorticity)"
            elif field == "q_criterion" and "Q" in (set(mesh.cell_data) | set(mesh.point_data)):
                arr_name = "Q"
            else:
                # Field not present on the VTK — skip with a note in the legend.
                aggregate_only.append(
                    f"{drv.get('threshold_name')} ({field} not on VTK)"
                )
                continue
            arr = np.asarray(sampled[arr_name]).reshape(X.shape) if arr_name in sampled.point_data else None
            if arr is None:
                aggregate_only.append(
                    f"{drv.get('threshold_name')} ({field} not sampled)"
                )
                continue
            scalar_grid = np.where(valid, arr, np.nan)

        mask = scalar_grid > threshold
        if not np.any(mask):
            # No cells exceed in the resampled grid; still record in legend.
            color = _driver_color(field)
            legend_handles.append(Patch(
                facecolor=to_rgba(color, alpha=0.85),
                label=f"{drv.get('threshold_name')} — {spec['legend']} (no cells in resampled grid)",
            ))
            continue
        color = _driver_color(field)
        # Paint opaque: render mask as a single contourf level.
        ax.contourf(
            X, Y, mask.astype(float), levels=[0.5, 1.0],
            colors=[color], alpha=0.85,
        )
        legend_handles.append(Patch(
            facecolor=to_rgba(color, alpha=0.85),
            edgecolor="black",
            label=f"{drv.get('threshold_name')} — {spec['legend']}",
        ))

    # Flow direction arrow — match Slate A
    arrow_y = bounds[3] + 0.04 * y_extent
    ax.annotate(
        "flow", xy=(bounds[0] + 0.85 * x_extent, arrow_y),
        xytext=(bounds[0] + 0.05 * x_extent, arrow_y),
        arrowprops={"arrowstyle": "->", "lw": 2, "color": "navy"},
        fontsize=10, color="navy", ha="left", va="center",
        annotation_clip=False,
    )

    if aggregate_only:
        # Add a non-painted legend entry to keep the audit trail honest.
        legend_handles.append(Patch(
            facecolor="white", edgecolor="black", linestyle="--",
            label="Aggregate-only failures (not shown spatially): "
                  + ", ".join(aggregate_only),
        ))

    if legend_handles:
        ax.legend(
            handles=legend_handles, loc="lower center",
            bbox_to_anchor=(0.5, -0.18), fontsize=9, frameon=True,
            ncol=1,
        )

    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_aspect("equal")
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3] + 0.10 * y_extent)

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(output), dpi=150, bbox_inches="tight")
    plt.close(fig)
    return output


# ── Subtask 21: combined velocity panel (streamlines + quiver side-by-side) ──

def render_velocity_paths_combined(
    vtk_path: Path,
    output: Path,
    title: str = "",
) -> Path:
    """Render streamlines + quiver into a single side-by-side PNG.

    Subtask 21 ergonomics: per `feedback_report_layout_combined_velocity.md`,
    engineers benefit from seeing direction-and-path (streamlines) alongside
    direction-with-magnitude (quiver) in one plate rather than scrolling
    between separate pages. Combines via PIL stitching since the underlying
    primitives use different rendering libraries (PyVista off-screen for
    streamlines, matplotlib for quiver).
    """
    import tempfile
    from PIL import Image

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sl_path = Path(tmp) / "sl.png"
        qv_path = Path(tmp) / "qv.png"
        sl_title = "Streamlines" + (f" — {title}" if title else "")
        qv_title = "Velocity vectors" + (f" — {title}" if title else "")
        render_velocity_with_streamlines(vtk_path, sl_path, title=sl_title)
        render_velocity_quiver(vtk_path, qv_path, title=qv_title)

        sl_img = Image.open(sl_path).convert("RGB")
        qv_img = Image.open(qv_path).convert("RGB")
        # Scale to a common height (use the smaller — both are PLATE_SIZE
        # natively, so this is a no-op in the common case)
        target_h = min(sl_img.height, qv_img.height)
        sl_w = int(sl_img.width * target_h / sl_img.height) if sl_img.height else sl_img.width
        qv_w = int(qv_img.width * target_h / qv_img.height) if qv_img.height else qv_img.width
        sl_img = sl_img.resize((sl_w, target_h))
        qv_img = qv_img.resize((qv_w, target_h))

        combined = Image.new("RGB", (sl_w + qv_w, target_h), "white")
        combined.paste(sl_img, (0, 0))
        combined.paste(qv_img, (sl_w, 0))
        combined.save(output)
    return output


def render_all_plates(
    vtk_path: Path,
    output_dir: Path,
    title_prefix: str = "",
    zones_json_path: Path | None = None,
    thresholds_json_path: Path | None = None,
    species_label: str = "",
    features: list | None = None,
) -> PlateSet:
    """Render the full plate set for one converged case.

    Args:
        vtk_path: Path to the case_<time>.vtk file (from foamToVTK)
        output_dir: Directory to write PNGs into (will be created if needed)
        title_prefix: Optional prefix for plate titles (e.g. "Vertical-slot ladder, Q=0.25 m³/s")
        zones_json_path: If provided and exists, renders the zone-overlay plate (Slate A).
        thresholds_json_path: If provided and exists, renders the fish-compatibility
            plate (Slate B). species_label is used in its colorbar caption.
        species_label: Free-form label e.g. "juvenile chinook" for plate captions.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    plates = PlateSet(
        velocity_contour=output_dir / "velocity_contour.png",
        velocity_with_streamlines=output_dir / "velocity_with_streamlines.png",
        tke_contour=output_dir / "tke_contour.png",
        velocity_quiver=output_dir / "velocity_quiver.png",
        zone_overlay=(output_dir / "zone_overlay.png") if zones_json_path else None,
        fish_compatibility=(output_dir / "fish_compatibility.png") if thresholds_json_path else None,
        pocket_compatibility=(output_dir / "pocket_compatibility.png") if thresholds_json_path else None,
        jet_compatibility=(output_dir / "jet_compatibility.png") if thresholds_json_path else None,
        outlet_attraction=(
            (output_dir / "outlet_attraction.png") if thresholds_json_path else None
        ),
        velocity_paths=output_dir / "velocity_paths.png",
    )

    title_v = "Velocity magnitude"
    title_vs = "Flow streamlines"
    title_k = "Turbulent kinetic energy"
    title_q = "Velocity vectors"

    render_velocity_contour(vtk_path, plates.velocity_contour, title=title_v)
    render_velocity_with_streamlines(vtk_path, plates.velocity_with_streamlines, title=title_vs)
    render_tke_contour(vtk_path, plates.tke_contour, title=title_k)
    render_velocity_quiver(vtk_path, plates.velocity_quiver, title=title_q)

    # Subtask 21 — combined velocity panel (streamlines + quiver side-by-side).
    # The individual plates above are still produced (other tools may consume
    # them and the combined plate reuses their output via PIL stitching), but
    # only `velocity_paths.png` is referenced from the report builder catalog.
    render_velocity_paths_combined(
        vtk_path, plates.velocity_paths,
        title=title_prefix or "",
    )

    if plates.zone_overlay is not None:
        title_z = "Zone overlay"
        render_zone_overlay(
            vtk_path, Path(zones_json_path), plates.zone_overlay, title=title_z,
            features=features,
        )
    if plates.fish_compatibility is not None:
        title_c = (f"Fish compatibility ({species_label})"
                   if species_label else "Fish compatibility")
        # split species_label "juvenile chinook" → ("juvenile", "chinook") for the function
        parts = species_label.split(maxsplit=1) if species_label else []
        life_stage = parts[0] if parts else ""
        species_name = parts[1] if len(parts) > 1 else ""
        render_fish_compatibility(
            vtk_path, Path(thresholds_json_path), plates.fish_compatibility,
            species_name=species_name, life_stage=life_stage, title=title_c,
            zones_json_path=Path(zones_json_path) if zones_json_path else None,
        )
        # Pocket-rest sister plate. Only renders when the species' thresholds
        # carry a `pocket_count_minimum` block — equivalently, a lasso
        # velocity ceiling under filter_params (current chinook-adult only;
        # juveniles get a no-op since the rest concept doesn't apply the same way).
        try:
            title_pc = (
                f"Pocket-rest compatibility ({species_label})"
                if species_label
                else "Pocket-rest compatibility"
            )
            render_pocket_compatibility(
                vtk_path, Path(thresholds_json_path), plates.pocket_compatibility,
                species_name=species_name, life_stage=life_stage, title=title_pc,
            )
        except ValueError as e:
            # No pocket threshold for this species/life_stage — silently skip.
            # render_pocket_compatibility raises ValueError when neither
            # `pocket_count_minimum` nor the legacy `design_max_in_pool` block
            # is present (juvenile chinook today).
            print(f"  pocket-compatibility plate skipped: {e}", flush=True)
            plates = dataclasses.replace(plates, pocket_compatibility=None)
        # Plate A — Jet compatibility (sustainable-swim check, Z3 redesign).
        # Stream mask V ≥ sustained_swim_max, monotonic green→red colormap,
        # off-stream grey, isovel contours at sustained / design / burst.
        # Skips if the species lacks sustained_swim_max (juveniles today
        # have it, so this just guards against malformed thresholds).
        try:
            title_jc = (
                f"Jet compatibility ({species_label})"
                if species_label
                else "Jet compatibility (sustainable swim)"
            )
            render_jet_compatibility(
                vtk_path, Path(thresholds_json_path), plates.jet_compatibility,
                species_name=species_name, life_stage=life_stage, title=title_jc,
            )
        except ValueError as e:
            print(f"  jet-compatibility plate skipped: {e}", flush=True)
            plates = dataclasses.replace(plates, jet_compatibility=None)
        # Plate B — Outlet attraction (Z3, replaces entrance_attraction.png).
        # Rotated near-outlet slice; stream mask V ≥ outlet_attraction.velocity_min_mps;
        # inverted-U attraction colormap on stream cells, grey off-stream,
        # isovel contour at attraction_flow_min visualizing attraction_width_m.
        if plates.outlet_attraction is not None:
            try:
                title_oa = (
                    f"Outlet attraction ({species_label})"
                    if species_label
                    else "Outlet attraction (entrance from fish perspective)"
                )
                render_outlet_attraction(
                    vtk_path, Path(thresholds_json_path), plates.outlet_attraction,
                    species_name=species_name, life_stage=life_stage, title=title_oa,
                )
            except ValueError as e:
                print(f"  outlet-attraction plate skipped: {e}", flush=True)
                plates = dataclasses.replace(plates, outlet_attraction=None)
    return plates
