# Структура проекта

## Правило зависимостей
`api → application → domain ← adapters`

- `domain` не импортирует FastAPI, openai, langfuse и другие библиотеки инфраструктуры.
- `application` зависит от портов из `domain`. К Langfuse он обращается только через `observability/tracing.py` и не импортирует `langfuse` напрямую.
- `adapters` реализуют порты.
- `api` занимается только HTTP: валидация, заголовки, коды ответа. Исключение: `GET /ready` обращается к порту `ReadinessCheck` напрямую, без use case, потому что это один вызов без логики.
- Зависимости собираются в `dependencies.py` и `main.py`.

## Раскладка (этапы 1 и 2)
```
answers-ai/
├── .kiro/steering/
├── .kiro/specs/            # faq-answer-service, health-and-errors
├── src/answers_ai/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   ├── routes/answer.py
│   │   ├── routes/health.py
│   │   ├── schemas.py
│   │   ├── dependencies.py
│   │   └── errors.py
│   ├── application/
│   │   └── answer_question.py
│   ├── domain/
│   │   ├── models.py
│   │   ├── ports.py
│   │   ├── prompts.py
│   │   └── errors.py
│   ├── adapters/
│   │   ├── llm_openai_compat.py
│   │   ├── ollama_readiness.py
│   │   └── retriever_memory.py
│   └── observability/
│       └── tracing.py
├── tests/
│   ├── domain/
│   ├── adapters/
│   ├── application/
│   ├── observability/
│   └── api/
├── infra/langfuse/         # docker-compose стека Langfuse
├── postman/                # коллекция запросов
├── Makefile
├── .env.example
├── .gitignore
└── pyproject.toml
```

## Порты (domain/ports.py)
- `Retriever.search(question) -> list[Document]`
- `LLMClient.complete(messages) -> Completion`
- `ReadinessCheck.check() -> Readiness`

## Эндпоинты
- `POST /v1/answer`
- `GET /health` (liveness, внешние системы не опрашиваются)
- `GET /ready` (readiness: Ollama отвечает и модель установлена, Langfuse не проверяется)

## Ошибки
- Доменные ошибки лежат в `domain/errors.py`: `LLMUnavailable` (`503`), `LLMBadResponse` (`502`).
- Адаптер LLM преобразует исключения `openai` в доменные ошибки.
- Слой `api` (`api/errors.py`) преобразует их в HTTP-ответы. Все ошибки имеют вид `{"error": {"code", "message"}}`. Клиенту не возвращаются адрес Ollama, имя модели, тексты исключений и значения, присланные клиентом.
- Исключение: тело `/ready` имеет вид `{"status", "reason"}`, потому что это ответ проверки состояния.

## Соглашения
- Один use case в одном модуле.
- Тесты зеркалят структуру `src/`.
- Use case тестируется на заглушках портов, без сети.
- Для проверки `500` в тестах используется `TestClient(app, raise_server_exceptions=False)`.
