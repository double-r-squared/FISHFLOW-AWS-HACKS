# OpenFOAM Fargate container

The Fargate pipeline task runs everything end-to-end inside a single
container based on `fishflow/openfoam:12`. No Lambda 15-min cap applies —
the task lives as long as it needs to, then exits and scales to zero.

## What's inside

- OpenFOAM 12 runtime (base image)
- Python 3.11+
- The `dev/` package (`fishflow`, `byom`, `scripts/`) installed editable
- The deploy/ Fargate entrypoint (`deploy/handlers/pipeline/run.py`)
- The deploy/ common helpers (`deploy/handlers/common/{s3_io,secrets,metrics}.py`)

## Build

```bash
docker build \
  -f deploy/containers/openfoam.Dockerfile \
  -t fishflow-pipeline:dev \
  .
```

## Push to ECR (after `sam deploy` creates the repo)

```bash
aws ecr get-login-password --region us-west-2 | \
  docker login --username AWS --password-stdin \
  <account>.dkr.ecr.us-west-2.amazonaws.com

docker tag fishflow-pipeline:dev \
  <account>.dkr.ecr.us-west-2.amazonaws.com/fishflow-pipeline:dev

docker push <account>.dkr.ecr.us-west-2.amazonaws.com/fishflow-pipeline:dev
```

The SAM template's ECR repo + task definition will reference this image
tag. The first `sam deploy` creates the empty repo; you push the first
image after that.

## Size target

OpenFOAM v12 base + Python + the pipeline is large. Aim for <6 GB after
trimming unused OpenFOAM utilities (we only need `blockMesh`,
`snappyHexMesh`, `createPatch`, `topoSet`, `subsetMesh`, `checkMesh`,
`foamRun`, `foamToVTK`). Trim in the Dockerfile during the first build
pass.
