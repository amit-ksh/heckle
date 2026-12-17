"""Encrypt small secrets at rest with a key derived from the existing API key pepper."""

from base64 import urlsafe_b64encode

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from heckle.core.config import Settings

_INFO = b"heckle chat agent auth header v1"


class SecretsUnavailable(Exception):
    pass


def _fernet(settings: Settings) -> Fernet:
    pepper = settings.api_key_pepper.get_secret_value().strip()
    if not pepper:
        raise SecretsUnavailable("Saving an Authorization header needs API_KEY_PEPPER to be set")
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_INFO).derive(pepper.encode())
    return Fernet(urlsafe_b64encode(key))


def encrypt_secret(settings: Settings, value: str) -> str:
    return _fernet(settings).encrypt(value.encode()).decode()


def decrypt_secret(settings: Settings, token: str) -> str | None:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except (InvalidToken, SecretsUnavailable):
        return None
