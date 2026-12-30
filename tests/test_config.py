from pathlib import Path

import pytest
from pydantic import ValidationError

from answers_ai.config import JwtSettings, Settings

JWT_ENV = ["JWT_PUBLIC_KEY_PATH", "JWT_ISSUER", "JWT_AUDIENCE"]

ENV = {
    "LANGFUSE_HOST": "http://localhost:3000",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-public",
    "LANGFUSE_SECRET_KEY": "sk-lf-secret",
    "OLLAMA_URL": "http://localhost:11434/v1",
    "MODEL": "llama3.2",
}


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in [*ENV, "LLM_TIMEOUT_SECONDS"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # чтобы не подхватить реальный .env
    return monkeypatch


def test_reads_values_from_environment(clean_env):
    for key, value in ENV.items():
        clean_env.setenv(key, value)

    settings = Settings()

    assert settings.langfuse_host == "http://localhost:3000"
    assert settings.ollama_url == "http://localhost:11434/v1"
    assert settings.model == "llama3.2"
    assert settings.langfuse_public_key.get_secret_value() == "pk-lf-public"
    assert settings.llm_timeout_seconds == 30.0


def test_timeout_is_configurable(clean_env):
    for key, value in ENV.items():
        clean_env.setenv(key, value)
    clean_env.setenv("LLM_TIMEOUT_SECONDS", "5")

    assert Settings().llm_timeout_seconds == 5.0


@pytest.mark.parametrize("missing", list(ENV))
def test_missing_required_setting_fails(clean_env, missing):
    for key, value in ENV.items():
        if key != missing:
            clean_env.setenv(key, value)

    with pytest.raises(ValidationError) as exc:
        Settings()

    assert missing.lower() in str(exc.value).lower()


def test_secrets_are_not_exposed_in_repr(clean_env):
    for key, value in ENV.items():
        clean_env.setenv(key, value)

    text = repr(Settings())

    assert "pk-lf-public" not in text
    assert "sk-lf-secret" not in text


@pytest.fixture
def clean_jwt_env(monkeypatch, tmp_path):
    for name in [*JWT_ENV, *ENV, "LLM_TIMEOUT_SECONDS"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # чтобы не подхватить реальный .env
    return monkeypatch


def test_jwt_settings_defaults(clean_jwt_env):
    settings = JwtSettings()

    assert settings.jwt_public_key_path == Path(".keys/jwt_public.pem")
    assert settings.jwt_issuer == "answers-ai-dev"
    assert settings.jwt_audience == "answers-ai"


def test_jwt_settings_work_without_langfuse_and_ollama_variables(clean_jwt_env):
    # скрипту выпуска токена не нужны ключи Langfuse и адрес Ollama
    JwtSettings()

    with pytest.raises(ValidationError):
        Settings()


def test_jwt_settings_read_environment(clean_jwt_env):
    clean_jwt_env.setenv("JWT_PUBLIC_KEY_PATH", "/etc/keys/public.pem")
    clean_jwt_env.setenv("JWT_ISSUER", "my-issuer")
    clean_jwt_env.setenv("JWT_AUDIENCE", "my-audience")

    settings = JwtSettings()

    assert settings.jwt_public_key_path == Path("/etc/keys/public.pem")
    assert settings.jwt_issuer == "my-issuer"
    assert settings.jwt_audience == "my-audience"


def test_jwt_settings_read_dotenv_file_and_ignore_foreign_variables(clean_jwt_env, tmp_path):
    (tmp_path / ".env").write_text(
        "JWT_ISSUER=from-file\nLANGFUSE_HOST=http://localhost:3000\nUNRELATED=1\n",
        encoding="utf-8",
    )

    settings = JwtSettings()

    assert settings.jwt_issuer == "from-file"
    assert settings.jwt_audience == "answers-ai"


def test_environment_overrides_dotenv_file(clean_jwt_env, tmp_path):
    (tmp_path / ".env").write_text("JWT_ISSUER=from-file\n", encoding="utf-8")
    clean_jwt_env.setenv("JWT_ISSUER", "from-environment")

    assert JwtSettings().jwt_issuer == "from-environment"
