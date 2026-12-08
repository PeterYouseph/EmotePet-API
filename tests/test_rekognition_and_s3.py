"""Unit tests for Rekognition parsing (max-confidence emotion & breed filtering) and S3 service."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.config import Settings
from src.services.rekognition_service import RekognitionService
from src.services.s3_service import S3Service


def test_rekognition_selects_highest_confidence_emotion_regardless_of_order():
    raw_response = {
        "FaceDetails": [
            {
                "BoundingBox": {"Height": 0.4, "Left": 0.2, "Top": 0.1, "Width": 0.3},
                # Intentionally unsorted: CALM is first, HAPPY has highest confidence
                "Emotions": [
                    {"Type": "CALM", "Confidence": 12.5},
                    {"Type": "HAPPY", "Confidence": 98.765},
                    {"Type": "SURPRISED", "Confidence": 4.2},
                ],
            }
        ]
    }
    faces = RekognitionService.parse_face_details(raw_response)
    assert len(faces) == 1
    assert faces[0].classified_emotion == "HAPPY"
    assert faces[0].classified_emotion_confidence == 98.77
    assert faces[0].position.height == pytest.approx(0.4)


def test_rekognition_filters_generic_labels_and_keeps_specific_breeds():
    raw_labels = {
        "Labels": [
            {"Name": "Animal", "Confidence": 99.9, "Parents": []},
            {"Name": "Dog", "Confidence": 99.5, "Parents": [{"Name": "Pet"}, {"Name": "Mammal"}]},
            {"Name": "Canine", "Confidence": 99.2, "Parents": [{"Name": "Mammal"}]},
            {
                "Name": "Golden Retriever",
                "Confidence": 98.4,
                "Parents": [{"Name": "Dog"}, {"Name": "Pet"}],
            },
            {
                "Name": "Beagle",
                "Confidence": 91.2,
                "Parents": [{"Name": "Dog"}],
            },
        ]
    }
    pets = RekognitionService.extract_pet_breeds(raw_labels)
    assert [p.name for p in pets] == ["Golden Retriever", "Beagle"]
    assert pets[0].confidence == 98.4


def test_rekognition_falls_back_to_species_when_no_specific_breed_detected():
    raw_labels = {
        "Labels": [
            {"Name": "Animal", "Confidence": 99.0, "Parents": []},
            {"Name": "Cat", "Confidence": 96.5, "Parents": [{"Name": "Pet"}, {"Name": "Mammal"}]},
        ]
    }
    pets = RekognitionService.extract_pet_breeds(raw_labels)
    assert len(pets) == 1
    assert pets[0].name == "Cat"


def test_s3_presigned_url_metadata_and_idempotent_upload(tmp_path: Path):
    mock_client = MagicMock()
    mock_client.generate_presigned_url.return_value = "https://signed.example.com/pet.jpg?sig=abc"
    mock_client.head_object.return_value = {"LastModified": datetime(2026, 8, 17, 12, 30, 0, tzinfo=UTC)}

    svc = S3Service(Settings(emotepet_mode="aws"), client=mock_client)
    url = svc.get_presigned_url("my-bucket", "pet.jpg", expires_in=600)
    assert url == "https://signed.example.com/pet.jpg?sig=abc"
    mock_client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={"Bucket": "my-bucket", "Key": "pet.jpg"},
        ExpiresIn=600,
    )
    assert svc.get_created_timestamp("my-bucket", "pet.jpg") == "2026-08-17 12:30:00 UTC"

    # Existing object should skip upload
    img = tmp_path / "dog.jpg"
    img.write_bytes(b"fake-jpg")
    assert svc.upload_file(img, "my-bucket") is False
    mock_client.upload_file.assert_not_called()

    # Missing object (404) should trigger upload
    mock_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject"
    )
    assert svc.upload_file(img, "my-bucket") is True
    mock_client.upload_file.assert_called_once()
