"""Integration tests for FastAPI routes, file uploads, and AWS Lambda Mangum handler."""

from fastapi.testclient import TestClient

from handler import lambda_handler
from src.api.app import create_app
from src.config import Settings

client = TestClient(create_app(Settings(emotepet_mode="demo")))


def test_health_metadata_and_model_catalog():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["mode"] == "demo"

    assert client.get("/v1").status_code == 200
    assert client.get("/v2").status_code == 200

    models = client.get("/v2/models")
    assert models.status_code == 200
    aliases = {m["alias"] for m in models.json()}
    assert {"nova-lite", "claude-haiku", "llama3-8b", "titan-express"}.issubset(aliases)


def test_v1_vision_detects_faces_and_handles_no_face():
    resp = client.post(
        "/v1/vision",
        json={"bucket": "demo-bucket", "imageName": "happy_owner.jpg"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["faces_detected"] == 1
    assert data["faces"][0]["classified_emotion"] == "HAPPY"

    no_face = client.post(
        "/v1/vision",
        json={"bucket": "demo-bucket", "imageName": "bola_no_face.jpg"},
    )
    assert no_face.status_code == 200
    assert no_face.json()["faces_detected"] == 0


def test_v2_vision_multimodel_and_bilingual():
    resp = client.post(
        "/v2/vision",
        json={
            "bucket": "demo-bucket",
            "imageName": "black_cat_portrait.jpg",
            "model": "claude-haiku",
            "language": "pt-BR",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["pets_detected"] == 1
    assert data["model_used"] == "anthropic.claude-3-5-haiku-20241022-v1:0"
    pet = data["pets"][0]
    assert pet["breed"] == "Domestic Shorthair Cat"
    assert pet["language"] == "pt-BR"
    assert "Gatos" in pet["care_tips"]["summary"]


def test_v2_vision_direct_upload_and_validation():
    good = client.post(
        "/v2/vision/upload?model=llama3-8b&language=en",
        files={"file": ("golden_retriever.jpg", b"\xff\xd8\xff\xe0fake-jpeg", "image/jpeg")},
    )
    assert good.status_code == 200
    body = good.json()
    assert body["pets_detected"] == 1
    assert body["model_used"] == "meta.llama3-8b-instruct-v1:0"

    bad_type = client.post(
        "/v2/vision/upload",
        files={"file": ("notes.txt", b"not-an-image", "text/plain")},
    )
    assert bad_type.status_code == 400

    missing_fields = client.post("/v2/vision", json={"bucket": "only-bucket"})
    assert missing_fields.status_code == 422


def test_aws_lambda_mangum_handler_executes_http_api_v2_event():
    event = {
        "version": "2.0",
        "routeKey": "GET /health",
        "rawPath": "/health",
        "rawQueryString": "",
        "headers": {"host": "example.execute-api.us-east-1.amazonaws.com"},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": "/health",
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "pytest",
            }
        },
        "isBase64Encoded": False,
    }
    result = lambda_handler(event, None)
    assert result["statusCode"] == 200
    assert '"status":"ok"' in result["body"]
