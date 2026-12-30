# Структура проекта

## Правило зависимостей
`api → application → domain ← adapters`

- `domain` не импортирует FastAPI, openai, langfuse и другие библиотеки инфраструктуры.
- `application` зависит от портов из `domain`. К Langfuse он обращается только через `observability/tracing.py` и не импортирует `langfuse` напрямую.
- `adapters` реализуют порты.
- `api` занимается только HTTP: валидация, заголовки, коды ответа. Исключение: `GET /ready` обращается к порту `ReadinessCheck` напрямую, без use case, потому что это один вызов без логики.
- Зависимости собираются в `dependencies.py` и `main.py`.
- Пользователя определяет `get_user_id` в `api/dependencies.py`: он проверяет токен через порт `TokenVerifier` и не знает про PyJWT.

## Раскладка (этапы 1–3, аутентификация)
```
answers-ai/
├── .kiro/steering/
├── .kiro/specs/            # faq-answer-service, health-and-errors, jwt-auth, masking-and-feedback
├── src/answers_ai/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   ├── routes/answer.py
│   │   ├── routes/health.py
│   │   ├── routes/feedback.py
│   │   ├── schemas.py
│   │   ├── dependencies.py
│   │   └── errors.py
│   ├── application/
│   │   ├── answer_question.py
│   │   └── submit_feedback.py
│   ├── domain/
│   │   ├── models.py
│   │   ├── ports.py
│   │   ├── prompts.py
│   │   ├── identity.py
│   │   └── errors.py
│   ├── adapters/
│   │   ├── feedback_langfuse.py
│   │   ├── jwt_verifier.py
│   │   ├── llm_openai_compat.py
│   │   ├── ollama_readiness.py
│   │   └── retriever_memory.py
│   └── observability/
│       ├── masking.py
│       └── tracing.py
├── tests/
│   ├── domain/
│   ├── adapters/
│   ├── application/
│   ├── observability/
│   ├── probes/         # скрипты для проверок в отдельном процессе
│   └── api/
├── scripts/issue_token.py  # выпуск JWT для разработки, вне пакета сервиса
├── infra/langfuse/         # docker-compose стека Langfuse
├── .keys/                  # ключи JWT для разработки (в .gitignore)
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
- `TokenVerifier.verify(token) -> Principal` (синхронный)
- `FeedbackSink.record(trace_id, user_id, helpful, comment) -> None` (синхронный, не бросает исключений)

## Эндпоинты
- `POST /v1/answer` (требует `Authorization: Bearer <JWT>`)
- `POST /v1/feedback` (требует токен, ответ `202`)
- `GET /health` (liveness, внешние системы не опрашиваются)
- `GET /ready` (readiness: Ollama отвечает и модель установлена, Langfuse не проверяется)

## Ошибки
- Доменные ошибки лежат в `domain/errors.py`: `LLMUnavailable` (`503`), `LLMBadResponse` (`502`).
- Адаптер LLM преобразует исключения `openai` в доменные ошибки.
- Слой `api` (`api/errors.py`) преобразует их в HTTP-ответы. Все ошибки имеют вид `{"error": {"code", "message"}}`. Клиенту не возвращаются адрес Ollama, имя модели, тексты исключений и значения, присланные клиентом.
- Ошибки аутентификации: `TokenExpired` (`401`, `token_expired`), `InvalidToken` (`401`, `invalid_token`), отсутствие токена (`401`, `missing_token`). Во всех `401` заголовок `WWW-Authenticate: Bearer`, сообщения общие, причина только в логе.
- Исключение: тело `/ready` имеет вид `{"status", "reason"}`, потому что это ответ проверки состояния.

## Соглашения
- Один use case в одном модуле.
- Тесты зеркалят структуру `src/`.
- Use case тестируется на заглушках портов, без сети.
- Для проверки `500` в тестах используется `TestClient(app, raise_server_exceptions=False)`.
- Правила идентификатора пользователя (`validate_user_id`) лежат в `domain/identity.py` и общие для сервиса и `scripts/issue_token.py`.
- Тесты JWT создают свою пару ключей (`tests/conftest.py`), файлы из `.keys/` не используют. В `build_token` нужно передавать загруженный объект ключа, а не PEM: загрузка и проверка ключа при каждом вызове замедляет прогон в десятки раз.
- Маскирование проверяется сквозным тестом в **отдельном процессе** (`tests/probes/masking_probe.py`): клиент Langfuse регистрируется в процессе глобально и влиял бы на другие тесты. В тесте есть контрольный прогон без маскирования: он обязан обнаружить утечку, иначе проверки «данных нет» ничего не доказывают.
- В API-тестах верификатор подменяет autouse-фикстура (`tests/api/conftest.py`), потому что `lifespan` в них не запускается.
