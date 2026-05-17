"""patch_completer.py — Backfill missing boundary-condition entries.

OpenFOAM requires every mesh patch to have an entry in every 0/* field file.
The Translator agent writes BCs for the patches it knows about (the canonical
inlet/outlet/walls/frontAndBack), but custom meshes may carry additional
patches (baffles, secondary walls, etc.) that the LLM didn't enumerate.

This module reads the actual patch list from constant/polyMesh/boundary
(written by blockMesh) and ensures every patch has BC entries in every
0/* field file. Strategy:

  - patch type 'wall' missing → copy entry from an existing wall-type
    patch in the same field file (so values like wallFunction init match
    the rest of the case)
  - patch type 'empty' missing → write `type empty;`
  - patch type 'symmetryPlane' missing → write `type symmetryPlane;`
  - patch type 'patch' missing → FAIL LOUDLY. Generic-flow patches are
    almost certainly inlets/outlets that the Translator dropped; silently
    defaulting them would mask real bugs.

Designed to run at the end of the `mesh` pipeline step, after blockMesh
has written constant/polyMesh/boundary. Does nothing if all patches are
already covered.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PatchInfo:
    name: str
    type_: str  # 'wall' | 'patch' | 'empty' | 'symmetryPlane' | ...


class PatchCompleterError(RuntimeError):
    """Raised when a missing patch can't be defaulted safely."""


def _strip_comments(text: str) -> str:
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text


def parse_polymesh_boundary(boundary_path: Path) -> list[PatchInfo]:
    """Parse constant/polyMesh/boundary, returning the patch list.

    The format is OpenFOAM dict: an integer count, then a parenthesized list
    of `name { type X; nFaces N; startFace M; }` blocks.
    """
    text = _strip_comments(boundary_path.read_text())
    # Find the patches block: integer followed by (...) at the end of file
    m = re.search(r"\b(\d+)\s*\((.*)\)\s*$", text, flags=re.S)
    if not m:
        raise PatchCompleterError(
            f"Could not parse patch list from {boundary_path}"
        )
    body = m.group(2)
    patches: list[PatchInfo] = []
    # Each patch: name { ... type X; ... }
    for entry in re.finditer(
        r"(\w+)\s*\{([^{}]*)\}", body, flags=re.S
    ):
        name = entry.group(1)
        block = entry.group(2)
        type_match = re.search(r"\btype\s+(\w+)\s*;", block)
        if not type_match:
            raise PatchCompleterError(
                f"Patch '{name}' in {boundary_path} has no 'type' declaration"
            )
        patches.append(PatchInfo(name=name, type_=type_match.group(1)))
    return patches


def parse_field_patches(field_path: Path) -> dict[str, str]:
    """Return {patch_name: full_entry_text} from a 0/<field> file.

    The `boundaryField { ... }` block contains one entry per patch.
    Each entry is `name { ...body... }`. We need the full body (including
    braces) so we can copy it verbatim when defaulting wall patches.
    """
    text = field_path.read_text()
    # Find boundaryField { ... } — match braces by counting
    bf_match = re.search(r"boundaryField\s*\{", text)
    if not bf_match:
        return {}
    start = bf_match.end()
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    body = text[start:i - 1]

    # Parse `name { ... }` entries inside body
    entries: dict[str, str] = {}
    j = 0
    while j < len(body):
        name_match = re.match(r"\s*(\w+)\s*\{", body[j:])
        if not name_match:
            j += 1
            continue
        name = name_match.group(1)
        entry_start = j + name_match.end() - 1  # position of opening {
        depth = 1
        k = entry_start + 1
        while k < len(body) and depth > 0:
            if body[k] == "{":
                depth += 1
            elif body[k] == "}":
                depth -= 1
            k += 1
        entries[name] = body[entry_start:k]  # the `{ ... }` block
        j = k
    return entries


def _format_entry(patch_name: str, body: str) -> str:
    """Render `<name> { <body> }` with consistent indentation."""
    body = body.strip()
    if body.startswith("{"):
        body = body[1:].rstrip("}").strip()
    indented = "\n        ".join(line.strip() for line in body.splitlines() if line.strip())
    return f"    {patch_name}\n    {{\n        {indented}\n    }}"


def insert_patch_entries(field_path: Path, new_entries: list[tuple[str, str]]) -> None:
    """Append entries inside the boundaryField { ... } block.

    new_entries is a list of (patch_name, body_text) where body_text is the
    `{ ... }` text including braces (as returned by parse_field_patches).
    """
    text = field_path.read_text()
    bf_match = re.search(r"boundaryField\s*\{", text)
    if not bf_match:
        raise PatchCompleterError(
            f"{field_path} has no boundaryField block — Translator output may be malformed"
        )
    start = bf_match.end()
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    closing_brace_pos = i - 1

    # Build the insertion text
    additions = "\n".join(_format_entry(name, body) for name, body in new_entries)
    new_text = (
        text[:closing_brace_pos]
        + "\n" + additions + "\n"
        + text[closing_brace_pos:]
    )
    field_path.write_text(new_text)


def complete_boundary_conditions(case_dir: Path, verbose: bool = True) -> dict[str, list[str]]:
    """Ensure every mesh patch has BC entries in every 0/* field file.

    Returns a dict {field_filename: [added_patch_names]}. Empty dict means
    nothing needed completion.
    """
    boundary_path = case_dir / "constant" / "polyMesh" / "boundary"
    if not boundary_path.exists():
        raise PatchCompleterError(
            f"No polyMesh/boundary at {boundary_path} — run blockMesh first"
        )
    zero_dir = case_dir / "0"
    if not zero_dir.is_dir():
        raise PatchCompleterError(f"No 0/ directory at {zero_dir}")

    patches = parse_polymesh_boundary(boundary_path)
    patch_types = {p.name: p.type_ for p in patches}

    summary: dict[str, list[str]] = {}

    for field_path in sorted(zero_dir.iterdir()):
        if field_path.is_dir() or field_path.name.startswith("."):
            continue
        existing = parse_field_patches(field_path)
        missing = [p for p in patches if p.name not in existing]
        if not missing:
            continue

        # For 'wall' patches: find a template entry to copy from.
        wall_template: str | None = None
        for name, body in existing.items():
            if patch_types.get(name) == "wall":
                wall_template = body
                break

        new_entries: list[tuple[str, str]] = []
        for patch in missing:
            if patch.type_ == "wall":
                if wall_template is None:
                    raise PatchCompleterError(
                        f"{field_path.name}: cannot default wall patch '{patch.name}' — "
                        f"no existing wall-type patch in this field to use as template. "
                        f"Translator output is incomplete: missing both '{patch.name}' AND "
                        f"any wall reference. Cannot safely guess wallFunction init values."
                    )
                new_entries.append((patch.name, wall_template))
            elif patch.type_ == "empty":
                new_entries.append((patch.name, "{ type empty; }"))
            elif patch.type_ == "symmetryPlane":
                new_entries.append((patch.name, "{ type symmetryPlane; }"))
            elif patch.type_ == "patch":
                raise PatchCompleterError(
                    f"{field_path.name}: patch '{patch.name}' is type 'patch' (generic "
                    f"flow boundary, typically inlet or outlet) and was not handled by "
                    f"the Translator. Refusing to default — this almost certainly indicates "
                    f"the Translator dropped a design decision. Check the Translator's "
                    f"output and either: (a) update the Translator prompt to handle this "
                    f"patch, or (b) edit the 0/{field_path.name} file manually with the "
                    f"intended BC."
                )
            else:
                raise PatchCompleterError(
                    f"{field_path.name}: patch '{patch.name}' has unknown type "
                    f"'{patch.type_}' — patch_completer doesn't know how to default. "
                    f"Add handling in fishflow/openfoam/patch_completer.py."
                )

        insert_patch_entries(field_path, new_entries)
        summary[field_path.name] = [name for name, _ in new_entries]
        if verbose:
            print(f"    patch_completer: {field_path.name} <- added "
                  f"{', '.join(name for name, _ in new_entries)}")

    return summary


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", type=Path, required=True, help="OpenFOAM case directory")
    p.add_argument("--quiet", action="store_true")
    args = p.parse_args()
    summary = complete_boundary_conditions(args.case, verbose=not args.quiet)
    if not summary:
        print("All patches already have BC entries — nothing to complete.")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
