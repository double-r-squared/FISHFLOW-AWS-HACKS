# FishFlow

AI agents for fish-passage CFD on OpenFOAM 12. MVP target: vertical-slot fish ladder analysis for juvenile Chinook salmon, web form to PDF report in <60 minutes per job.

See [`docs/timeline.md`](docs/timeline.md) for what's been built, [`docs/diagrams/`](docs/diagrams/) for architecture, [`docs/future/`](docs/future/) for planned-but-not-yet-built scope (UI vision, etc.), and [`FishFlowCFD_MVP_Roadmap.md`](FishFlowCFD_MVP_Roadmap.md) for the 19-week plan.

## First-time setup

```bash
# 1. Install uv (Python package manager — single binary)
curl -fsSL https://astral.sh/uv/install.sh | sh

# 2. Create virtual env and install fishflow + dependencies
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"   # [dev] adds pytest + ruff

# 3. Build the OpenFOAM 12 Docker image (one-time, ~5 min)
docker build -t fishflow/openfoam:12 docker/openfoam/

# 4. (For LLM calls) — credentials, two options:

# Option A (recommended for local dev): copy .env.example to .env and fill in
cp .env.example .env
# then edit .env and set OPENROUTER_API_KEY or ANTHROPIC_API_KEY

# Option B: export in your shell each session
export OPENROUTER_API_KEY=sk-or-...      # OR
export ANTHROPIC_API_KEY=sk-ant-...
```

`.env` is automatically loaded by both the CLI and the test suite (via `python-dotenv`) and is gitignored. Either option works — the CLI / smoke tests pick up whichever you used.

## Running things

### Smoke tests

```bash
./scripts/smoke_test.sh                   # fast unit tests only, ~1s, no API key
./scripts/smoke_test.sh --full            # + integration tests, needs API + Docker
./scripts/smoke_test.sh --pipeline        # full agent pipeline, ~$0.04
./scripts/smoke_test.sh --help            # full options
```

The pipeline is a state machine over six steps:

```
translate  →  mesh  →  solve  →  render  →  assess  →  report
   LLM       Docker    Docker    Docker      LLM       local
```

You control where the pipeline starts and ends:

```bash
./scripts/smoke_test.sh --pipeline                            # all six steps → PDF report
./scripts/smoke_test.sh --pipeline --step translate           # cheapest test (LLM only, no Docker)
./scripts/smoke_test.sh --pipeline --step solve               # CFD only, no plates / Biology / report
./scripts/smoke_test.sh --pipeline --step render              # + visualizations, no Biology
./scripts/smoke_test.sh --pipeline --from assess              # only Biology + report on most recent case
./scripts/smoke_test.sh --pipeline --from report              # rebuild PDF report only (no LLM, no Docker)
```

Logs are organized by step in `logs/<step>/<timestamp>_<step>.{log,json}` — all steps from one pipeline run share the timestamp prefix so `ls logs/*/2026-05-04T030000Z*` shows everything from one run.

Generated PDF reports land at `reports/<unix_ts>-report/report.pdf` at the repo root — each pipeline run gets its own folder so additional artifacts (HTML intermediate, future cost.pdf and methodology.pdf — see `docs/future/multi_doc_reports.md`) live alongside the PDF. Both `logs/` and `reports/` are gitignored — they're regenerable from any pipeline run.

The fast smoke tests (16 tests) run in under a second and verify: package imports, all knowledge files parse, both LLM providers construct, prompt assembly works with no missing placeholders, response parsing handles edge cases. Run these before every commit.

The integration tests make a real LLM call (Claude Haiku to keep cost low) and verify the generated case actually meshes via blockMesh in the Docker container.

### Translator agent (CLI)

Provider is auto-detected from your env (`OPENROUTER_API_KEY` preferred, since OpenRouter proxies to Claude and is cheaper than direct Anthropic API). Override with `--provider` and `--model` if you want a specific combination.

```bash
# Default — auto-picks OpenRouter, uses its default Claude Sonnet 4.5
.venv/bin/python scripts/run_translator.py \
    --input examples/sample_input.json \
    --output /tmp/generated_case \
    --validate

# Pick a specific OpenRouter model (cheap iteration → Haiku, accuracy → Sonnet)
.venv/bin/python scripts/run_translator.py \
    --input examples/sample_input.json \
    --output /tmp/generated_case \
    --model anthropic/claude-haiku-4.5 \
    --validate

# Force a specific provider (only needed if you have multiple keys set)
.venv/bin/python scripts/run_translator.py ... --provider openrouter
.venv/bin/python scripts/run_translator.py ... --provider claude   # Anthropic direct

# Skip --validate to just get the case files without running OpenFOAM
```

The `--validate` flag runs `blockMesh` and `foamRun -solver incompressibleFluid` on the generated case inside our Docker container. Pass means the LLM produced a runnable case.

### OpenFOAM commands directly (no LLM)

```bash
./scripts/foam.sh blockMesh           # mesh the case in cwd
./scripts/foam.sh foamRun -solver incompressibleFluid  # solve

# Or specify a case directory
CASE_DIR=test_cases/vertical_slot_baseline ./scripts/foam.sh blockMesh
```

## Repo layout

```
fishflow/                  Python package
  llm/                       LLMProvider abstraction (Claude, OpenRouter)
  knowledge/                 Loader for namespaced knowledge artifacts
  agents/                    Translator agent (others to come)
knowledge/                 Knowledge base (RAG content)
  base/                      Mechanical: how OpenFOAM works (extracted from tutorials)
  templates/vertical_slot/   Per-geometry: parameters, prompts, reference cases
  species/chinook/           Per-species, per-life-stage: thresholds + guidance
    species_info.md            shared biology
    juvenile/, adult/          life-stage-specific thresholds.json + design_guidance.md
species_knowledge_pipeline/ Source-document → validated thresholds pipeline (stub for now)
docker/openfoam/           OpenFOAM 12 Docker image
docs/
  diagrams/                  Architecture diagrams (D2 + mingrammer)
  timeline.md                Project journal — every change and decision
scripts/
  foam.sh                    Run OpenFOAM commands in container
  build_knowledge_base.py    Extract reference cases from OpenFOAM tutorials
  install_openfoam.sh        Global install (alternative to Docker)
  run_translator.py          CLI for the Translator agent
  smoke_test.sh              Run smoke / integration tests
tests/                     pytest suite
examples/                  Sample inputs
test_cases/                Validated reference OpenFOAM cases
```
