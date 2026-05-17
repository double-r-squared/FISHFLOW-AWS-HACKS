#!/usr/bin/env bash
# foam.sh — run any OpenFOAM command inside the local Docker image
#
# Usage:
#   ./scripts/foam.sh blockMesh
#   ./scripts/foam.sh simpleFoam
#   ./scripts/foam.sh bash          # interactive shell
#
# The current directory is mounted at /case inside the container.
# Run from a case directory or pass a path via CASE_DIR:
#   CASE_DIR=./test_cases/vertical_slot_baseline ./scripts/foam.sh blockMesh

set -euo pipefail

IMAGE="fishflow/openfoam:12"
CASE_DIR="${CASE_DIR:-$(pwd)}"
CASE_DIR="$(realpath "$CASE_DIR")"

# Build the image if it doesn't exist yet
if ! docker image inspect "$IMAGE" &>/dev/null; then
  echo "==> Image ${IMAGE} not found. Building..."
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  docker build -t "$IMAGE" "$SCRIPT_DIR/../docker/openfoam"
  echo "==> Build complete."
fi

if [[ $# -eq 0 ]]; then
  echo "Usage: $(basename "$0") <openfoam-command> [args...]"
  echo "       $(basename "$0") bash   # interactive shell"
  exit 1
fi

docker run --rm -it \
  -v "${CASE_DIR}:/case" \
  -w /case \
  "$IMAGE" "$@"
