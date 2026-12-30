import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from answers_ai.adapters.ollama_readiness import OllamaReadiness
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.main import app

ENV = {
    "LANGFUSE_HOST": "http://localhost:3000",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
    "LANGFUSE_SECRET_KEY": "sk-lf-test",
    "OLLAMA_URL": "http://localhost:11434/v1",
    "MODEL": "qwen2.5-coder:7b",
}


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in [*ENV, "LLM_TIMEOUT_SECONDS"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # чтобы не подхватить реальный .env
    return monkeypatch


def test_lifespan_builds_dependencies(clean_env):
    for key, value in ENV.items():
        clean_env.setenv(key, value)

    with TestClient(app) as client:
        assert isinstance(app.state.answer_question, AnswerQuestion)
        assert isinstance(app.state.readiness, OllamaReadiness)
        # старт не зависит от доступности Ollama и Langfuse: /health отвечает сразу
        assert client.get("/health").status_code == 200


def test_startup_fails_without_required_settings(clean_env):
    with pytest.raises(ValidationError):
        with TestClient(app):
            pass
