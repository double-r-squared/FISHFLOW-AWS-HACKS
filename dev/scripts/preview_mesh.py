#!/usr/bin/env python3
"""preview_mesh.py — Render a top-down PNG preview of a blockMeshDict.

For depth-averaged 2D fishway meshes only (single z-cell). Parses the
blockMeshDict directly — no Docker, no OpenFOAM, no LLM cost. Intended
both as a standalone pre-pipeline review tool and as a step inside the
report builder so the rendered report folder includes a mesh diagram.

Usage:
    preview_mesh.py --mesh path/to/blockMeshDict --output out.png
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import NamedTuple

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle


class Vertex(NamedTuple):
    x: float
    y: float
    z: float


class Block(NamedTuple):
    vertex_ids: tuple[int, ...]
    nx: int
    ny: int
    nz: int


class Patch(NamedTuple):
    name: str
    type_: str
    faces: list[tuple[int, ...]]


PATCH_COLORS = {
    "inlet": "#2ca02c",
    "outlet": "#d62728",
    "walls": "#444444",
    "frontAndBack": None,  # not drawn (it's the depth slab faces)
}
BAFFLE_COLOR = "#8c564b"


def _strip_comments(text: str) -> str:
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text


def _parse_vertices(text: str) -> list[Vertex]:
    m = re.search(r"vertices\s*\((.*?)\)\s*;", text, flags=re.S)
    if not m:
        raise ValueError("vertices block not found")
    body = m.group(1)
    return [Vertex(float(a), float(b), float(c))
            for a, b, c in re.findall(r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)", body)]


def _parse_blocks(text: str) -> list[Block]:
    m = re.search(r"blocks\s*\((.*?)\)\s*;", text, flags=re.S)
    if not m:
        raise ValueError("blocks section not found")
    body = m.group(1)
    blocks = []
    for hex_ids, dims in re.findall(
        r"hex\s*\(([\d\s]+)\)\s*\(\s*(\d+\s+\d+\s+\d+)\s*\)",
        body,
    ):
        ids = tuple(int(x) for x in hex_ids.split())
        nx, ny, nz = (int(x) for x in dims.split())
        blocks.append(Block(ids, nx, ny, nz))
    return blocks


def _parse_boundary(text: str) -> list[Patch]:
    m = re.search(r"boundary\s*\((.*)\)\s*;", text, flags=re.S)
    if not m:
        raise ValueError("boundary section not found")
    body = m.group(1)
    patches: list[Patch] = []
    for name_match in re.finditer(
        r"(\w+)\s*\{\s*type\s+(\w+)\s*;\s*faces\s*\((.*?)\)\s*;\s*\}",
        body,
        flags=re.S,
    ):
        name, type_, faces_body = name_match.groups()
        faces = [tuple(int(x) for x in face.split())
                 for face in re.findall(r"\(([\d\s]+)\)", faces_body)]
        patches.append(Patch(name, type_, faces))
    return patches


def _project(verts: list[Vertex], face: tuple[int, ...]) -> list[tuple[float, float]]:
    """Return the (x, y) projection of a face's vertices, deduped."""
    seen: list[tuple[float, float]] = []
    for vid in face:
        v = verts[vid]
        xy = (v.x, v.y)
        if xy not in seen:
            seen.append(xy)
    return seen


def render_mesh_preview(blockmesh_path: Path, output_path: Path) -> None:
    text = _strip_comments(blockmesh_path.read_text())
    vertices = _parse_vertices(text)
    blocks = _parse_blocks(text)
    patches = _parse_boundary(text)

    fig, ax = plt.subplots(figsize=(10, 8))

    # Draw blocks as outlined rectangles + cell grid lines (top-down projection).
    for block in blocks:
        xy = _project(vertices, block.vertex_ids)
        if len(xy) != 4:
            continue
        xs = sorted(set(x for x, _ in xy))
        ys = sorted(set(y for _, y in xy))
        if len(xs) != 2 or len(ys) != 2:
            continue
        x0, x1 = xs
        y0, y1 = ys
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0,
                               fill=False, edgecolor="#888", linewidth=0.5, zorder=1))
        # Internal cell grid
        for i in range(1, block.nx):
            x = x0 + (x1 - x0) * i / block.nx
            ax.plot([x, x], [y0, y1], color="#dddddd", linewidth=0.3, zorder=0)
        for j in range(1, block.ny):
            y = y0 + (y1 - y0) * j / block.ny
            ax.plot([x0, x1], [y, y], color="#dddddd", linewidth=0.3, zorder=0)

    # Draw patches as colored line segments at z=0 face.
    legend_seen: set[str] = set()
    for patch in patches:
        if patch.name == "frontAndBack":
            continue
        is_baffle = patch.name.startswith("baffle")
        color = BAFFLE_COLOR if is_baffle else PATCH_COLORS.get(patch.name, "#1f77b4")
        for face in patch.faces:
            xy = _project(vertices, face)
            if len(xy) < 2:
                continue
            xs = [p[0] for p in xy]
            ys = [p[1] for p in xy]
            label = patch.name if patch.name not in legend_seen else None
            ax.plot([min(xs), max(xs)] if min(ys) == max(ys) else xs,
                    [min(ys), max(ys)] if min(xs) == max(xs) else ys,
                    color=color, linewidth=3.0, zorder=3, label=label,
                    solid_capstyle="butt")
            legend_seen.add(patch.name)

    # Bounding box + labels
    xs = [v.x for v in vertices]
    ys = [v.y for v in vertices]
    margin_x = (max(xs) - min(xs)) * 0.05
    margin_y = (max(ys) - min(ys)) * 0.05
    ax.set_xlim(min(xs) - margin_x, max(xs) + margin_x)
    ax.set_ylim(min(ys) - margin_y, max(ys) + margin_y)
    ax.set_aspect("equal")
    ax.set_xlabel("x (m) — along-pool / flow direction")
    ax.set_ylabel("y (m) — across-pool")
    ax.set_title(f"Mesh preview: {blockmesh_path.parent.name}\n"
                 f"{len(blocks)} blocks, {sum(b.nx * b.ny * b.nz for b in blocks)} cells")
    ax.legend(loc="upper right", framealpha=0.9, fontsize=9)
    ax.grid(True, alpha=0.2, linestyle=":")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mesh", type=Path, required=True,
                   help="Path to blockMeshDict (or directory containing one)")
    p.add_argument("--output", type=Path, default=None,
                   help="Output PNG path. Default: <mesh_dir>/mesh_preview.png "
                        "(co-located with the blockMeshDict so previews live with their meshes).")
    args = p.parse_args()

    mesh_path = args.mesh
    if mesh_path.is_dir():
        candidate = mesh_path / "blockMeshDict"
        if not candidate.exists():
            candidate = mesh_path / "system" / "blockMeshDict"
        mesh_path = candidate
    if not mesh_path.exists():
        print(f"ERROR: blockMeshDict not found: {mesh_path}", file=sys.stderr)
        return 1

    output_path = args.output if args.output else mesh_path.parent / "mesh_preview.png"

    render_mesh_preview(mesh_path, output_path)
    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
