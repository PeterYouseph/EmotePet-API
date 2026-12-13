"""Amazon S3 storage service with real presigned URLs and metadata lookup."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.config import Settings, build_botocore_config


class S3Service:
    """Manages S3 object metadata, presigned URL generation, and image uploads."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = boto3.client(
                "s3",
                region_name=self.settings.aws_region,
                config=build_botocore_config(self.settings),
            )
        return self._client

    def get_image_metadata(self, bucket: str, image_name: str) -> dict[str, Any]:
        """Fetch object metadata from S3."""
        return self.client.head_object(Bucket=bucket, Key=image_name)

    def get_created_timestamp(self, bucket: str, image_name: str) -> str:
        """Return formatted UTC last-modified timestamp for an S3 object."""
        metadata = self.get_image_metadata(bucket, image_name)
        last_mod = metadata.get("LastModified")
        if isinstance(last_mod, datetime):
            return last_mod.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

    def get_presigned_url(
        self, bucket: str, image_name: str, expires_in: int | None = None
    ) -> str:
        """Generate a time-limited S3 presigned URL (safe for private buckets)."""
        ttl = expires_in or self.settings.s3_presigned_url_ttl
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": image_name},
            ExpiresIn=ttl,
        )

    def upload_file(
        self, local_path: Path, bucket: str, object_key: str | None = None, overwrite: bool = False
    ) -> bool:
        """Upload a local image to S3, skipping existing objects unless `overwrite=True`."""
        key = object_key or local_path.name
        if not overwrite:
            try:
                self.client.head_object(Bucket=bucket, Key=key)
                return False
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") not in ("404", "NoSuchKey"):
                    raise

        self.client.upload_file(str(local_path), bucket, key)
        return True
