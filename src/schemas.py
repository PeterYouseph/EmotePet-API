"""Pydantic v2 request and response schemas for EmotePet API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VisionRequest(BaseModel):
    """Input payload referencing an image stored in Amazon S3 (or demo mode)."""

    model_config = ConfigDict(populate_by_name=True)

    bucket: str = Field(..., min_length=1, examples=["emotepet-media-bucket"])
    image_name: str = Field(
        ...,
        alias="imageName",
        min_length=1,
        examples=["golden_retriever_and_owner.jpg"],
    )
    model: str | None = Field(
        default=None,
        description="Optional LLM alias ('nova-lite', 'claude-haiku', 'llama3-8b', 'titan-express') or Bedrock model ID.",
    )
    language: Literal["en", "pt-BR"] | None = Field(
        default=None,
        description="Output language for GenAI pet care guidance ('en' or 'pt-BR').",
    )


class BoundingBox(BaseModel):
    height: float | None = None
    left: float | None = None
    top: float | None = None
    width: float | None = None


class FaceEmotion(BaseModel):
    position: BoundingBox
    classified_emotion: str | None = None
    classified_emotion_confidence: float | None = None


class PetLabel(BaseModel):
    name: str
    confidence: float


class PetCareTips(BaseModel):
    energy_and_exercise: str
    temperament: str
    daily_care: str
    common_health_issues: str
    summary: str


class PetAnalysis(BaseModel):
    breed: str
    confidence: float
    model_used: str
    language: Literal["en", "pt-BR"]
    care_tips: PetCareTips
    labels: list[PetLabel]


class VisionV1Response(BaseModel):
    mode: Literal["demo", "aws"]
    url_to_image: str
    created_image: str
    faces_detected: int
    faces: list[FaceEmotion]


class VisionV2Response(VisionV1Response):
    pets_detected: int
    model_used: str
    pets: list[PetAnalysis]


class ModelInfo(BaseModel):
    alias: str
    model_id: str
    provider: str
    api: str
    description: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    mode: Literal["demo", "aws"]
    default_model: str
