"""FastAPI application exposing V1/V2 multimodal vision and multi-model GenAI endpoints."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile

from src.config import MODEL_REGISTRY, Settings, get_settings
from src.schemas import (
    HealthResponse,
    ModelInfo,
    VisionRequest,
    VisionV1Response,
    VisionV2Response,
)
from src.services.vision_pipeline import VisionPipeline

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB (Amazon Rekognition synchronous byte limit)
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


def create_app(
    settings_override: Settings | None = None,
    pipeline_override: VisionPipeline | None = None,
) -> FastAPI:
    """Create and configure the EmotePet FastAPI application with a shared pipeline singleton."""
    settings = settings_override or get_settings()
    shared_pipeline = pipeline_override or VisionPipeline.from_settings(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = settings
        application.state.pipeline = shared_pipeline
        try:
            yield
        finally:
            if pipeline_override is None:
                shared_pipeline.close()

    app = FastAPI(
        title="EmotePet API",
        version="2.0.0",
        description=(
            "Multimodal Cloud AI API for human facial emotion recognition, pet breed detection, "
            "and multi-model Generative AI care recommendations (Amazon Rekognition + Amazon Bedrock)."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.pipeline = shared_pipeline

    def _get_settings() -> Settings:
        return settings

    def _get_pipeline() -> VisionPipeline:
        return shared_pipeline

    @app.get("/", response_model=HealthResponse, tags=["Health"])
    @app.get("/health", response_model=HealthResponse, tags=["Health"])
    def health(
        cfg: Annotated[Settings, Depends(_get_settings)],
    ) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="emotepet-api",
            version=app.version,
            mode=cfg.emotepet_mode,
            default_model=cfg.bedrock_default_model,
        )

    @app.get("/v1", tags=["Metadata"])
    def v1_description() -> dict[str, str]:
        return {
            "version": "v1",
            "capabilities": "Facial emotion detection from S3 images via Amazon Rekognition.",
        }

    @app.get("/v2", tags=["Metadata"])
    def v2_description() -> dict[str, str]:
        return {
            "version": "v2",
            "capabilities": (
                "Multimodal face emotion + pet breed detection with multi-model "
                "Amazon Bedrock care recommendations (S3 or direct upload)."
            ),
        }

    @app.get("/v2/models", response_model=list[ModelInfo], tags=["Models"])
    def list_models() -> list[ModelInfo]:
        return [
            ModelInfo(
                alias=spec.alias,
                model_id=spec.model_id,
                provider=spec.provider,
                api=spec.api,
                description=spec.description,
            )
            for spec in MODEL_REGISTRY.values()
        ]

    @app.get("/v2/cache/stats", tags=["Observability"])
    def cache_stats(
        pipeline: Annotated[VisionPipeline, Depends(_get_pipeline)],
    ) -> dict[str, int | float]:
        """Return live hit/miss statistics for the GenAI care-tips TTL cache."""
        return pipeline.cache_stats()

    @app.post("/v1/vision", response_model=VisionV1Response, tags=["Vision V1"])
    def vision_v1(
        payload: VisionRequest,
        pipeline: Annotated[VisionPipeline, Depends(_get_pipeline)],
    ) -> VisionV1Response:
        try:
            return pipeline.analyze_faces_s3(payload.bucket, payload.image_name)
        except Exception as exc:
            pipeline.logger.error("vision_v1_failed", error=str(exc))
            raise HTTPException(status_code=500, detail=f"Vision V1 processing error: {exc}") from exc

    @app.post("/v2/vision", response_model=VisionV2Response, tags=["Vision V2"])
    def vision_v2(
        payload: VisionRequest,
        pipeline: Annotated[VisionPipeline, Depends(_get_pipeline)],
    ) -> VisionV2Response:
        try:
            return pipeline.analyze_faces_and_pets_s3(
                bucket=payload.bucket,
                image_name=payload.image_name,
                model_key=payload.model,
                language=payload.language,
            )
        except Exception as exc:
            pipeline.logger.error("vision_v2_failed", error=str(exc))
            raise HTTPException(status_code=500, detail=f"Vision V2 processing error: {exc}") from exc

    @app.post("/v2/vision/upload", response_model=VisionV2Response, tags=["Vision V2"])
    async def vision_v2_upload(
        file: Annotated[UploadFile, File(...)],
        pipeline: Annotated[VisionPipeline, Depends(_get_pipeline)],
        model: Annotated[
            str | None,
            Query(
                description="LLM alias (nova-lite, claude-haiku, llama3-8b, titan-express) or Bedrock model ID."
            ),
        ] = None,
        language: Annotated[Literal["en", "pt-BR"] | None, Query()] = None,
    ) -> VisionV2Response:
        if file.content_type not in ALLOWED_CONTENT_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported content type '{file.content_type}'. Allowed: {sorted(ALLOWED_CONTENT_TYPES)}",
            )

        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB synchronous limit.",
            )

        try:
            return await asyncio.to_thread(
                pipeline.analyze_uploaded_bytes,
                image_bytes=data,
                filename=file.filename or "upload.jpg",
                model_key=model,
                language=language,
            )
        except Exception as exc:
            pipeline.logger.error("vision_v2_upload_failed", error=str(exc))
            raise HTTPException(
                status_code=500, detail=f"Vision V2 upload processing error: {exc}"
            ) from exc

    return app


app = create_app()
