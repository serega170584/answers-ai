import httpx
import pytest
from fastapi.testclient import TestClient

from answers_ai.adapters.ollama_readiness import OllamaReadiness
from answers_ai.api.dependencies import get_readiness_check
from answers_ai.domain.models import Readiness
from answers_ai.main import app


class FakeReadiness:
    def __init__(self, result: Readiness | None = None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error
        self.calls = 0

    async def check(self) -> Readiness:
        self.calls += 1
        if self._error:
            raise self._error
        assert self._result is not None
        return self._result


@pytest.fixture
def client():
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def override(readiness) -> None:
    app.dependency_overrides[get_readiness_check] = lambda: readiness


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_does_not_call_readiness_check(client):
    fake = FakeReadiness(Readiness(ready=True))
    override(fake)

    client.get("/health")

    assert fake.calls == 0


def test_health_works_without_any_configured_dependencies(client):
    # lifespan в тестах не запускается, app.state пуст: /health не должен от него зависеть
    assert client.get("/health").status_code == 200


def test_ready_returns_200_when_ready(client):
    override(FakeReadiness(Readiness(ready=True)))

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


@pytest.mark.parametrize("reason", ["unreachable", "bad_response", "model_not_found"])
def test_ready_returns_503_with_reason_when_not_ready(client, reason):
    override(FakeReadiness(Readiness(ready=False, reason=reason)))

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "reason": reason}


def test_ready_calls_check_once_per_request(client):
    fake = FakeReadiness(Readiness(ready=True))
    override(fake)

    client.get("/ready")
    client.get("/ready")

    assert fake.calls == 2


def test_ready_body_does_not_leak_internals(client):
    def refuse(request: httpx.Request):
        raise httpx.ConnectError("refused", request=request)

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    override(
        OllamaReadiness(
            base_url="http://secret-host:11434/v1",
            model="secret-model:7b",
            http_client=http_client,
        )
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "reason": "unreachable"}
    for secret in ("secret-host", "11434", "secret-model", "refused", "Traceback"):
        assert secret not in response.text


def test_ready_check_failure_returns_unified_500(client):
    override(FakeReadiness(error=RuntimeError("secret detail")))

    response = client.get("/ready")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret detail" not in response.text
