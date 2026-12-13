"""Core multimodal vision orchestration pipeline (Storage + Vision + Multi-Model GenAI)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any, Literal

from src.config import ModelSpec, Settings, resolve_model_spec
from src.observability import StructuredLogger
from src.schemas import (
    PetAnalysis,
    PetCareTips,
    VisionV1Response,
    VisionV2Response,
)
from src.services.bedrock_service import BedrockService
from src.services.cache import CacheBackend, TTLCache
from src.services.demo_providers import DemoGenAIService, DemoStorageService, DemoVisionService
from src.services.rekognition_service import RekognitionService
from src.services.s3_service import S3Service

CareTipsCacheKey = tuple[str, str, str]
CareTipsCacheValue = tuple[PetCareTips, ModelSpec]


class VisionPipeline:
    """Coordinates S3/upload ingestion, Rekognition analysis, and Bedrock GenAI recommendations.

    Uses a bounded thread pool to parallelize independent AWS I/O calls and a thread-safe TTL
    cache to avoid redundant LLM invocations for repeated `(breed, model, language)` lookups.
    """

    def __init__(
        self,
        settings: Settings,
        storage: Any,
        vision: Any,
        genai: Any,
        logger: StructuredLogger,
        *,
        care_tips_cache: CacheBackend[CareTipsCacheKey, CareTipsCacheValue] | None = None,
        max_workers: int | None = None,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.vision = vision
        self.genai = genai
        self.logger = logger
        self.care_tips_cache: CacheBackend[CareTipsCacheKey, CareTipsCacheValue] = (
            care_tips_cache
            if care_tips_cache is not None
            else TTLCache(
                maxsize=settings.care_tips_cache_maxsize,
                ttl_seconds=settings.care_tips_cache_ttl_s,
            )
        )
        self._max_workers = max(1, max_workers or settings.pipeline_max_workers)
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="emotepet-io",
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> VisionPipeline:
        logger = StructuredLogger(settings)
        if settings.emotepet_mode == "aws":
            return cls(
                settings=settings,
                storage=S3Service(settings),
                vision=RekognitionService(settings),
                genai=BedrockService(settings),
                logger=logger,
            )
        return cls(
            settings=settings,
            storage=DemoStorageService(),
            vision=DemoVisionService(),
            genai=DemoGenAIService(default_model=settings.bedrock_default_model),
            logger=logger,
        )

    def close(self) -> None:
        """Gracefully shut down the pipeline worker pool."""
        self._executor.shutdown(wait=False)

    def cache_stats(self) -> dict[str, int | float]:
        """Return GenAI care-tips cache hit/miss metrics."""
        return self.care_tips_cache.stats()

    def analyze_faces_s3(self, bucket: str, image_name: str) -> VisionV1Response:
        """V1 pipeline: detect human faces and top-confidence emotions from an S3 image."""
        faces_f = self._executor.submit(
            self.vision.detect_faces, bucket=bucket, image_name=image_name
        )
        url_f = self._executor.submit(self.storage.get_presigned_url, bucket, image_name)
        created_f = self._executor.submit(self.storage.get_created_timestamp, bucket, image_name)

        faces = faces_f.result()
        image_url = url_f.result()
        created_at = created_f.result()

        self.logger.info(
            "vision_v1_completed",
            bucket=bucket,
            image_name=image_name,
            faces_detected=len(faces),
        )
        return VisionV1Response(
            mode=self.settings.emotepet_mode,
            url_to_image=image_url,
            created_image=created_at,
            faces_detected=len(faces),
            faces=faces,
        )

    def analyze_faces_and_pets_s3(
        self,
        bucket: str,
        image_name: str,
        model_key: str | None = None,
        language: Literal["en", "pt-BR"] | None = None,
    ) -> VisionV2Response:
        """V2 pipeline: detect faces, emotions, and pet breeds from S3 + generate GenAI care tips."""
        faces_f = self._executor.submit(
            self.vision.detect_faces, bucket=bucket, image_name=image_name
        )
        pets_f = self._executor.submit(
            self.vision.detect_pets, bucket=bucket, image_name=image_name
        )
        url_f = self._executor.submit(self.storage.get_presigned_url, bucket, image_name)
        created_f = self._executor.submit(self.storage.get_created_timestamp, bucket, image_name)

        return self._build_v2_response(
            image_url=url_f.result(),
            created_at=created_f.result(),
            faces=faces_f.result(),
            pet_labels=pets_f.result(),
            model_key=model_key,
            language=language,
            source={"bucket": bucket, "image_name": image_name},
        )

    def analyze_uploaded_bytes(
        self,
        image_bytes: bytes,
        filename: str,
        model_key: str | None = None,
        language: Literal["en", "pt-BR"] | None = None,
    ) -> VisionV2Response:
        """Direct-upload V2 pipeline: analyze uploaded image bytes without requiring S3 pre-upload."""
        faces_f = self._executor.submit(
            self.vision.detect_faces, image_bytes=image_bytes, image_name=filename
        )
        pets_f = self._executor.submit(
            self.vision.detect_pets, image_bytes=image_bytes, image_name=filename
        )
        created_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        return self._build_v2_response(
            image_url=f"upload://{filename}",
            created_at=created_at,
            faces=faces_f.result(),
            pet_labels=pets_f.result(),
            model_key=model_key,
            language=language,
            source={"upload_filename": filename, "bytes": len(image_bytes)},
        )

    def _get_or_generate_care_tips(
        self,
        breed: str,
        resolved_spec: ModelSpec,
        lang: Literal["en", "pt-BR"],
    ) -> tuple[PetCareTips, ModelSpec]:
        cache_key: CareTipsCacheKey = (breed.strip().lower(), resolved_spec.model_id, lang)
        cached = self.care_tips_cache.get(cache_key)
        if cached is not None:
            return cached

        result = self.genai.generate_care_tips(
            breed=breed,
            model_key=resolved_spec.alias,
            language=lang,
        )
        self.care_tips_cache.set(cache_key, result)
        return result

    def _build_v2_response(
        self,
        *,
        image_url: str,
        created_at: str,
        faces: list,
        pet_labels: list,
        model_key: str | None,
        language: Literal["en", "pt-BR"] | None,
        source: dict[str, Any],
    ) -> VisionV2Response:
        lang = language or self.settings.default_language
        resolved_spec = resolve_model_spec(model_key or self.settings.bedrock_default_model)

        futures = [
            (
                pet,
                self._executor.submit(
                    self._get_or_generate_care_tips,
                    pet.name,
                    resolved_spec,
                    lang,
                ),
            )
            for pet in pet_labels
        ]

        pets: list[PetAnalysis] = []
        for pet, future in futures:
            care_tips, used_spec = future.result()
            pets.append(
                PetAnalysis(
                    breed=pet.name,
                    confidence=pet.confidence,
                    model_used=used_spec.model_id,
                    language=lang,
                    care_tips=care_tips,
                    labels=[pet],
                )
            )

        self.logger.info(
            "vision_v2_completed",
            **source,
            faces_detected=len(faces),
            pets_detected=len(pets),
            model_used=resolved_spec.model_id,
        )
        return VisionV2Response(
            mode=self.settings.emotepet_mode,
            url_to_image=image_url,
            created_image=created_at,
            faces_detected=len(faces),
            faces=faces,
            pets_detected=len(pets),
            model_used=resolved_spec.model_id,
            pets=pets,
        )
