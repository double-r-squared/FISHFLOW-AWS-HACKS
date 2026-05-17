"""restamp_patch.py — Rewrite a patch's type in constant/polyMesh/boundary.

OpenFOAM 12's snappyHexMesh refuses to run on meshes with `empty` patches
(see knowledge/agents/mesh_complex/mesh_complex_drafting.md "Conventions
discovered" #2). The standing FishFlow workflow for 2D depth-averaged
snappy meshes is:

    1. Build with frontAndBack as type=wall (so snappy will run)
    2. Run snappy
    3. Restamp frontAndBack wall→empty (this module)
    4. Run checkMesh

OF12's `createPatch` doesn't change types of existing patches, and
`changeDictionary` is path-fragile (treats `dictionaryReplacement` as a
literal filename when invoked from `system/`). Both the blockMesh and
the complex-geometry mesh specialists worked around this with manual
text edits to constant/polyMesh/boundary; this module makes that edit
deterministic and pipeline-safe.

Idempotent: running twice with the same args produces the same file
state. Errors loudly if the named patch doesn't exist (typo / mesh
mismatch is an error worth surfacing, not silently passing).
"""
from __future__ import annotations

import re
from pathlib import Path


class RestampError(RuntimeError):
    """Raised when a patch can't be restamped (not found, malformed file, etc.)."""


def _strip_comments(text: str) -> str:
    """Remove // line comments and /* block comments (not inside strings)."""
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text


def restamp_patch_type(
    boundary_path: Path,
    patch_name: str,
    new_type: str,
) -> bool:
    """Rewrite the `type <X>;` line of `patch_name` to `type <new_type>;`.

    Returns True if a change was made, False if the patch already had
    `new_type` (idempotent — no-op).

    Raises RestampError if the patch isn't found in the boundary file.
    """
    if not boundary_path.is_file():
        raise RestampError(f"boundary file not found: {boundary_path}")

    text = boundary_path.read_text(encoding="utf-8")

    # Find `<patch_name>\s*\{ ... type X; ... }`. Anchor on the patch name
    # appearing as a whole-word identifier (not inside another patch's body),
    # find its `{`, then find the next `type` keyword inside that block.
    # Use a permissive regex for the patch entry; we can be strict about the
    # type assignment.
    name_re = re.compile(
        rf"\b{re.escape(patch_name)}\b\s*\{{(?P<body>[^{{}}]*)\}}",
        flags=re.S,
    )
    match = name_re.search(_strip_comments(text))  # comment-stripped is fine for matching
    if not match:
        # Try matching against the original text in case the patch name is
        # commented out somewhere (this would be a corner case but worth a
        # clearer error if it happens)
        if re.search(rf"\b{re.escape(patch_name)}\b", text):
            raise RestampError(
                f"patch '{patch_name}' appears in {boundary_path} but its block "
                f"could not be parsed — file may be malformed"
            )
        raise RestampError(
            f"patch '{patch_name}' not found in {boundary_path}"
        )

    # Now do the actual substitution on the original text (not the stripped
    # version) so comments are preserved. We re-find the patch entry in the
    # raw text and rewrite the `type` line within its body only.
    raw_match = name_re.search(text)
    if raw_match is None:
        raise RestampError(
            f"patch '{patch_name}' is in the cleaned text but not the raw "
            f"text in {boundary_path} — comment handling may be off"
        )

    body = raw_match.group("body")
    type_re = re.compile(r"(\btype\s+)(\w+)(\s*;)")
    type_match = type_re.search(body)
    if not type_match:
        raise RestampError(
            f"patch '{patch_name}' has no 'type X;' line in {boundary_path}"
        )

    current_type = type_match.group(2)
    if current_type == new_type:
        return False  # idempotent — already restamped

    new_body = type_re.sub(rf"\g<1>{new_type}\g<3>", body, count=1)
    new_text = text[: raw_match.start("body")] + new_body + text[raw_match.end("body") :]

    boundary_path.write_text(new_text, encoding="utf-8")
    return True


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", type=Path, required=True,
                   help="OpenFOAM case directory (must contain constant/polyMesh/boundary)")
    p.add_argument("--patch", required=True,
                   help="Name of the patch to restamp (e.g. frontAndBack)")
    p.add_argument("--type", dest="new_type", required=True,
                   help="New type value (e.g. empty, wall, patch, symmetryPlane)")
    args = p.parse_args()

    boundary = args.case / "constant" / "polyMesh" / "boundary"
    try:
        changed = restamp_patch_type(boundary, args.patch, args.new_type)
    except RestampError as e:
        print(f"    restamp_patch: FAILED — {e}")
        return 1

    if changed:
        print(f"    restamp_patch: {args.patch} → type {args.new_type}")
    else:
        print(f"    restamp_patch: {args.patch} already type {args.new_type} (no-op)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
