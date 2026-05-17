# Subtask 02 — Fargate pipeline entrypoint + container, validated end-to-end

- **Role:** AWS agent
- **Estimated cost:** $0.07 for one paid pipeline validation run; **$0.50 budget cap**
  for iteration. Container build is free. Stretch: $1.00 cap if debugging needs >5 reruns.
- **Estimated effort:** 1 long session (entrypoint + boto3 wiring + Dockerfile + 1 paid run).

## Goal

Make the Fargate pipeline path executable end-to-end. Implement
`deploy/handlers/pipeline/run.py` so that, given a `request_id` and S3-staged
inputs (`sketch.stl` + `input.json` + `_meta.json`), the container runs the full
FishFlow pipeline (translate → mesh → solve → render → assess → report) and
writes `report.pdf` + `assess.json` + `_run_meta.json` to the output bucket.
Build the Docker image locally and verify via `docker run` against fixtures
pre-staged in the live `fishflow-dev-inputs-226996537797` bucket. Acceptance is
the report PDF appearing in the live outputs bucket.

This is the keystone deliverable that unblocks the smoke-test goal — once the
container runs the pipeline correctly, Router + API + ECR-push are mechanical
follow-ups.

**Precedent — subtask 01 is complete:** `dev/scripts/smoke_test.sh` now honors
`FISHFLOW_NATIVE_OPENFOAM=1`, which bypasses the script's `docker run …
fishflow/openfoam:12 …` wraps and execs OpenFOAM utilities natively. The
Fargate container's entrypoint sets this env var and shells out to
`bash dev/scripts/smoke_test.sh --pipeline …`, so `smoke_test.sh` remains the
single source of truth for step sequencing (HANDOFF.md §10). Read
`dev/subtasks/_audit_note_subtask01_native_openfoam_gate.md` for the
helper-function shape and the 10 invocation sites before you start.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No edits to `dev/` source, scripts, thresholds, agent
  prompts, or knowledge. If a `dev/` interface doesn't fit what you need, STOP
  and surface — the refactor belongs in `dev/` under generalist (or another)
  role, not here.
- **Budget cap $0.50** for paid runs. One full pipeline = ~$0.07. If iteration
  looks likely to exceed cap, STOP and surface for budget extension.
- **No mesh-quality changes** to BYOM's chamber-mode v4 chain. Cloud packaging
  around it is fine; tuning it is not.
- **STL is source of truth for slot_width / pool_length / pool_width.** They
  flow through `byom.slot_detection` → `geometric_descriptors.json`. Don't read
  from `user_parameters`.
- **Preserve `_provisional` and `_scaffold_state` flags** end-to-end through
  `assess.json` and CloudWatch metric tags (per aws.md §11).
- **Secrets via Secrets Manager only.** OpenRouter key + ElectricityMap key
  are hydrated at runtime via `boto3`. Never baked into the Dockerfile, never
  logged, never written to disk inside the container.
- **`assess.json` lands in the durable outputs prefix** (long-retention), not
  in a case-dir prefix that lifecycle-ages out (per aws.md §11.1).
- **CloudWatch metrics carry tags** `species`, `life_stage`, `scaffold_state`
  (per aws.md §11.2).
- **ElectricityMap zone is hardcoded `US-NW-BPAT`** for the MVP — DO NOT
  implement real ElectricityMap HTTP yet. Consume the static value from
  `_meta.json` (already written by Router in v1; for this subtask, the test
  fixture's `_meta.json` carries it). Real client is a later subtask.
- **No ECR push, no Router Lambda implementation, no API handler
  implementations, no S3→Router event notification wiring.** All out of scope
  for this subtask.
- **Use `FISHFLOW_NATIVE_OPENFOAM=1` from the entrypoint.** Do not call
  `docker run` from inside the container (nested Docker). Do not duplicate
  smoke_test.sh's step sequencing in Python — invoke `smoke_test.sh` via
  subprocess.

## STOP-and-ask at start of work

Surface to the main agent before writing code:

1. **Dockerfile base image strategy.** Important context discovered after
   the spec's first draft: **no pre-built `fishflow/openfoam:12` image
   exists locally** on this Mac. `dev/scripts/install_openfoam.sh` is a
   **host-install script for Ubuntu/Debian** (apt-installs OF12 into
   `/opt/openfoam12/`) — it does NOT produce a tagged Docker image.
   HANDOFF.md §5 mentions "build via scripts/install_openfoam.sh if missing"
   but that wording is stale; the fork was made on a host that already had
   the image.
   Real options:
   - **(a)** Build from scratch in the Dockerfile: `FROM ubuntu:22.04`,
     `COPY` + `RUN` the existing `install_openfoam.sh` (after stripping
     `sudo` prefixes since you're already root in the build context), then
     layer dev/ + handlers on top. Tag the result `fishflow/openfoam:12` to
     match smoke_test.sh's expectation. Largest blast radius (you control
     every layer); takes ~20-30 min to build the first time, then cached.
   - **(b)** Pull an upstream OF12 image from Docker Hub
     (`openfoam/openfoam12-paraview510` or similar), tag it locally as
     `fishflow/openfoam:12`, and layer dev/ + handlers on top. Faster
     first-build (download vs build); carries an upstream dependency.
   Default if unsure: **(a)** — it stays self-contained, doesn't rely on a
   third-party image registry, and reuses the install script the user
   already trusts.

2. **Working directory inside the container.** The dev/ pipeline writes case
   dirs under `.tmp/pipeline_<ts>/`. Inside Fargate, ephemeral writable storage
   is `/tmp` (default 20 GB on Fargate). Confirm with the main agent that
   running `smoke_test.sh` from `/opt/fishflow` with `.tmp/` at
   `/tmp/.fishflow/.tmp/` (or similar) is the intended pattern.

Don't assume — wait for the main agent's decision on both before implementing.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §8, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask01_native_openfoam_gate.md` — precedent; shows the openfoam_exec helper + 10 invocation sites you'll trigger via subprocess
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/smoke_test.sh` — step sequence SSoT; you invoke this with `FISHFLOW_NATIVE_OPENFOAM=1`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_translator.py`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_render.py`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_biology.py`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_report.py`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/byom/cli.py`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/install_openfoam.sh` — what the OpenFOAM base layer looks like
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/examples/byom_sketch_input.json` — canonical input fixture
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl` — fixture mesh
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/README.md` — your own architecture doc
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — env vars + IAM perms the entrypoint has
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/pipeline/run.py` — current stub with docstring
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/common/{s3_io,metrics,secrets}.py` — current typed surfaces
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/_audit_note_v1_scaffold_and_first_deploy.md` — context on what the v1 scaffold left in stub state

Verify each path exists before starting. STOP on any miss.

## Concrete deliverables

1. **Implement `deploy/handlers/pipeline/run.py`** — full container entrypoint.
   Responsibilities (per the current stub's docstring):
   - Read `REQUEST_ID`, `INPUT_BUCKET`, `OUTPUT_BUCKET`, `AWS_REGION` env vars.
   - Hydrate `OPENROUTER_API_KEY` from Secrets Manager
     (`fishflow/llm/openrouter`); set into the subprocess env.
   - Download `inputs/<request_id>/{sketch.stl, input.json, _meta.json}` from
     S3 to a working directory under `/tmp`.
   - Shell out to `bash dev/scripts/smoke_test.sh --pipeline --input … --mesh … -y`
     with `FISHFLOW_NATIVE_OPENFOAM=1` set in the env. (Or break out per-step
     invocation if needed — but prefer the single smoke_test.sh entry to keep
     step sequencing in one place.)
   - On success: upload `report.pdf`, `assess.json`, and a freshly-written
     `_run_meta.json` (with carbon intensity from input's `_meta.json`,
     wall-clock per step, and final verdict status) to
     `outputs/<request_id>/`.
   - Emit CloudWatch metrics: `wall_clock_seconds` per step (with tags),
     `llm_cost_usd` (sum from translate + assess logs), `carbon_intensity_gco2`
     (echoed from `_meta.json`).
   - Exit 0 on success; non-zero on any unrecoverable failure with a structured
     last-line error log.

2. **Implement `deploy/handlers/common/s3_io.py`** — real `boto3` for download
   + upload. Streaming where reasonable; full-file download is fine for the
   MVP. Honor the existing `S3Layout` dataclass shape.

3. **Implement `deploy/handlers/common/secrets.py`** — `boto3.client('secretsmanager').get_secret_value`
   for OpenRouter + ElectricityMap. In-memory only; never written to disk.

4. **Implement `deploy/handlers/common/metrics.py`** — real
   `boto3.client('cloudwatch').put_metric_data` for `emit_wall_clock`,
   `emit_llm_cost`, `emit_carbon_intensity`. Tag dimensions per aws.md §11.2.

5. **Write `deploy/containers/openfoam.Dockerfile`** — final container image.
   No pre-built `fishflow/openfoam:12` exists locally to extend (see
   STOP-and-ask #1). Default path is to build from `FROM ubuntu:22.04` using
   the existing host-install script:
   ```dockerfile
   FROM ubuntu:22.04
   ENV DEBIAN_FRONTEND=noninteractive
   RUN apt-get update && apt-get install -y wget gnupg ca-certificates python3 python3-pip
   COPY dev/scripts/install_openfoam.sh /tmp/install_openfoam.sh
   # install_openfoam.sh uses sudo; strip it or run as root and replace sudo with ``
   RUN sed -i 's/sudo //g' /tmp/install_openfoam.sh && bash /tmp/install_openfoam.sh
   # Source OF env at runtime
   ENV BASH_ENV=/opt/openfoam12/etc/bashrc
   COPY dev /opt/fishflow
   RUN pip install -e /opt/fishflow  # honors dev/pyproject.toml
   COPY deploy/handlers /opt/fishflow_deploy/handlers
   COPY deploy/scheduler /opt/fishflow_deploy/scheduler
   RUN pip install boto3 weasyprint  # if not already in dev/pyproject.toml
   # WeasyPrint system deps if missing: pango, cairo, libjpeg, etc.
   ENV FISHFLOW_NATIVE_OPENFOAM=1
   ENV PYTHONPATH=/opt/fishflow:/opt/fishflow_deploy
   WORKDIR /opt/fishflow
   ENTRYPOINT ["python3", "-m", "deploy.handlers.pipeline.run"]
   ```
   Adjust as needed for OF env sourcing (a wrapper entrypoint script may be
   cleaner than `BASH_ENV`). Target image size <8 GB.

6. **Local Docker build:**
   ```bash
   docker build -f deploy/containers/openfoam.Dockerfile -t fishflow-dev-pipeline:local .
   ```
   from repo root. Must succeed.

7. **Pre-stage fixtures in live input bucket** (free, idempotent):
   ```bash
   aws s3 cp dev/examples/byom_sketch_input.json \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/input.json
   aws s3 cp dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/sketch.stl
   echo '{"carbon_intensity_gco2_per_kwh": 180, "zone": "US-NW-BPAT", "region": "us-west-2"}' \
     | aws s3 cp - s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/_meta.json
   ```

8. **Paid smoke validation** (~$0.07, logged):
   ```bash
   docker run --rm \
     -e AWS_REGION=us-west-2 \
     -e REQUEST_ID=smoke-01 \
     -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
     -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
     -v ~/.aws:/root/.aws:ro \
     fishflow-dev-pipeline:local
   ```

## Tests

- `deploy/tests/test_common_s3_io.py` — unit tests for key-builders + boto3
  wrappers using `moto`. Target: 6-10 tests.
- `deploy/tests/test_common_secrets.py` — mocked Secrets Manager hydration.
  Target: 3-4 tests.
- `deploy/tests/test_common_metrics.py` — mocked CloudWatch emit; verify tag
  dimensions. Target: 3-5 tests.
- `deploy/tests/test_pipeline_run.py` — entrypoint helpers (env parsing,
  exit codes, error propagation). Mock subprocess. Target: 5-8 tests.
- **No end-to-end test in pytest.** That's the acceptance gate (paid run).

Total target: ~20 new tests.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Unit tests pass
( cd deploy && pytest tests/ -v )

# 2. Image builds
docker build -f deploy/containers/openfoam.Dockerfile -t fishflow-dev-pipeline:local .

# 3. Fixtures staged
aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/
# expected: input.json, sketch.stl, _meta.json

# 4. Paid smoke run
docker run --rm \
  -e AWS_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local

# 5. Outputs verified in live bucket
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/
# expected: report.pdf, assess.json, _run_meta.json

# 6. Visual check of the PDF
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/report.pdf /tmp/
open /tmp/report.pdf
# expected: verdict text + plate images
```

## Out of scope (next subtasks)

- **ECR push + ECS task-definition update** (subtask 03)
- **Router Lambda implementation + S3→Router event notification** (subtask 04)
- **`upload_url` + `result` API handler implementations** (subtask 05)
- **Real ElectricityMap HTTP client** (post-MVP)
- **CORS tightening** (post-MVP, paired with frontend deploy)

## Closing report

Write audit note at
`dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md`
(audit notes and reports live in `dev/subtasks/` alongside the spec — this
fork's convention).

Required sections:

1. **Headline** — one paragraph: what landed, in what state, the one thing
   the main agent should know.
2. **Per-deliverable summary** — table with each deliverable + status.
3. **Files touched** — every path created or modified, one line each.
4. **Deviations from scope** — anything you did that wasn't in this spec
   (including any `dev/` touches — should be none).
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — actual $ spent on the paid smoke validation
   (LLM call costs from translate + assess logs, summed). Compare to the
   $0.50 budget cap.
7. **How to verify** — the acceptance-gate block above with actual observed
   output (PDF lands in outputs bucket, JSON content snapshot, etc.).

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md`.
