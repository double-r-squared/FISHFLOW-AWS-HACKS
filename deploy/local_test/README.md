# Local-test harness

Hard constraint (aws.md §10): every handler runs locally before deploy.

## v1 surface to test

| Component | Local invocation |
|---|---|
| Router Lambda | `deploy/local_test/invoke.sh router` |
| POST /requests | `deploy/local_test/invoke.sh upload-url` |
| GET /requests/{id}/result | `deploy/local_test/invoke.sh result` |
| Fargate pipeline container | `docker run --rm -e REQUEST_ID=... -e FISHFLOW_INPUT_BUCKET=... ... fishflow-pipeline:dev` |

## Lambda handlers — `sam local invoke`

```bash
# Pure-Python handlers; no container build needed.
deploy/local_test/invoke.sh router
deploy/local_test/invoke.sh upload-url
deploy/local_test/invoke.sh result
```

Event fixtures live in `events/`. They mirror the actual shapes:
- `router_s3_event.json` — S3 ObjectCreated event for the Router
- `api_upload_url.json` — HTTP API v2 event for POST /requests
- `api_result.json` — HTTP API v2 event for GET /requests/{id}/result

## Fargate pipeline container — direct `docker run`

The Fargate entrypoint (`deploy/handlers/pipeline/run.py`) runs inside the
OpenFOAM container, not in Lambda. Test it the way Fargate will run it:

```bash
docker build -f deploy/containers/openfoam.Dockerfile -t fishflow-pipeline:dev .

docker run --rm \
  -e REQUEST_ID=local-test-0001 \
  -e FISHFLOW_INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e FISHFLOW_OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -e AWS_REGION=us-west-2 \
  -e OPENROUTER_API_KEY=$(cat dev/.env | grep OPENROUTER | cut -d= -f2) \
  -v ~/.aws:/root/.aws:ro \
  fishflow-pipeline:dev
```

Mount your `~/.aws` so the container can use your IAM creds to hit real
S3 (cheaper than running a full LocalStack stack for one test). Use a
real bucket you own or LocalStack if you want full isolation.

## What this does NOT cover

- HTTP API → Lambda full request flow (use `sam local start-api` if needed)
- S3 → Lambda event-trigger plumbing (verify in cloud after `sam deploy`)
- Cross-region routing (deferred to v2)
