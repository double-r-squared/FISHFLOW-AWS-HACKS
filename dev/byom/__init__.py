"""BYOM (Bring Your Own Mesh) preprocessor — STL → OpenFOAM case directory.

Subtask 34 v1: minimal, Lambda-deployable preprocessor that accepts a user STL
of a vertical-slot ladder geometry and emits a complete OpenFOAM case directory
ready for ``smoke_test.sh --pipeline --mesh meshes/<name>``.

The package is intentionally independent of the main ``fishflow/`` codebase:

  - Hard rule: no imports from ``fishflow.*`` anywhere in ``byom/``.
  - Hard rule: ``fishflow/`` does not import from ``byom/`` either.
  - Minimal deps: ``numpy``, ``numpy-stl``, ``jinja2``. No PyVista / matplotlib
    / scipy (would blow past Lambda's 250 MB package limit).

The two entry points are:

  - ``byom.preprocess.preprocess_stl(stl_bytes, user_parameters)`` — pure
    function returning ``dict[path, bytes]``. Caller decides write target.
  - ``byom.cli`` — local CLI wrapper that writes the dict to a directory.
  - ``byom.lambda_handler.handler`` — AWS Lambda entry point that returns
    base64-encoded file contents in the HTTP response body.

v1 scope is locked (per subtask spec):
  vertical-slot topology only; STL in meters; streamwise axis = x;
  output is 2D depth-averaged (z extruded to 0.1 m thin slab regardless
  of input z-extent).
"""

from byom.preprocess import preprocess_stl

__all__ = ["preprocess_stl"]
__version__ = "0.1.0"
