"""Zero-credential deterministic demo providers for local, Docker, and cloud evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from src.config import ModelSpec, resolve_model_spec
from src.schemas import BoundingBox, FaceEmotion, PetCareTips, PetLabel

DEMO_BREED_TIPS: dict[str, dict[str, dict[str, str]]] = {
    "Golden Retriever": {
        "en": {
            "energy_and_exercise": "High energy; benefits from 60-90 minutes of daily walks, fetch, or swimming.",
            "temperament": "Friendly, intelligent, and eager to please — great for families and training.",
            "daily_care": "Brush double coat 2-3 times per week, check ears regularly, and feed portion-controlled meals.",
            "common_health_issues": "Prone to hip/elbow dysplasia, ear infections, and weight gain if under-exercised.",
            "summary": "Golden Retrievers thrive on daily active play, regular coat brushing, and preventive joint care.",
        },
        "pt-BR": {
            "energy_and_exercise": "Energia alta; precisa de 60 a 90 minutos diários de caminhadas, brincadeiras ou natação.",
            "temperament": "Amigável, inteligente e dócil — excelente convivência familiar e fácil adestramento.",
            "daily_care": "Escovar a pelagem dupla 2 a 3 vezes por semana, higienizar orelhas e controlar porções.",
            "common_health_issues": "Predisposição a displasia coxofemoral, otites e sobrepeso sem exercício adequado.",
            "summary": "Golden Retrievers se desenvolvem melhor com exercícios diários, escovação regular e acompanhamento articular.",
        },
    },
    "Domestic Shorthair Cat": {
        "en": {
            "energy_and_exercise": "Moderate bursts of play; two 15-minute interactive wand/chase sessions daily keep them agile.",
            "temperament": "Independent yet affectionate; enjoys predictable routines and elevated vantage points.",
            "daily_care": "Keep litter box spotless, encourage hydration with fresh water fountains, and brush weekly.",
            "common_health_issues": "Watch for urinary tract health, dental tartar, and indoor weight management.",
            "summary": "Domestic Shorthair cats flourish with vertical enrichment, interactive play, and hydration monitoring.",
        },
        "pt-BR": {
            "energy_and_exercise": "Picos moderados de energia; duas sessões diárias de 15 minutos de brincadeira ativa mantêm o bem-estar.",
            "temperament": "Independente e carinhoso; prefere rotinas previsíveis e pontos elevados para observação.",
            "daily_care": "Manter caixa de areia sempre limpa, estimular hidratação com água corrente e escovar semanalmente.",
            "common_health_issues": "Atenção à saúde do trato urinário, tártaro dentário e controle de peso em ambientes internos.",
            "summary": "Gatos de pelo curto prosperam com enriquecimento vertical, estímulo diário e boa hidratação.",
        },
    },
}


class DemoStorageService:
    def get_created_timestamp(self, bucket: str, image_name: str) -> str:
        return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

    def get_presigned_url(self, bucket: str, image_name: str, expires_in: int = 3600) -> str:
        return f"https://{bucket}.s3.amazonaws.com/{image_name}?demo-presigned=true&expires={expires_in}"


class DemoVisionService:
    """Deterministic vision recognizer inferred from filename cues for instant offline demos."""

    def detect_faces(
        self,
        *,
        bucket: str | None = None,
        image_name: str | None = None,
        image_bytes: bytes | None = None,
    ) -> list[FaceEmotion]:
        name = (image_name or "uploaded_photo.jpg").lower()
        if any(tok in name for tok in ("no_face", "only_pet", "ball", "bola", "object")):
            return []
        emotion = "CALM" if "cat" in name else "HAPPY"
        return [
            FaceEmotion(
                position=BoundingBox(height=0.31, left=0.34, top=0.16, width=0.22),
                classified_emotion=emotion,
                classified_emotion_confidence=98.4,
            )
        ]

    def detect_pets(
        self,
        *,
        bucket: str | None = None,
        image_name: str | None = None,
        image_bytes: bytes | None = None,
    ) -> list[PetLabel]:
        name = (image_name or "pet_photo.jpg").lower()
        if any(tok in name for tok in ("no_pet", "ball", "bola", "person_only")):
            return []
        if any(tok in name for tok in ("cat", "gato", "feline", "kitten")):
            return [PetLabel(name="Domestic Shorthair Cat", confidence=97.6)]
        if any(tok in name for tok in ("husky", "siberian")):
            return [PetLabel(name="Siberian Husky", confidence=98.1)]
        if any(tok in name for tok in ("poodle",)):
            return [PetLabel(name="Poodle", confidence=97.9)]
        return [PetLabel(name="Golden Retriever", confidence=99.2)]


class DemoGenAIService:
    """Offline structured pet care generator mirroring BedrockService's exact interface."""

    def __init__(self, default_model: str = "nova-lite") -> None:
        self.default_model = default_model

    def generate_care_tips(
        self,
        breed: str,
        model_key: str | None = None,
        language: Literal["en", "pt-BR"] | None = None,
    ) -> tuple[PetCareTips, ModelSpec]:
        spec = resolve_model_spec(model_key or self.default_model)
        lang: Literal["en", "pt-BR"] = language or "en"
        if breed in DEMO_BREED_TIPS:
            return PetCareTips(**DEMO_BREED_TIPS[breed][lang]), spec

        if lang == "pt-BR":
            tips = PetCareTips(
                energy_and_exercise=f"{breed} se beneficia de rotina diária de exercícios moderados e enriquecimento ambiental.",
                temperament=f"{breed} responde muito bem a reforço positivo e socialização contínua.",
                daily_care="Ofereça alimentação balanceada, água fresca, higiene regular e acompanhamento veterinário.",
                common_health_issues="Mantenha vacinação em dia, controle de parasitas e check-ups anuais.",
                summary=f"Cuidados essenciais para {breed} com foco em bem-estar físico, mental e preventivo.",
            )
        else:
            tips = PetCareTips(
                energy_and_exercise=f"{breed} benefits from consistent daily exercise and mental enrichment.",
                temperament=f"{breed} responds best to positive reinforcement and regular socialization.",
                daily_care="Provide balanced nutrition, clean water, routine grooming, and a safe resting space.",
                common_health_issues="Stay current on preventive vaccinations, parasite control, and annual vet exams.",
                summary=f"Essential wellness and preventive care guide tailored for {breed}.",
            )
        return tips, spec
