"""Multi-model Amazon Bedrock GenAI service (Converse API + Titan legacy adapter)."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from src.config import ModelSpec, Settings, build_botocore_config, resolve_model_spec
from src.schemas import PetCareTips


def build_care_prompt(breed: str, language: Literal["en", "pt-BR"] = "en") -> str:
    """Build a concise, JSON-structured prompt for pet care guidance."""
    lang_label = "Portuguese (pt-BR)" if language == "pt-BR" else "English"
    return (
        f"You are a veterinary care assistant. Provide concise, practical care tips for the pet "
        f"breed or species '{breed}' in {lang_label}.\n"
        "Respond ONLY with a valid JSON object containing exactly these 5 string keys:\n"
        "- energy_and_exercise\n"
        "- temperament\n"
        "- daily_care\n"
        "- common_health_issues\n"
        "- summary\n"
        "Keep each value concise (1-2 sentences)."
    )


def parse_care_tips(raw_text: str, breed: str) -> PetCareTips:
    """Parse structured JSON from an LLM response with a safe plain-text fallback."""
    cleaned = raw_text.strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            return PetCareTips(
                energy_and_exercise=str(data.get("energy_and_exercise", "")).strip()
                or "Regular daily play and exercise suited to age and size.",
                temperament=str(data.get("temperament", "")).strip()
                or "Affectionate and responsive to positive reinforcement.",
                daily_care=str(data.get("daily_care", "")).strip()
                or "Balanced nutrition, fresh water, grooming, and enrichment.",
                common_health_issues=str(data.get("common_health_issues", "")).strip()
                or "Routine veterinary checkups and preventive vaccinations are recommended.",
                summary=str(data.get("summary", "")).strip()
                or f"General care overview for {breed}.",
            )
        except json.JSONDecodeError:
            pass

    fallback_text = cleaned or f"Care guidance for {breed}."
    return PetCareTips(
        energy_and_exercise="Regular daily exercise tailored to breed energy levels.",
        temperament="Responds best to consistent socialization and positive reinforcement.",
        daily_care="Provide balanced nutrition, hygiene, and routine enrichment.",
        common_health_issues="Schedule annual veterinary wellness exams and vaccinations.",
        summary=fallback_text[:400],
    )


class BedrockService:
    """Multi-model Amazon Bedrock client supporting Nova, Claude, Llama 3, and Titan."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = boto3.client(
                "bedrock-runtime",
                region_name=self.settings.aws_region,
                config=build_botocore_config(self.settings),
            )
        return self._client

    def generate_care_tips(
        self,
        breed: str,
        model_key: str | None = None,
        language: Literal["en", "pt-BR"] | None = None,
    ) -> tuple[PetCareTips, ModelSpec]:
        """Generate structured pet care tips using the requested Bedrock foundation model."""
        spec = resolve_model_spec(model_key or self.settings.bedrock_default_model)
        lang = language or self.settings.default_language
        prompt = build_care_prompt(breed, language=lang)

        try:
            if spec.api == "titan_legacy":
                raw_text = self._invoke_titan(spec.model_id, prompt)
            else:
                raw_text = self._invoke_converse(spec.model_id, prompt)
            return parse_care_tips(raw_text, breed), spec
        except (ClientError, BotoCoreError) as exc:
            raise RuntimeError(f"Bedrock invocation failed for {spec.model_id}: {exc}") from exc

    def _invoke_converse(self, model_id: str, prompt: str) -> str:
        """Unified Amazon Bedrock Converse API (Nova, Claude, Llama 3, Mistral, etc.)."""
        response = self.client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={
                "maxTokens": self.settings.bedrock_max_tokens,
                "temperature": self.settings.bedrock_temperature,
                "topP": self.settings.bedrock_top_p,
            },
        )
        content_blocks = response.get("output", {}).get("message", {}).get("content", [])
        return "\n".join(block.get("text", "") for block in content_blocks if "text" in block)

    def _invoke_titan(self, model_id: str, prompt: str) -> str:
        """Legacy single-call adapter for Amazon Titan Text models."""
        body = json.dumps(
            {
                "inputText": prompt,
                "textGenerationConfig": {
                    "maxTokenCount": self.settings.bedrock_max_tokens,
                    "temperature": self.settings.bedrock_temperature,
                    "topP": self.settings.bedrock_top_p,
                },
            }
        )
        response = self.client.invoke_model(
            modelId=model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        parsed = json.loads(response["body"].read().decode("utf-8"))
        return str(parsed["results"][0]["outputText"])
