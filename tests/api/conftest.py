import pytest

from answers_ai.adapters.jwt_verifier import JwtVerifier
from answers_ai.api.dependencies import get_token_verifier
from answers_ai.main import app
from tests.jwt_support import AUDIENCE, ISSUER, build_token


@pytest.fixture(autouse=True)
def verifier(public_key) -> JwtVerifier:
    """Настоящий верификатор на тестовом ключе: lifespan в тестах не запускается."""
    instance = JwtVerifier(public_key, issuer=ISSUER, audience=AUDIENCE)
    app.dependency_overrides[get_token_verifier] = lambda: instance
    yield instance
    app.dependency_overrides.pop(get_token_verifier, None)


@pytest.fixture
def make_headers(rsa_private_key):
    """Заголовок Authorization с токеном; поля токена задаются аргументами."""

    def factory(**claim_options) -> dict[str, str]:
        return {"Authorization": f"Bearer {build_token(rsa_private_key, **claim_options)}"}

    return factory


@pytest.fixture
def auth_headers(make_headers) -> dict[str, str]:
    """Заголовок для пользователя `user-1`."""
    return make_headers()
