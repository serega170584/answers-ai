import httpx

from answers_ai.domain.models import Readiness

DEFAULT_TIMEOUT_SECONDS = 3.0
DEFAULT_TAG = "latest"


class OllamaReadiness:
    """Проверяет, что Ollama отвечает и настроенная модель установлена.

    Использует обычный httpx, а не клиент langfuse.openai, чтобы проверка не создавала трейсов.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/models"
        self._model = _with_default_tag(model)
        self._timeout = timeout
        self._http_client = http_client

    async def check(self) -> Readiness:
        try:
            response = await self._get()
        except httpx.HTTPError:  # соединение, таймаут и прочие сетевые сбои
            return Readiness(ready=False, reason="unreachable")

        if response.status_code != 200:
            return Readiness(ready=False, reason="bad_response")

        try:
            installed = {item["id"] for item in response.json()["data"]}
        except (ValueError, KeyError, TypeError):
            return Readiness(ready=False, reason="bad_response")

        if self._model not in installed:
            return Readiness(ready=False, reason="model_not_found")
        return Readiness(ready=True)

    async def _get(self) -> httpx.Response:
        if self._http_client is not None:
            return await self._http_client.get(self._url, timeout=self._timeout)
        async with httpx.AsyncClient() as client:
            return await client.get(self._url, timeout=self._timeout)


def _with_default_tag(model: str) -> str:
    """Ollama показывает модели с тегом, а в настройках его часто опускают (`llama3.2`)."""
    return model if ":" in model else f"{model}:{DEFAULT_TAG}"
