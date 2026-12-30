import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from answers_ai.adapters.jwt_verifier import JwtKeyError, JwtVerifier
from answers_ai.adapters.ollama_readiness import OllamaReadiness
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.application.submit_feedback import SubmitFeedback
from answers_ai.main import app
from tests.jwt_support import AUDIENCE, ISSUER, build_token

ENV = {
    "LANGFUSE_HOST": "http://localhost:3000",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
    "LANGFUSE_SECRET_KEY": "sk-lf-test",
    "OLLAMA_URL": "http://localhost:11434/v1",
    "MODEL": "qwen2.5-coder:7b",
}
JWT_ENV = ["JWT_PUBLIC_KEY_PATH", "JWT_ISSUER", "JWT_AUDIENCE"]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in [*ENV, *JWT_ENV, "LLM_TIMEOUT_SECONDS"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # чтобы не подхватить реальный .env и ключи из .keys/
    return monkeypatch


@pytest.fixture
def configured_env(clean_env, tmp_path, public_pem):
    """Все настройки заданы, публичный ключ лежит во временном файле."""
    for key, value in ENV.items():
        clean_env.setenv(key, value)
    key_file = tmp_path / "public.pem"
    key_file.write_bytes(public_pem)
    clean_env.setenv("JWT_PUBLIC_KEY_PATH", str(key_file))
    clean_env.setenv("JWT_ISSUER", ISSUER)
    clean_env.setenv("JWT_AUDIENCE", AUDIENCE)
    return clean_env


def test_lifespan_builds_dependencies(configured_env):
    with TestClient(app) as client:
        assert isinstance(app.state.answer_question, AnswerQuestion)
        assert isinstance(app.state.readiness, OllamaReadiness)
        assert isinstance(app.state.token_verifier, JwtVerifier)
        assert isinstance(app.state.submit_feedback, SubmitFeedback)
        # старт не зависит от доступности Ollama и Langfuse: /health отвечает сразу
        assert client.get("/health").status_code == 200


def test_lifespan_verifier_accepts_tokens_signed_by_matching_key(configured_env, rsa_private_key):
    with TestClient(app):
        principal = app.state.token_verifier.verify(build_token(rsa_private_key, sub="ivan"))

    assert principal.user_id == "ivan"


def test_lifespan_verifier_rejects_tokens_from_another_key(configured_env, other_private_key):
    from answers_ai.domain.errors import InvalidToken

    with TestClient(app):
        with pytest.raises(InvalidToken):
            app.state.token_verifier.verify(build_token(other_private_key))


def test_lifespan_uses_issuer_and_audience_from_settings(configured_env, rsa_private_key):
    from answers_ai.domain.errors import InvalidToken

    configured_env.setenv("JWT_ISSUER", "another-issuer")

    with TestClient(app):
        with pytest.raises(InvalidToken):
            app.state.token_verifier.verify(build_token(rsa_private_key))


def test_startup_fails_without_required_settings(clean_env):
    with pytest.raises(ValidationError):
        with TestClient(app):
            pass


def test_startup_fails_when_public_key_file_is_missing(configured_env, tmp_path):
    configured_env.setenv("JWT_PUBLIC_KEY_PATH", str(tmp_path / "missing.pem"))

    with pytest.raises(JwtKeyError, match="make jwt-keys"):
        with TestClient(app):
            pass


def test_startup_fails_with_default_key_path_when_keys_were_not_created(configured_env):
    configured_env.delenv("JWT_PUBLIC_KEY_PATH")  # по умолчанию .keys/jwt_public.pem, а его нет

    with pytest.raises(JwtKeyError, match="не найден"):
        with TestClient(app):
            pass


def test_startup_fails_when_private_key_is_configured_instead_of_public(
    configured_env, tmp_path, private_pem
):
    key_file = tmp_path / "private.pem"
    key_file.write_bytes(private_pem)
    configured_env.setenv("JWT_PUBLIC_KEY_PATH", str(key_file))

    with pytest.raises(JwtKeyError) as exc_info:
        with TestClient(app):
            pass

    assert private_pem.decode().splitlines()[1] not in str(exc_info.value)


def test_startup_fails_when_key_file_is_garbage(configured_env, tmp_path):
    key_file = tmp_path / "garbage.pem"
    key_file.write_text("not a key", encoding="utf-8")
    configured_env.setenv("JWT_PUBLIC_KEY_PATH", str(key_file))

    with pytest.raises(JwtKeyError):
        with TestClient(app):
            pass
