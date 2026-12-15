"""Private recording storage."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import boto3  # type: ignore[import-untyped]
import jwt
from botocore.config import Config  # type: ignore[import-untyped]

from heckle.core.config import Settings

LOCAL_AUDIO_AUDIENCE = "heckle-local-audio"
SIGNED_AUDIO_TTL_SECONDS = 300


def recording_client(settings: Settings) -> Any | None:
    """S3 client when a recordings bucket is configured (credentials from the default chain)."""
    if not settings.recordings_bucket:
        return None
    return boto3.client(
        "s3",
        region_name=settings.aws_region,
        # Virtual-hosted addressing keeps presigned URLs on the regional endpoint.
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )


def local_audio_path(settings: Settings, key: str) -> Path:
    if settings.environment != "dev" or recording_client(settings) is not None:
        raise ValueError("Local recording storage is available only in development without S3")
    root = settings.recordings_dir.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root) or path.suffix not in (".wav", ".mp3"):
        raise ValueError("Invalid recording path")
    return path


def put_audio(settings: Settings, key: str, audio: bytes) -> None:
    if client := recording_client(settings):
        client.put_object(
            Bucket=settings.recordings_bucket,
            Key=key,
            Body=audio,
            ContentType=audio_content_type(key),
        )
        return
    path = local_audio_path(settings, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        temporary.write(audio)
    try:
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def get_audio(settings: Settings, key: str) -> bytes:
    if client := recording_client(settings):
        response = client.get_object(Bucket=settings.recordings_bucket, Key=key)
        with response["Body"] as body:
            return bytes(body.read())
    return local_audio_path(settings, key).read_bytes()


def delete_audio(settings: Settings, key: str) -> None:
    if client := recording_client(settings):
        client.delete_object(Bucket=settings.recordings_bucket, Key=key)
    else:
        local_audio_path(settings, key).unlink(missing_ok=True)


def audio_content_type(key: str) -> str:
    return "audio/mpeg" if key.endswith(".mp3") else "audio/wav"


def sign_audio(settings: Settings, key: str) -> tuple[str, datetime] | None:
    expires_at = datetime.now(UTC) + timedelta(seconds=SIGNED_AUDIO_TTL_SECONDS)
    if client := recording_client(settings):
        url = client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.recordings_bucket, "Key": key},
            ExpiresIn=SIGNED_AUDIO_TTL_SECONDS,
        )
        return url, expires_at
    secret = settings.relay_token_secret.get_secret_value()
    if settings.environment != "dev" or not secret:
        return None
    token = jwt.encode(
        {"aud": LOCAL_AUDIO_AUDIENCE, "sub": key, "exp": expires_at}, secret, algorithm="HS256"
    )
    return f"{settings.public_base_url.rstrip('/')}/audio/{token}", expires_at
