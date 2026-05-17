# Container image for the Fargate pipeline task.
#
# Bundles:
#   - OpenFOAM 12 runtime (base image fishflow/openfoam:12, built locally
#     by dev/scripts/install_openfoam.sh)
#   - Python 3.11+ runtime + the dev/ package (fishflow, byom, scripts)
#   - The deploy/ Fargate entrypoint (deploy/handlers/pipeline/run.py)
#
# Runs as a Fargate task launched by the Router Lambda — NOT as a Lambda
# container, so the 10 GB image-size limit and 15-min execution cap do not
# apply. Target image size is still <6 GB to keep pull latency tolerable.

FROM fishflow/openfoam:12 AS base

# Required env for Fargate task — populated at ecs.run_task() time:
#   REQUEST_ID                   uuid the Router generated
#   INPUT_BUCKET, OUTPUT_BUCKET  S3 bucket names
#   AWS_REGION                   the region the task launched in (always us-west-2 for v1)
#
# OPENROUTER_API_KEY is hydrated at runtime from Secrets Manager
# (deploy/handlers/common/secrets.py) — never baked into the image.
#
# ENV FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1 — allows the single-concave-cell
# artifact the chamber-mode v4 chain produces on chamfered geometries
# (HANDOFF.md §7, aws.md §3).
ENV FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1

# Stub Dockerfile — flesh out during first container build pass:
#   1. Copy dev/ pipeline source into /opt/fishflow/
#   2. pip install -e /opt/fishflow/ (or the published wheel)
#   3. Copy deploy/handlers/pipeline/run.py to /opt/fishflow_entrypoint/
#   4. Copy deploy/handlers/common/{s3_io,secrets,metrics}.py alongside
#   5. ENTRYPOINT ["python", "-m", "fishflow_entrypoint.run"]
#
# CMD is unused (entrypoint reads everything from env vars).
