"""Private recording storage."""

from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]

from heckle.core.config import Settings


def recording_client(settings: Settings) -> Any | None:
    key = settings.r2_access_key_id.get_secret_value()
    secret = settings.r2_secret_access_key.get_secret_value()
    if not (settings.r2_endpoint and key and secret):
        return None
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint,
        region_name="auto",
        config=Config(signature_version="s3v4"),
        aws_access_key_id=key,
        aws_secret_access_key=secret,
    )
