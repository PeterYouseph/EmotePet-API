"""CLI helper to batch-upload local images into an Amazon S3 bucket."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.config import get_settings
from src.services.s3_service import S3Service

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def upload_directory(directory: Path, bucket: str, overwrite: bool = False) -> tuple[int, int]:
    """Upload all supported image files in `directory` to `bucket`. Returns (uploaded, skipped)."""
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"Directory not found: {directory}")

    s3 = S3Service(get_settings())
    uploaded = 0
    skipped = 0

    for file_path in sorted(directory.rglob("*")):
        if not file_path.is_file() or file_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        key = file_path.relative_to(directory).as_posix()
        if s3.upload_file(file_path, bucket, object_key=key, overwrite=overwrite):
            uploaded += 1
        else:
            skipped += 1

    return uploaded, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload local pet/portrait images to Amazon S3.")
    parser.add_argument("--dir", required=True, type=Path, help="Local image directory.")
    parser.add_argument("--bucket", required=True, help="Target S3 bucket name.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing S3 keys.")
    args = parser.parse_args()

    uploaded, skipped = upload_directory(args.dir, args.bucket, overwrite=args.overwrite)
    print(f"Upload complete: {uploaded} uploaded, {skipped} skipped (already existed).")


if __name__ == "__main__":
    main()
