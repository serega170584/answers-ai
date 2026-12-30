import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Тесты не должны ходить в реальный Langfuse. Переменная читается SDK при создании клиента,
# поэтому задаётся до импорта langfuse в тестируемых модулях.
os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")


def _new_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _private_pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


# Ключи для тестов JWT создаются здесь, файлы из `.keys/` тесты не используют.


@pytest.fixture(scope="session")
def rsa_private_key() -> rsa.RSAPrivateKey:
    return _new_private_key()


@pytest.fixture(scope="session")
def private_pem(rsa_private_key) -> bytes:
    return _private_pem(rsa_private_key)


@pytest.fixture(scope="session")
def public_key(rsa_private_key):
    return rsa_private_key.public_key()


@pytest.fixture(scope="session")
def public_pem(public_key) -> bytes:
    return public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


@pytest.fixture(scope="session")
def other_private_key() -> rsa.RSAPrivateKey:
    """Ключ, которому сервис не доверяет."""
    return _new_private_key()
