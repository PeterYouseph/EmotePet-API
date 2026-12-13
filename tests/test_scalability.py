"""Tests for EmotePet-API scalability features: TTL caching, parallel I/O, and client reuse."""

from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.config import Settings, build_botocore_config, resolve_model_spec
from src.observability import StructuredLogger
from src.schemas import BoundingBox, FaceEmotion, PetCareTips, PetLabel
from src.services.cache import TTLCache
from src.services.vision_pipeline import VisionPipeline


class _SlowFakeStorage:
    def __init__(self, delay_s: float = 0.08) -> None:
        self.delay_s = delay_s

    def get_presigned_url(self, bucket: str, image_name: str) -> str:
        time.sleep(self.delay_s)
        return f"https://{bucket}.s3.amazonaws.com/{image_name}"

    def get_created_timestamp(self, bucket: str, image_name: str) -> str:
        time.sleep(self.delay_s)
        return "2026-12-08 13:30:00 UTC"


class _SlowFakeVision:
    def __init__(self, delay_s: float = 0.08) -> None:
        self.delay_s = delay_s

    def detect_faces(self, **kwargs: Any) -> list[FaceEmotion]:
        time.sleep(self.delay_s)
        return [
            FaceEmotion(
                position=BoundingBox(height=0.2, left=0.2, top=0.2, width=0.2),
                classified_emotion="HAPPY",
                classified_emotion_confidence=99.0,
            )
        ]

    def detect_pets(self, **kwargs: Any) -> list[PetLabel]:
        time.sleep(self.delay_s)
        return [
            PetLabel(name="Golden Retriever", confidence=99.1),
            PetLabel(name="Beagle", confidence=95.4),
        ]


class _CountingSlowGenAI:
    def __init__(self, delay_s: float = 0.08) -> None:
        self.delay_s = delay_s
        self.calls = 0

    def generate_care_tips(
        self, breed: str, model_key: str | None = None, language: str = "en"
    ) -> tuple[PetCareTips, Any]:
        time.sleep(self.delay_s)
        self.calls += 1
        spec = resolve_model_spec(model_key or "nova-lite")
        tips = PetCareTips(
            energy_and_exercise=f"Exercise for {breed}.",
            temperament="Friendly.",
            daily_care="Daily care.",
            common_health_issues="Routine checkups.",
            summary=f"Summary for {breed} ({language}).",
        )
        return tips, spec


def test_ttl_cache_eviction_and_expiration():
    now = [100.0]
    cache: TTLCache[str, int] = TTLCache(maxsize=2, ttl_seconds=10.0, clock=lambda: now[0])

    assert cache.get("a") is None
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == 1  # refreshes LRU order; "b" is now LRU

    cache.set("c", 3)  # evicts "b"
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3

    now[0] += 11.0  # expire entries
    assert cache.get("a") is None
    stats = cache.stats()
    assert stats["evictions"] == 1
    assert stats["hits"] == 3
    assert stats["misses"] == 3


def test_pipeline_parallelizes_io_and_caches_genai_calls():
    settings = Settings(emotepet_mode="demo", pipeline_max_workers=4)
    genai = _CountingSlowGenAI(delay_s=0.08)
    pipeline = VisionPipeline(
        settings=settings,
        storage=_SlowFakeStorage(delay_s=0.08),
        vision=_SlowFakeVision(delay_s=0.08),
        genai=genai,
        logger=StructuredLogger(settings),
        max_workers=4,
    )
    try:
        t0 = time.perf_counter()
        first = pipeline.analyze_faces_and_pets_s3("bucket", "pets.jpg", model_key="nova-lite")
        elapsed_first = time.perf_counter() - t0

        # Sequential would take ~6 * 0.08s = 0.48s; parallel runs in ~2 * 0.08s = ~0.16s
        assert len(first.pets) == 2
        assert genai.calls == 2
        assert elapsed_first < 0.35

        # Second call hits TTL cache for both breeds -> zero new GenAI invocations
        second = pipeline.analyze_faces_and_pets_s3("bucket", "pets.jpg", model_key="nova-lite")
        assert len(second.pets) == 2
        assert genai.calls == 2
        stats = pipeline.cache_stats()
        assert stats["hits"] == 2
        assert stats["misses"] == 2
        assert stats["hit_rate"] == 0.5
    finally:
        pipeline.close()


def test_botocore_config_applies_pooling_and_retries():
    cfg = build_botocore_config(
        Settings(aws_max_pool_connections=32, aws_connect_timeout_s=3.0, aws_max_retries=4)
    )
    assert cfg.max_pool_connections == 32
    assert cfg.connect_timeout == 3.0
    assert cfg.retries == {"max_attempts": 4, "mode": "standard"}


def test_app_reuses_pipeline_and_exposes_cache_stats():
    app = create_app(Settings(emotepet_mode="demo"))
    with TestClient(app) as client:
        r1 = client.post(
            "/v2/vision",
            json={"bucket": "b", "imageName": "golden_retriever.jpg", "model": "nova-lite"},
        )
        r2 = client.post(
            "/v2/vision",
            json={"bucket": "b", "imageName": "golden_retriever.jpg", "model": "nova-lite"},
        )
        assert r1.status_code == 200
        assert r2.status_code == 200

        stats_resp = client.get("/v2/cache/stats")
        assert stats_resp.status_code == 200
        stats = stats_resp.json()
        assert stats["hits"] >= 1
        assert stats["misses"] >= 1
        assert stats["size"] >= 1
