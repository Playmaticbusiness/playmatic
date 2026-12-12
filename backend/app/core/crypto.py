"""Cifrado en reposo de credenciales de canal (tokens de clientes).

Los valores se guardan con prefijo ``enc:v1:`` seguido del texto cifrado
Fernet (AES-128-CBC + HMAC) en base64. Los valores antiguos sin prefijo se
leen tal cual (compatibilidad) y se cifran la próxima vez que se escriban.

Clave: variable de entorno ``CREDENTIALS_ENCRYPTION_KEY`` (clave Fernet en
base64 urlsafe de 32 bytes). Si no está definida se deriva de ``SECRET_KEY``
con SHA-256, para que el cifrado funcione sin configuración extra; en
producción conviene definir una clave dedicada y no cambiarla sin re-cifrar.
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

PREFIX = "enc:v1:"


def _fernet() -> Fernet:
    key = os.environ.get("CREDENTIALS_ENCRYPTION_KEY", "").strip()
    if key:
        return Fernet(key.encode())
    secret = os.environ.get("SECRET_KEY", "").strip() or "playmatic-dev-only"
    derived = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(derived)


def encrypt_value(value: str | None) -> str | None:
    if value is None or value == "" or value.startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt_value(value: str | None) -> str | None:
    if value is None or not value.startswith(PREFIX):
        return value
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        # Clave distinta a la que cifró: no filtrar el ciphertext como token.
        return ""


class EncryptedText(TypeDecorator):
    """Text que cifra al escribir y descifra al leer, transparente para la app."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_value(value)

    def process_result_value(self, value, dialect):
        return decrypt_value(value)
