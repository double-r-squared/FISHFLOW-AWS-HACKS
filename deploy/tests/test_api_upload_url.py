"""Unit tests for deploy.handlers.api.upload_url (POST /requests)."""
from __future__ import annotations

import json
import uuid
from urllib.parse import urlparse

import boto3
import pytest

from deploy.handlers.api import upload_url

moto = pytest.importorskip("moto")
mock_aws = moto.mock_aws

REGION = "us-west-2"
INPUT_BUCKET = "test-fishflow-inputs"


def _event(body: dict | str | None) -> dict:
    return {
        "version": "2.0",
        "routeKey": "POST /requests",
        "rawPath": "/requests",
        "headers": {"content-type": "application/json"},
        "requestContext": {"http": {"method": "POST", "path": "/requests"}},
        "body": json.dumps(body) if isinstance(body, dict) else body,
        "isBase64Encoded": False,
    }


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("INPUT_BUCKET", INPUT_BUCKET)


@pytest.fixture
def staged_s3(env):
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(
            Bucket=INPUT_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
        yield s3


# -- happy path ------------------------------------------------------------

def test_upload_url_happy_path_returns_202_with_full_response(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event({"species": "chinook", "life_stage": "adult"}),
        context=None,
        s3_client=staged_s3,
    )
    assert resp["statusCode"] == 202
    body = json.loads(resp["body"])
    # request_id is a UUID
    uuid.UUID(body["request_id"])  # raises if invalid
    # URLs are well-formed http(s) URLs, against the right bucket
    for url_key in ("stl_upload_url", "input_json_upload_url"):
        url = body[url_key]
        parsed = urlparse(url)
        assert parsed.scheme in ("http", "https")
        assert INPUT_BUCKET in url
    # result_url is the contract-relative path
    assert body["result_url"] == f"/requests/{body['request_id']}/result"
    # TTL matches the contract
    assert body["expires_in_seconds"] == 900


def test_upload_url_includes_cors_header(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event({"species": "chinook", "life_stage": "adult"}),
        context=None,
        s3_client=staged_s3,
    )
    assert resp["headers"]["access-control-allow-origin"] == "*"


# -- presigned URL detail --------------------------------------------------

def test_upload_url_presigns_for_correct_s3_keys(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event({"species": "chinook", "life_stage": "adult"}),
        context=None,
        s3_client=staged_s3,
    )
    body = json.loads(resp["body"])
    rid = body["request_id"]
    # boto3-generated presigned URLs encode the object key in the path
    assert f"inputs/{rid}/sketch.stl" in body["stl_upload_url"]
    assert f"inputs/{rid}/input.json" in body["input_json_upload_url"]


# -- validation errors -----------------------------------------------------

@pytest.mark.parametrize(
    "species,life_stage,why",
    [
        ("nonexistent_fish", "adult", "unknown species"),
        ("chinook", "egg", "unknown life_stage"),
        ("steelhead", "juvenile", "steelhead has only adult in catalog"),
        ("sockeye", "juvenile", "sockeye has only adult in catalog"),
    ],
)
def test_upload_url_unsupported_returns_400(
    staged_s3, species: str, life_stage: str, why: str
) -> None:
    resp = upload_url.lambda_handler(
        _event({"species": species, "life_stage": life_stage}),
        context=None,
        s3_client=staged_s3,
    )
    assert resp["statusCode"] == 400, why
    body = json.loads(resp["body"])
    assert body["error_code"] == "UNSUPPORTED_SPECIES"


def test_upload_url_missing_species_returns_400(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event({"life_stage": "adult"}), context=None, s3_client=staged_s3
    )
    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert body["error_code"] == "MISSING_FIELD"


def test_upload_url_missing_life_stage_returns_400(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event({"species": "chinook"}), context=None, s3_client=staged_s3
    )
    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert body["error_code"] == "MISSING_FIELD"


def test_upload_url_malformed_body_returns_400(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event("this-is-not-json"), context=None, s3_client=staged_s3
    )
    assert resp["statusCode"] == 400


def test_upload_url_no_body_returns_400(staged_s3) -> None:
    resp = upload_url.lambda_handler(
        _event(None), context=None, s3_client=staged_s3
    )
    assert resp["statusCode"] == 400


# -- scaffold-state species accepted -------------------------------------

def test_upload_url_accepts_scaffold_state_species(staged_s3) -> None:
    """Scaffold-state species (e.g., sockeye/adult) ARE supported — the
    catalog only filters by existence, not audit status. The verdict
    engine caps confidence at 0.5 downstream; that's not the API's job."""
    resp = upload_url.lambda_handler(
        _event({"species": "sockeye", "life_stage": "adult"}),
        context=None,
        s3_client=staged_s3,
    )
    assert resp["statusCode"] == 202
