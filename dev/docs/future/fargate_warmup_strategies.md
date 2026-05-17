# Fargate cold-start mitigation for demo + UX

**Status:** ideas-parking-lot. Not committed to. None wired up.

**Prerequisite:** ECR push + first real Fargate task working (currently
pre-subtask-06). All three techniques below assume `ecs.run-task` against
the deployed task definition is functional.

## Problem

A cold Fargate task spends ~60s pulling the 4 GB
`fishflow-dev-pipeline:latest` image from ECR before the entrypoint
runs. Pipeline e2e is ~30s. So first-request wall time on a cold node is
~90s. Subsequent requests on the same Fargate host node (image layers
cached) drop to ~10s pull + 30s pipeline = ~40s.

AWS doesn't expose which node a task lands on, so warming is
probabilistic — but at low task volume, ECS tends to pack tasks onto
fewer nodes, so cache hit rate is high in practice.

## Three viable warm-up techniques (cheapest first)

### 1. Override-command pre-warm (~$0.005, ~60s)

Run a task that overrides the container command to just exit:

```bash
aws ecs run-task \
  --cluster fishflow-dev-pipeline \
  --task-definition fishflow-dev-pipeline \
  --launch-type FARGATE \
  --network-configuration '...' \
  --overrides '{"containerOverrides":[
    {"name":"fishflow-pipeline","command":["echo","warm"]}
  ]}'
```

Image gets pulled to a Fargate node, container runs `echo`, exits.
Image stays cached on that node for ~5-15 min (AWS-managed layer
eviction). Zero LLM cost.

For demo prep: fire 1-2 of these in different AZs (different subnets in
`--network-configuration`) ~2 min before going live. ~90% chance demo
task lands on a warm node.

### 2. Real pre-smoke (~$0.18, ~90s)

Trigger a full pipeline run against the `smoke-01` fixture before going
live. Warms the cache AND proves the e2e works on the deployed
infrastructure (not just local Docker). Worth the LLM cost if you're
nervous about a demo-time regression.

### 3. Keep-alive sidekick task (~$0.04/hour)

Launch a task with `--overrides command=["sleep","86400"]` that holds a
Fargate slot for the demo window. Image stays cached on that host node
for the duration. Demo tasks routed to that node skip the pull.

Heavier than (1); only worth it for a multi-hour demo window with
unpredictable trigger timing.

## Loading-state UX (independent of warm-up)

Whichever warm-up approach we use (or none), the FE's loading state
should be **honest about pipeline phases** rather than a generic
spinner. A 90s wait with status messages feels much better than 90s of
unexplained latency. Suggested copy:

- `Starting pipeline...` (during ECS task pickup + cold pull)
- `Reading STL geometry...` (BYOM preprocessing)
- `Generating CFD case (translator LLM)...` (translate)
- `Running CFD solve (~20s)...` (mesh + solve)
- `Rendering flow plates...` (render)
- `Biology assessment (assess LLM)...` (assess)
- `Generating PDF report...` (report)
- `Done` (verdict + PDF link)

The pipeline already emits structured per-step timing — the result
endpoint just needs to surface the current step name (would require
backend status tracking via DynamoDB or CloudWatch Logs subscription;
deferred per the FE speculation doc).

For MVP without backend status tracking: client polls + cycles through
the message list on an elapsed-time heuristic (e.g., 0-15s "starting",
15-30s "translate", 30-50s "mesh+solve", etc.). Approximate but
acceptable.

## Cost rollup for a demo session

| Item | Cost | Latency benefit |
|---|---|---|
| One override-command pre-warm | ~$0.005 | Cuts ~50s off first user request if hit |
| Two override-command pre-warms (different AZs) | ~$0.01 | ~90% probabilistic warm hit |
| One real pre-smoke | ~$0.18 | Warm + e2e validation |
| Sidekick keep-alive (1 hour) | ~$0.04 | Reliable warm if demo task lands on same node |

For a hackathon demo: **two override-command pre-warms ~2 min before
going live ($0.01)** is the sweet spot. Backup plan: if demo runs cold
anyway, the loading UX carries the user through.

## Related future considerations

- **Smaller image** — 4 GB → 2 GB cuts cold-pull to ~30s. Slimming the
  Dockerfile (multi-stage build, drop unused OF utilities, switch to
  python3-slim base for runtime layer) is its own future subtask.
- **ECR pull-through cache** — minor latency improvement; not really
  worth the setup for a hackathon.
- **Fargate Spot** — cheaper compute but unpredictable; orthogonal to
  cold-start, not relevant for demo.
- **ECS-on-EC2 with image pre-pulled on AMI** — eliminates cold pull
  entirely but adds significant infra surface (you manage the EC2
  nodes). Overkill for MVP.
