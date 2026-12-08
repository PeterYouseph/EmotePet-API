"""Unit tests for multi-model Amazon Bedrock service and structured CloudWatch logger."""

import io
import json
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.config import Settings, resolve_model_spec
from src.observability import StructuredLogger
from src.services.bedrock_service import BedrockService, parse_care_tips


def test_model_registry_resolution():
    assert resolve_model_spec("nova-lite").model_id == "amazon.nova-lite-v1:0"
    assert resolve_model_spec("claude-haiku").api == "converse"
    assert resolve_model_spec("llama3-8b").provider == "Meta"
    assert resolve_model_spec("titan-express").api == "titan_legacy"
    assert resolve_model_spec("anthropic.claude-3-5-sonnet-20241022-v2:0").api == "converse"


def test_bedrock_converse_api_multimodel_structured_output():
    mock_client = MagicMock()
    llm_payload = json.dumps(
        {
            "energy_and_exercise": "60 minutes daily walks.",
            "temperament": "Gentle and social.",
            "daily_care": "Brush twice weekly.",
            "common_health_issues": "Hip dysplasia.",
            "summary": "Active family dog.",
        }
    )
    mock_client.converse.return_value = {
        "output": {"message": {"content": [{"text": llm_payload}]}}
    }

    svc = BedrockService(Settings(emotepet_mode="aws"), client=mock_client)
    tips, spec = svc.generate_care_tips("Golden Retriever", model_key="claude-haiku", language="en")

    assert spec.model_id == "anthropic.claude-3-5-haiku-20241022-v1:0"
    assert tips.energy_and_exercise == "60 minutes daily walks."
    assert tips.summary == "Active family dog."
    # Verify single API invocation (fixes original double-invocation bug)
    assert mock_client.converse.call_count == 1
    mock_client.invoke_model.assert_not_called()


def test_bedrock_titan_legacy_adapter_invokes_exactly_once():
    mock_client = MagicMock()
    titan_body = json.dumps({"results": [{"outputText": "Friendly pet that loves playtime."}]})
    mock_client.invoke_model.return_value = {"body": io.BytesIO(titan_body.encode("utf-8"))}

    svc = BedrockService(Settings(emotepet_mode="aws"), client=mock_client)
    tips, spec = svc.generate_care_tips("Beagle", model_key="titan-express", language="en")

    assert spec.model_id == "amazon.titan-text-express-v1"
    assert "Friendly pet" in tips.summary
    assert mock_client.invoke_model.call_count == 1


def test_bedrock_raises_runtime_error_on_aws_client_error():
    mock_client = MagicMock()
    mock_client.converse.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "Model not enabled"}}, "Converse"
    )
    svc = BedrockService(Settings(emotepet_mode="aws"), client=mock_client)
    with pytest.raises(RuntimeError, match="Bedrock invocation failed"):
        svc.generate_care_tips("Poodle", model_key="nova-lite")


def test_parse_care_tips_fallback_for_non_json():
    tips = parse_care_tips("Plain text response about Husky care.", "Husky")
    assert "Husky" in tips.summary


def test_structured_logger_forwards_to_cloudwatch_when_enabled():
    mock_cw = MagicMock()
    settings = Settings(emotepet_mode="aws", cloudwatch_enabled=True)
    log = StructuredLogger(settings, cw_client=mock_cw)
    log.info("test_event", faces=2, err=ValueError("serializable"))
    assert mock_cw.put_log_events.call_count == 1
