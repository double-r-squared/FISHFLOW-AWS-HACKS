"""Router Lambda — S3-event triggered dispatcher.

v1 (MVP, us-west-2 only): receives an S3 ObjectCreated event when the
client finishes uploading sketch.stl + input.json to s3://<inputs>/<request_id>/,
queries ElectricityMap to record current carbon intensity, then launches a
Fargate task running the OpenFOAM container to execute the full pipeline.

v2 (deferred): query ElectricityMap forecast for multiple regions, pick
the greenest one, launch the Fargate task into that region instead of
always us-west-2.

The Lambda is intentionally thin — it does not run pipeline logic. All
biology compute lives in the Fargate task (deploy/handlers/pipeline/).
"""
from __future__ import annotations


def lambda_handler(event: dict, context) -> dict:
    """Entry point.

    event: S3 ObjectCreated event. The s3.object.key is the full path
    inside the input bucket; we expect the shape
    `inputs/<request_id>/sketch.stl` (the .stl arrival is the
    "submission complete" trigger; input.json must already be present).
    """
    raise NotImplementedError(
        "Router Lambda stub — wire on first implementation pass. Responsibilities: "
        "(1) parse request_id from s3 key, "
        "(2) read s3://<inputs>/<request_id>/input.json to extract species/life_stage, "
        "(3) query ElectricityMap latest carbon intensity for us-west-2, "
        "(4) write _meta.json next to input.json with carbon reading + region + timestamp, "
        "(5) ecs.run_task() with the OpenFOAM task definition + request_id env var."
    )
