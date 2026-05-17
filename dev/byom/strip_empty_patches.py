"""CLI: strip zero-sized patch entries from polyMesh/boundary.

Subtask 38: after BYOM v4 chamber-mode `createPatch` consumes faces
from `oldInternalFaces` into the new `frontAndBack` patch via
`constructFrom set`, the now-empty `oldInternalFaces` entry remains in
the boundary file with `nFaces 0;` and type `internal`. Downstream
`fishflow.openfoam.patch_completer` then fails with
"unknown type 'internal'" because it scans the boundary file and tries
to provision a BC entry for every listed patch.

OF12's `createPatch` auto-cleans pre-existing zero-sized patches but
leaves new ones that became empty due to face migration. This utility
fills the gap. Implementation lives in
:func:`byom.collapse_to_slab.remove_empty_patches_from_boundary`.

Invocation::

    python -m byom.strip_empty_patches --case <case_dir>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from byom.collapse_to_slab import remove_empty_patches_from_boundary


def _cli() -> int:
    parser = argparse.ArgumentParser(
        prog="byom.strip_empty_patches",
        description=(
            "Remove zero-sized patch entries from polyMesh/boundary "
            "(BYOM v4 chamber-mode post-createPatch cleanup, subtask 38)."
        ),
    )
    parser.add_argument(
        "--case", required=True, type=Path,
        help="Case directory (must contain constant/polyMesh/boundary).",
    )
    args = parser.parse_args()
    boundary = args.case / "constant" / "polyMesh" / "boundary"
    if not boundary.is_file():
        print(f"ERROR: {boundary} not found", file=sys.stderr)
        return 1
    dropped = remove_empty_patches_from_boundary(boundary)
    if dropped:
        print(f"strip_empty_patches: dropped {len(dropped)} zero-sized "
              f"patch entries: {', '.join(dropped)}")
    else:
        print("strip_empty_patches: no zero-sized patches to drop")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
