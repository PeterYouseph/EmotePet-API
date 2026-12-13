"""Amazon Rekognition vision service for facial emotion and pet breed detection."""

from __future__ import annotations

from typing import Any

import boto3

from src.config import Settings, build_botocore_config
from src.schemas import BoundingBox, FaceEmotion, PetLabel

PET_PARENT_LABELS = {"Dog", "Cat", "Bird", "Fish", "Reptile", "Mammal", "Pet"}
GENERIC_ANIMAL_LABELS = {
    "Animal",
    "Pet",
    "Dog",
    "Cat",
    "Bird",
    "Mammal",
    "Vertebrate",
    "Canidae",
    "Canine",
    "Feline",
    "Carnivore",
    "Terrestrial animal",
    "Dog breed",
    "Cat breed",
    "Dog like mammal",
    "Wildlife",
}


class RekognitionService:
    """Detects human facial emotions and pet breeds via Amazon Rekognition."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = boto3.client(
                "rekognition",
                region_name=self.settings.aws_region,
                config=build_botocore_config(self.settings),
            )
        return self._client

    @staticmethod
    def _build_image_payload(
        bucket: str | None = None,
        image_name: str | None = None,
        image_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        if image_bytes is not None:
            return {"Bytes": image_bytes}
        if bucket and image_name:
            return {"S3Object": {"Bucket": bucket, "Name": image_name}}
        raise ValueError("Provide either image_bytes or both bucket and image_name.")

    def detect_faces(
        self,
        *,
        bucket: str | None = None,
        image_name: str | None = None,
        image_bytes: bytes | None = None,
    ) -> list[FaceEmotion]:
        """Detect faces and return each face's highest-confidence emotion."""
        payload = self._build_image_payload(
            bucket=bucket, image_name=image_name, image_bytes=image_bytes
        )
        raw = self.client.detect_faces(Image=payload, Attributes=["ALL"])
        return self.parse_face_details(raw)

    @staticmethod
    def parse_face_details(rekognition_response: dict[str, Any]) -> list[FaceEmotion]:
        """Extract bounding boxes and highest-confidence emotion per detected face."""
        faces: list[FaceEmotion] = []
        for detail in rekognition_response.get("FaceDetails", []):
            bbox = detail.get("BoundingBox", {})
            emotions = detail.get("Emotions", [])
            top_emotion = max(emotions, key=lambda e: float(e.get("Confidence", 0.0))) if emotions else None
            faces.append(
                FaceEmotion(
                    position=BoundingBox(
                        height=float(bbox["Height"]) if "Height" in bbox else None,
                        left=float(bbox["Left"]) if "Left" in bbox else None,
                        top=float(bbox["Top"]) if "Top" in bbox else None,
                        width=float(bbox["Width"]) if "Width" in bbox else None,
                    ),
                    classified_emotion=str(top_emotion["Type"]) if top_emotion else None,
                    classified_emotion_confidence=(
                        round(float(top_emotion["Confidence"]), 2) if top_emotion else None
                    ),
                )
            )
        return faces

    def detect_pets(
        self,
        *,
        bucket: str | None = None,
        image_name: str | None = None,
        image_bytes: bytes | None = None,
    ) -> list[PetLabel]:
        """Detect pet breeds/species, filtering generic parent taxonomy labels."""
        payload = self._build_image_payload(
            bucket=bucket, image_name=image_name, image_bytes=image_bytes
        )
        raw = self.client.detect_labels(
            Image=payload,
            MaxLabels=self.settings.rekognition_max_labels,
            MinConfidence=self.settings.rekognition_min_confidence,
        )
        return self.extract_pet_breeds(raw)

    @staticmethod
    def extract_pet_breeds(rekognition_response: dict[str, Any]) -> list[PetLabel]:
        """Filter Rekognition labels down to unique, specific pet breeds (or fallback species)."""
        pet_candidates: dict[str, float] = {}
        fallback_species: dict[str, float] = {}

        for label in rekognition_response.get("Labels", []):
            name = str(label.get("Name", "")).strip()
            confidence = round(float(label.get("Confidence", 0.0)), 2)
            parents = {p.get("Name") for p in label.get("Parents", [])}

            if name in {"Dog", "Cat", "Bird", "Rabbit", "Hamster"}:
                fallback_species[name] = max(fallback_species.get(name, 0.0), confidence)

            if parents & PET_PARENT_LABELS and name not in GENERIC_ANIMAL_LABELS:
                pet_candidates[name] = max(pet_candidates.get(name, 0.0), confidence)

        selected = pet_candidates if pet_candidates else fallback_species
        return [
            PetLabel(name=name, confidence=conf)
            for name, conf in sorted(selected.items(), key=lambda item: item[1], reverse=True)
        ]
