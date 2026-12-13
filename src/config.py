"""Typed application settings and multi-model Bedrock registry."""

from dataclasses import dataclass
from typing import Literal

from botocore.config import Config
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class ModelSpec:
    alias: str
    model_id: str
    provider: str
    api: Literal["converse", "titan_legacy"]
    description: str


MODEL_REGISTRY: dict[str, ModelSpec] = {
    "nova-lite": ModelSpec(
        alias="nova-lite",
        model_id="amazon.nova-lite-v1:0",
        provider="Amazon",
        api="converse",
        description="Fast, cost-efficient Amazon Nova model via Bedrock Converse API.",
    ),
    "claude-haiku": ModelSpec(
        alias="claude-haiku",
        model_id="anthropic.claude-3-5-haiku-20241022-v1:0",
        provider="Anthropic",
        api="converse",
        description="Low-latency Anthropic Claude 3.5 Haiku via Bedrock Converse API.",
    ),
    "llama3-8b": ModelSpec(
        alias="llama3-8b",
        model_id="meta.llama3-8b-instruct-v1:0",
        provider="Meta",
        api="converse",
        description="Open-weights Meta Llama 3 8B Instruct via Bedrock Converse API.",
    ),
    "titan-express": ModelSpec(
        alias="titan-express",
        model_id="amazon.titan-text-express-v1",
        provider="Amazon",
        api="titan_legacy",
        description="Legacy Amazon Titan Text Express adapter (InvokeModel API).",
    ),
}


def resolve_model_spec(model_key: str) -> ModelSpec:
    """Resolve a friendly alias (e.g. 'claude-haiku') or raw Bedrock model ID to a ModelSpec."""
    normalized = model_key.strip()
    if normalized in MODEL_REGISTRY:
        return MODEL_REGISTRY[normalized]
    for spec in MODEL_REGISTRY.values():
        if spec.model_id == normalized:
            return spec
    api_type: Literal["converse", "titan_legacy"] = (
        "titan_legacy" if normalized.startswith("amazon.titan-text") else "converse"
    )
    return ModelSpec(
        alias=normalized,
        model_id=normalized,
        provider="Custom Bedrock",
        api=api_type,
        description="Custom Amazon Bedrock model ID.",
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    emotepet_mode: Literal["demo", "aws"] = "demo"
    aws_region: str = "us-east-1"
    s3_bucket_name: str = "emotepet-media-bucket"
    s3_presigned_url_ttl: int = 3600

    bedrock_default_model: str = "nova-lite"
    bedrock_max_tokens: int = 300
    bedrock_temperature: float = 0.5
    bedrock_top_p: float = 0.9
    default_language: Literal["en", "pt-BR"] = "en"

    rekognition_max_labels: int = 15
    rekognition_min_confidence: float = 80.0

    cloudwatch_log_group: str = "emotepet-vision-logs"
    cloudwatch_enabled: bool = False
    log_level: str = "INFO"

    aws_max_pool_connections: int = 25
    aws_connect_timeout_s: float = 5.0
    aws_read_timeout_s: float = 30.0
    aws_max_retries: int = 3

    pipeline_max_workers: int = 4
    care_tips_cache_maxsize: int = 512
    care_tips_cache_ttl_s: float = 3600.0


def build_botocore_config(settings: Settings) -> Config:
    """Build a shared botocore Config with connection pooling, timeouts, and standard retries."""
    return Config(
        region_name=settings.aws_region,
        max_pool_connections=settings.aws_max_pool_connections,
        connect_timeout=settings.aws_connect_timeout_s,
        read_timeout=settings.aws_read_timeout_s,
        retries={"max_attempts": settings.aws_max_retries, "mode": "standard"},
    )


def get_settings() -> Settings:
    return Settings()
