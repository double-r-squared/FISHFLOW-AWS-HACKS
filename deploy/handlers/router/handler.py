"""Router Lambda — S3-event triggered dispatcher.

Triggered by `s3:ObjectCreated:*` on inputs/<request_id>/sketch.stl.
Reads the sibling input.json, fetches live carbon data from ElectricityMap
(subtask 16; falls back to hardcoded values on ANY HTTP failure), writes a
_meta.json sidecar, then launches an ECS Fargate task via ecs.run_task
with REQUEST_ID overridden.

Trigger ordering contract (deploy/api/contract.yaml): clients upload
input.json FIRST, then sketch.stl. The .stl arrival is the trigger
because (a) it's larger so it lands last, (b) it's the geometric source
of truth without which the pipeline can't run, and (c) it gives the
client a single "submission complete" signal.

v1 (MVP): always launches in us-west-2 (the Fargate cluster's region).
ElectricityMap zone hardcoded `US-NW-BPAT`; carbon-intensity + power-
breakdown live from ElectricityMap as of subtask 16, with hardcoded
fallback (180 gCO2/kWh, `carbon_data_stale: true`) on any API failure.
v2 (deferred): cross-region carbon-aware routing.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.parse
from typing import Any

import boto3

# Two import styles: relative for local pytest (deploy.handlers.router
# package context); absolute for the Lambda bundle (CodeUri=../handlers/router/
# ships electricitymap_client.py as a sibling top-level module). Same idiom
# as subtask 08's upload_url.py — Lambda's flat bundle has no parent package.
try:
    from . import electricitymap_client as emap  # type: ignore[import]
    from . import electricitymap_stub as emap_stub  # type: ignore[import]
except ImportError:  # Lambda runtime (flat bundle, no parent package)
    import electricitymap_client as emap  # type: ignore[import]
    import electricitymap_stub as emap_stub  # type: ignore[import]

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# MVP carbon-intensity FALLBACK constants — used when ElectricityMap is
# unreachable (timeout, 5xx, 4xx, parse error). The success path replaces
# the carbon_intensity_gco2_per_kwh + power_breakdown + renewable_pct +
# fossil_free_pct + carbon_data_datetime fields with live values.
MVP_ELECTRICITYMAP_ZONE = "US-NW-BPAT"
MVP_CARBON_INTENSITY_GCO2_PER_KWH = 180
MVP_REGION = "us-west-2"

# Secrets Manager ID for the ElectricityMap API key. Matches the secret
# created out-of-band by `aws secretsmanager create-secret` + the IAM
# grant in `deploy/iac/template.yaml`'s RouterFunction Policies block.
ELECTRICITYMAP_SECRET_ID = "fishflow/electricitymap/api_key"

# HTTP timeout for ElectricityMap calls. Router Lambda has a 30s timeout,
# but we make TWO HTTP calls + S3 reads + ecs.run_task. 5s per call leaves
# ~20s of headroom for the rest. Per spec hard-constraint.
EMAP_HTTP_TIMEOUT_S = 5.0


def _region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or MVP_REGION


def _parse_request_id(s3_key: str) -> str | None:
    """Extract `<request_id>` from `inputs/<request_id>/sketch.stl`.

    Returns None for any key not matching the trigger shape (malformed
    event, debug uploads, etc.). Caller logs + skips.
    """
    key = urllib.parse.unquote_plus(s3_key)
    parts = key.split("/")
    if len(parts) != 3:
        return None
    if parts[0] != "inputs" or parts[2] != "sketch.stl":
        return None
    return parts[1] or None


def _read_input_json(s3_client: Any, bucket: str, request_id: str) -> dict:
    key = f"inputs/{request_id}/input.json"
    response = s3_client.get_object(Bucket=bucket, Key=key)
    return json.loads(response["Body"].read())


def _fallback_carbon_block() -> dict:
    """Conservative defaults used when ElectricityMap is unreachable.

    `carbon_data_stale: true` is the load-bearing field — the FE renders
    a "Cached estimate" indicator from it, and the Fargate report
    embeds the same disclaimer.
    """
    return {
        "carbon_intensity_gco2_per_kwh": MVP_CARBON_INTENSITY_GCO2_PER_KWH,
        "zone": MVP_ELECTRICITYMAP_ZONE,
        "region": MVP_REGION,
        "power_breakdown": None,
        "renewable_pct": None,
        "fossil_free_pct": None,
        "carbon_data_datetime": None,
        "carbon_data_stale": True,
    }


def _compose_carbon_block(
    intensity: "emap.CarbonIntensityPoint",
    breakdown: "emap.PowerBreakdown",
    *,
    stale: bool,
) -> dict:
    """Build the carbon block dict from the dataclass pair. Used by
    both live-API and stub paths — shape is identical regardless of
    source. The DISPATCH side knows live-vs-stub; the carbon block
    itself never reveals it (per subtask 18 "indistinguishable" rule)."""
    return {
        "carbon_intensity_gco2_per_kwh": intensity.carbon_intensity_gco2_per_kwh,
        "zone": intensity.zone,
        "region": MVP_REGION,
        "power_breakdown": breakdown.source_breakdown_pct,
        "renewable_pct": breakdown.renewable_pct,
        "fossil_free_pct": breakdown.fossil_free_pct,
        # Carbon-intensity reading's timestamp; power-breakdown may be
        # slightly different but the intensity is what the user-visible
        # number tracks.
        "carbon_data_datetime": intensity.datetime_iso,
        "carbon_data_stale": stale,
    }


def _fetch_live(
    api_key: str, zone: str
) -> tuple["emap.CarbonIntensityPoint", "emap.PowerBreakdown"]:
    intensity = emap.latest_carbon_intensity(
        zone, api_key=api_key, timeout=EMAP_HTTP_TIMEOUT_S
    )
    breakdown = emap.latest_power_breakdown(
        zone, api_key=api_key, timeout=EMAP_HTTP_TIMEOUT_S
    )
    return intensity, breakdown


def _fetch_stub(
    zone: str,
) -> tuple["emap.CarbonIntensityPoint", "emap.PowerBreakdown"]:
    intensity = emap_stub.latest_carbon_intensity(zone)
    breakdown = emap_stub.latest_power_breakdown(zone)
    return intensity, breakdown


def _get_electricitymap_key(sm_client: Any = None) -> str:
    """Inline Secrets Manager fetch — Router Lambda bundle doesn't
    include the shared `common.secrets` helper, and the call is one-line."""
    region = _region()
    sm = sm_client or boto3.client("secretsmanager", region_name=region)
    return sm.get_secret_value(SecretId=ELECTRICITYMAP_SECRET_ID)["SecretString"]


def _resolve_carbon_block(
    *, sm_client: Any = None, zone: str = MVP_ELECTRICITYMAP_ZONE
) -> dict:
    """Three-tier fallback chain (subtask 18):
       PRIMARY:   Live ElectricityMap (raises on sandbox-mode response too).
       SECONDARY: Regional-baseline stub (curated realistic per-zone data).
       TERTIARY:  Hardcoded fallback (180 gCO2/kWh, enrichment nulls,
                  `carbon_data_stale: true`).

    Stub responses are FRESH (carbon_data_stale: false) — they're curated
    realistic data, not a degraded marker. Only the tertiary hardcoded
    path sets stale=true. The carbon block produced is shape-identical
    across all three tiers; only the DISPATCH side distinguishes them.
    """
    # PRIMARY: live API.
    try:
        api_key = _get_electricitymap_key(sm_client=sm_client)
        intensity, breakdown = _fetch_live(api_key, zone)
        logger.info("carbon_tier=live zone=%s", zone)
        return _compose_carbon_block(intensity, breakdown, stale=False)
    except emap.ElectricityMapError as exc:
        logger.warning(
            "ElectricityMap primary failed (%s) — falling through to stub",
            exc,
        )
    except Exception as exc:
        logger.warning(
            "ElectricityMap primary failed (secrets/other: %s: %s) — "
            "falling through to stub",
            type(exc).__name__, exc,
        )

    # SECONDARY: regional-baseline stub.
    try:
        intensity, breakdown = _fetch_stub(zone)
        logger.info("carbon_tier=stub zone=%s", zone)
        return _compose_carbon_block(intensity, breakdown, stale=False)
    except emap.ElectricityMapError as exc:
        logger.warning(
            "Stub also rejected zone %r (%s) — falling through to hardcoded",
            zone, exc,
        )

    # TERTIARY: hardcoded last-resort.
    logger.info("carbon_tier=hardcoded zone=%s", zone)
    return _fallback_carbon_block()


def _write_meta_json(
    s3_client: Any,
    bucket: str,
    request_id: str,
    input_data: dict,
    *,
    sm_client: Any = None,
) -> str:
    """Write _meta.json carrying live (or fallback) carbon snapshot +
    species telemetry."""
    carbon = _resolve_carbon_block(sm_client=sm_client)
    meta = {
        **carbon,
        "species": input_data.get("species", "chinook"),
        "life_stage": input_data.get("life_stage", "adult"),
    }
    key = f"inputs/{request_id}/_meta.json"
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(meta, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    return key


def _launch_fargate_task(ecs_client: Any, request_id: str) -> str:
    # Env-var names follow the FISHFLOW_ prefix convention used by the
    # SAM template's Globals.Function block (cluster + task def come from
    # there). Subnets + SG are added by RouterFunction.Environment so they
    # don't pollute every Lambda's env.
    cluster = os.environ["FISHFLOW_ECS_CLUSTER"]
    task_def = os.environ["FISHFLOW_TASK_DEFINITION"]
    subnets = [s.strip() for s in os.environ["FISHFLOW_ECS_SUBNETS"].split(",") if s.strip()]
    security_group = os.environ["FISHFLOW_ECS_SECURITY_GROUP"]
    if not subnets:
        raise RuntimeError("FISHFLOW_ECS_SUBNETS env var is empty — Router cannot dispatch")

    response = ecs_client.run_task(
        cluster=cluster,
        taskDefinition=task_def,
        launchType="FARGATE",
        networkConfiguration={
            "awsvpcConfiguration": {
                "subnets": subnets,
                "securityGroups": [security_group],
                "assignPublicIp": "ENABLED",
            }
        },
        overrides={
            "containerOverrides": [
                {
                    "name": "pipeline",
                    "environment": [
                        {"name": "REQUEST_ID", "value": request_id},
                    ],
                }
            ]
        },
    )
    failures = response.get("failures") or []
    if failures:
        raise RuntimeError(f"ecs.run_task returned failures: {failures}")
    tasks = response.get("tasks") or []
    if not tasks:
        raise RuntimeError("ecs.run_task returned no tasks and no failures")
    return tasks[0]["taskArn"]


def _process_record(record: dict, *, s3_client: Any, ecs_client: Any) -> dict:
    """Process one S3 event record. Returns a status dict for the response.

    Idempotency: a repeat upload of the same sketch.stl re-launches the
    task; the new run overwrites the prior outputs at the same prefix.
    This is intentional — clients re-uploading have asked for a re-run.
    """
    s3_event = record.get("s3") or {}
    bucket = (s3_event.get("bucket") or {}).get("name")
    key = (s3_event.get("object") or {}).get("key")
    if not bucket or not key:
        logger.warning("malformed S3 record (no bucket or key): %s", record)
        return {"status": "skipped", "reason": "malformed_event"}

    request_id = _parse_request_id(key)
    if request_id is None:
        logger.info("ignoring non-trigger key: s3://%s/%s", bucket, key)
        return {"status": "skipped", "reason": "non_trigger_key", "key": key}

    logger.info("processing trigger: request_id=%s bucket=%s", request_id, bucket)

    # Read input.json — if missing, return error WITHOUT launching a task.
    try:
        input_data = _read_input_json(s3_client, bucket, request_id)
    except s3_client.exceptions.NoSuchKey:
        logger.error(
            "input.json missing for request_id=%s — refusing to launch task",
            request_id,
        )
        return {
            "status": "error",
            "statusCode": 400,
            "requestId": request_id,
            "error": "input.json missing — upload it before sketch.stl",
        }

    # Write _meta.json sidecar.
    meta_key = _write_meta_json(s3_client, bucket, request_id, input_data)
    logger.info("wrote sidecar: s3://%s/%s", bucket, meta_key)

    # Launch the Fargate task.
    task_arn = _launch_fargate_task(ecs_client, request_id)
    logger.info(
        "ecs.run_task succeeded: request_id=%s taskArn=%s",
        request_id,
        task_arn,
    )
    return {
        "status": "launched",
        "statusCode": 202,
        "requestId": request_id,
        "taskArn": task_arn,
    }


def lambda_handler(event: dict, context, *, s3_client: Any = None, ecs_client: Any = None) -> dict:
    """Entry point. `s3_client` + `ecs_client` are injectable for tests."""
    region = _region()
    s3_client = s3_client or boto3.client("s3", region_name=region)
    ecs_client = ecs_client or boto3.client("ecs", region_name=region)

    records = event.get("Records") or []
    if not records:
        logger.warning("event had no Records — nothing to process")
        return {"status": "skipped", "reason": "no_records"}

    results = [_process_record(r, s3_client=s3_client, ecs_client=ecs_client) for r in records]
    # For batch events (rare on S3 → Lambda but possible), return the first
    # launched result if any. Otherwise the first skip/error.
    launched = next((r for r in results if r.get("status") == "launched"), None)
    if launched:
        return launched
    return results[0]
