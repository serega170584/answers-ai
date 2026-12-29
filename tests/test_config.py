import pytest
from pydantic import ValidationError

from answers_ai.config import Settings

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
