"""Structured JSON logging with lazy, optional Amazon CloudWatch forwarding."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from src.config import Settings


class StructuredLogger:
    """Writes structured JSON events to stdout and optionally forwards to CloudWatch Logs."""

    def __init__(self, settings: Settings, cw_client: Any | None = None) -> None:
        self.settings = settings
        self._cw_client = cw_client
        self._logger = logging.getLogger("emotepet")
        if not self._logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
        self._logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

    def _get_cw_client(self) -> Any:
        if self._cw_client is None:
            self._cw_client = boto3.client("logs", region_name=self.settings.aws_region)
        return self._cw_client

    def _emit(self, level: str, event: str, stream: str, payload: dict[str, Any]) -> None:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": level,
            "event": event,
            "mode": self.settings.emotepet_mode,
            **payload,
        }
        serialized = json.dumps(record, default=str, ensure_ascii=False)
        log_fn = getattr(self._logger, level.lower(), self._logger.info)
        log_fn(serialized)

        if self.settings.cloudwatch_enabled and self.settings.emotepet_mode == "aws":
            self._put_cloudwatch_event(stream, serialized)

    def _put_cloudwatch_event(self, stream_name: str, serialized_message: str) -> None:
        group = self.settings.cloudwatch_log_group
        client = self._get_cw_client()
        try:
            try:
                client.create_log_group(logGroupName=group)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "ResourceAlreadyExistsException":
                    raise

            try:
                client.create_log_stream(logGroupName=group, logStreamName=stream_name)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "ResourceAlreadyExistsException":
                    raise

            client.put_log_events(
                logGroupName=group,
                logStreamName=stream_name,
                logEvents=[
                    {
                        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                        "message": serialized_message,
                    }
                ],
            )
        except (ClientError, BotoCoreError) as exc:
            self._logger.warning("CloudWatch log forwarding skipped: %s", exc)

    def info(self, event: str, **payload: Any) -> None:
        self._emit("INFO", event, "vision-logs", payload)

    def error(self, event: str, **payload: Any) -> None:
        self._emit("ERROR", event, "vision-errors", payload)
