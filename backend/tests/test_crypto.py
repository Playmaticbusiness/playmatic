import os

os.environ.setdefault("SECRET_KEY", "clave-de-prueba-para-tests")

from app.core.crypto import PREFIX, decrypt_value, encrypt_value


def test_roundtrip():
    token = "EAAB-token-de-cliente-de-ejemplo"
    cifrado = encrypt_value(token)
    assert cifrado.startswith(PREFIX)
    assert token not in cifrado
    assert decrypt_value(cifrado) == token


def test_legacy_plaintext_passthrough():
    assert decrypt_value("token-antiguo-en-claro") == "token-antiguo-en-claro"


def test_no_double_encrypt():
    cifrado = encrypt_value("abc")
    assert encrypt_value(cifrado) == cifrado


def test_none_and_empty():
    assert encrypt_value(None) is None
    assert encrypt_value("") == ""
    assert decrypt_value(None) is None
