# Дизайн: health-and-errors (этап 2)

## Обзор
Этап добавляет три вещи без изменения use case `AnswerQuestion`:
1. Эндпоинты `GET /health` и `GET /ready`.
2. Типизированные ошибки модели в доменном слое. Адаптер Ollama превращает исключения `openai` в доменные ошибки `LLMUnavailable` и `LLMBadResponse`.
3. Единый формат всех ошибок `{"error": {...}}` через обработчики исключений в слое `api`.

Use case не меняется: доменные ошибки проходят сквозь него, а `@observe` сам помечает спаны как ошибочные.

## Архитектура

```mermaid
flowchart LR
  subgraph api
    R1[routes/answer.py]
    R2[routes/health.py]
    EH[errors.py: обработчики исключений]
  end
  subgraph application
    UC[AnswerQuestion без изменений]
  end
  subgraph domain
    E[errors.py: LLMUnavailable, LLMBadResponse]
    P[ports.py: + ReadinessCheck]
  end
  subgraph adapters
    LLM[llm_openai_compat: openai-ошибки в доменные]
    RDY[ollama_readiness: GET /models через httpx]
  end
  R1 --> UC --> LLM
  LLM -.бросает.-> E
  R2 --> RDY
  RDY -.реализует.-> P
  E -.перехватывает.-> EH
  EH --> клиент[HTTP-ответ]
```

### Путь ошибки модели
```mermaid
sequenceDiagram
  participant C as Клиент
  participant R as Route
  participant U as AnswerQuestion
  participant L as OpenAICompatLLM
  participant O as Ollama
  C->>R: POST /v1/answer
  R->>U: execute()
  U->>L: complete()
  L->>O: POST /chat/completions
  O--xL: таймаут или ошибка
  L-->>U: LLMUnavailable (reason=timeout)
  Note over U: @observe помечает спан level=ERROR, пробрасывает дальше
  U-->>R: исключение
  R-->>C: 503 {"error": {"code": "llm_unavailable", ...}}
```

## Компоненты

### Домен

**`domain/errors.py`** (новый, без импортов инфраструктуры)
- `LLMError(Exception)`: базовый класс с атрибутом `reason: str`. `__str__` возвращает `"<ИмяКласса>: <reason>"`, чтобы тип ошибки попадал в `status_message` спана, который формирует `@observe` как `str(e)`.
- `LLMUnavailable(LLMError)`: модель недоступна.
- `LLMBadResponse(LLMError)`: модель ответила, но результат непригоден.

Значения `reason` используются только в логах и трейсах, клиент их не видит:

| Класс | `reason` |
|---|---|
| `LLMUnavailable` | `timeout`, `connection_error`, `http_5xx`, `model_not_found` |
| `LLMBadResponse` | `http_4xx`, `invalid_response`, `no_choices`, `empty_completion` |

**`domain/models.py`**: добавляется `Readiness(ready: bool, reason: str | None = None)`.

**`domain/ports.py`**: добавляется `ReadinessCheck.check() -> Readiness` (async).

### Адаптеры

**`adapters/llm_openai_compat.py`** (изменяется). Вызов `create(...)` оборачивается в `try/except`. Порядок веток важен, подкласс обрабатывается раньше родителя:

| Исключение `openai` | Доменная ошибка | `reason` | HTTP |
|---|---|---|---|
| `APITimeoutError` | `LLMUnavailable` | `timeout` | 503 |
| `APIConnectionError` | `LLMUnavailable` | `connection_error` | 503 |
| `NotFoundError` (404) | `LLMUnavailable` | `model_not_found` | 503 |
| `APIStatusError`, `status_code >= 500` | `LLMUnavailable` | `http_5xx` | 503 |
| `APIStatusError`, иной статус 4xx | `LLMBadResponse` | `http_4xx` | 502 |
| `APIResponseValidationError` | `LLMBadResponse` | `invalid_response` | 502 |
| `ValueError`, `TypeError`, `AttributeError`, `IndexError`, `KeyError` при вызове или разборе ответа | `LLMBadResponse` | `invalid_response` | 502 |
| Пустой или отсутствующий `choices` | `LLMBadResponse` | `no_choices` | 502 |
| Текст `null`, пуст или состоит из пробелов | `LLMBadResponse` | `empty_completion` | 502 |

Строка про встроенные исключения добавлена по результатам проверки (подзадача 2.5): `openai` и обёртка Langfuse не проверяют структуру ответа строго и на нечитаемом теле 200 выбрасывают именно эти исключения (`AttributeError` на `text/plain` и на choice без `message`, `JSONDecodeError`, который является `ValueError`, на битом JSON). `APIResponseValidationError` по умолчанию не возникает, ветка оставлена на случай изменения настроек клиента. Риск ветки: баг в нашем собственном коде внутри `try` тоже станет `502`. Поэтому в `try` находятся только вызов клиента и разбор ответа.

Каждая доменная ошибка создаётся через `raise ... from exc`, чтобы исходное исключение осталось в цепочке причин для логов. Остальные исключения не перехватываются и становятся `500`.

**`adapters/ollama_readiness.py`** (новый): `OllamaReadiness(base_url, model, timeout=3.0)`
- Делает `GET {base_url}/models` через `httpx.AsyncClient` и читает `data[].id`.
- Используется обычный `httpx`, а не клиент `langfuse.openai`, поэтому проверка гарантированно не создаёт трейсов (требование 7.2).
- Сравнение имени модели: точное совпадение с `id`. Если в `MODEL` нет тега (`:`), сравнивается `"<MODEL>:latest"`, потому что Ollama в списке всегда показывает тег.
- Результаты:

| Ситуация | `Readiness` |
|---|---|
| Модель найдена | `ready=True` |
| Ошибка соединения или таймаут | `ready=False`, `reason="unreachable"` |
| HTTP-код не 200 или тело не разобралось | `ready=False`, `reason="bad_response"` |
| Ollama ответил, модели нет в списке | `ready=False`, `reason="model_not_found"` |

- Таймаут 3 секунды задан константой (требование 2.4: не больше 5).

### Слой API

**`api/errors.py`** (новый)
- `ApiError(Exception)`: `status_code`, `code`, `message`. Используется там, где ошибку формирует сам слой API (например, некорректный заголовок).
- `error_body(code, message, details=None) -> dict`: единственное место, формирующее `{"error": {...}}`.
- `register_exception_handlers(app)` подключает обработчики:

| Перехватываемое исключение | Статус | `code` | Сообщение клиенту |
|---|---|---|---|
| `ApiError` | из исключения | из исключения | из исключения |
| `RequestValidationError` | 422 | `validation_error` | «Некорректный запрос» плюс `details` |
| `StarletteHTTPException` (404, 405 и др.) | из исключения | `http_error` | стандартная фраза статуса |
| `LLMUnavailable` | 503 | `llm_unavailable` | «Модель временно недоступна, повторите запрос позже» |
| `LLMBadResponse` | 502 | `llm_bad_response` | «Модель вернула некорректный ответ» |
| `Exception` | 500 | `internal_error` | «Внутренняя ошибка сервиса» |

- `details` для `422` строится из `exc.errors()`: берутся только `loc` (как имя поля, без префикса `body`) и `msg`. Поля `input` и `ctx` отбрасываются, чтобы не возвращать клиенту его же данные (требование 6.5).
- Логирование: для `LLMError` пишется `warning` с типом и `reason`, для необработанного исключения `logger.exception` со стеком (требование 5.3). Тексты исключений в тела ответов не попадают.

**`api/dependencies.py`** (изменяется): `get_user_id` вместо `HTTPException(400)` выбрасывал `ApiError(400, "invalid_user_id", ...)` (позже заменено спекой `jwt-auth`: проверка токена, `401`). Добавляется `get_readiness_check(request)`, который берёт проверку из `app.state`.

**`api/routes/health.py`** (новый), без префикса `/v1`:
- `GET /health` возвращает `{"status": "ok"}`. Не использует зависимости и не обращается к внешним системам.
- `GET /ready` вызывает `ReadinessCheck.check()`: `200 {"status": "ready"}` или `503 {"status": "not_ready", "reason": "<код>"}`. Тело `/ready` не оформляется как `{"error": ...}`, потому что это ответ проверки состояния, а не ошибка запроса.

**`main.py`** (изменяется): в `lifespan` создаётся `OllamaReadiness(settings.ollama_url, settings.model)` и кладётся в `app.state.readiness`. Вызывается `register_exception_handlers(app)`, подключается роутер `health`. Старт сервиса не зависит от доступности Ollama: клиент не соединяется при создании.

**`pyproject.toml`**: `httpx` добавляется в основные зависимости. Сейчас он стоит только в `dev`, а используется в коде (`ollama_readiness.py`).

## Контракт ответов

| Запрос | Статус | Тело |
|---|---|---|
| `GET /health` | 200 | `{"status":"ok"}` |
| `GET /ready` (готов) | 200 | `{"status":"ready"}` |
| `GET /ready` (не готов) | 503 | `{"status":"not_ready","reason":"model_not_found"}` |
| Некорректный вопрос | 422 | `{"error":{"code":"validation_error","message":"Некорректный запрос","details":[{"field":"question","message":"..."}]}}` |
| Нет токена или он недействителен | 401 | `{"error":{"code":"missing_token","message":"..."}}` (или `token_expired`, `invalid_token`; спека `jwt-auth`) |
| Модель недоступна | 503 | `{"error":{"code":"llm_unavailable","message":"..."}}` |
| Модель ответила некорректно | 502 | `{"error":{"code":"llm_bad_response","message":"..."}}` |
| Неизвестный путь, неверный метод | 404, 405 | `{"error":{"code":"http_error","message":"Not Found"}}` |
| Неожиданный сбой | 500 | `{"error":{"code":"internal_error","message":"..."}}` |

## Наблюдаемость ошибок
- Use case остаётся под `@traced_root`. При доменной ошибке `@observe` ставит корневому спану `level=ERROR` и `status_message=str(e)`. Благодаря `__str__` домена там будет `LLMUnavailable: timeout`, то есть тип ошибки записан (требование 7.1).
- Спан generation от `langfuse.openai` тоже фиксирует исходную ошибку клиента.
- `/health` и `/ready` не используют `@observe` и клиент `langfuse.openai`, поэтому трейсы не создаются.
- Исключения проходят через `@observe` и пробрасываются дальше, поэтому обработчики API видят их как обычно.

## Стратегия тестирования

| Уровень | Что проверяем |
|---|---|
| Unit: адаптер LLM | Каждая строка таблицы соответствий: таймаут, ошибка соединения, 404, 500, 400, пустой `choices`, пустой и пробельный текст. Исходный текст ошибки есть в цепочке `__cause__` |
| Unit: `OllamaReadiness` | Модель найдена, модель с тегом `latest` без указания тега, модели нет, таймаут, соединение, не-200, битый JSON. На подменённом транспорте, без сети |
| Unit: доменные ошибки | `__str__` содержит имя класса и `reason`. Существующий тест границ слоёв автоматически покроет `errors.py` |
| API: ошибки | Для каждой строки таблицы контракта проверяются статус и тело. Для `422` в `details` нет `input` и значения вопроса. Для `500` и `502/503` в теле нет адреса Ollama и текста исключения |
| API: health и ready | `/health` не вызывает проверку готовности, `/ready` для обоих исходов |
| Обновление этапа 1 | Тесты `400` и `422` дополняются проверкой нового тела, коды не меняются. Тест адаптера с ошибкой 500 меняется с «любое исключение» на `LLMUnavailable` |

Для проверки `500` используется `TestClient(app, raise_server_exceptions=False)`, иначе клиент перебросит исключение вместо чтения ответа.

## Соответствие требованиям

| Требование | Где реализовано |
|---|---|
| 1. `/health` | `routes/health.py` |
| 2. `/ready` | `routes/health.py`, `adapters/ollama_readiness.py`, `domain/ports.py` |
| 3. Недоступность модели | `adapters/llm_openai_compat.py`, `domain/errors.py`, `api/errors.py` |
| 4. Некорректный ответ | то же |
| 5. Непредвиденные ошибки | обработчик `Exception` в `api/errors.py` |
| 6. Единый формат | `api/errors.py`, `api/dependencies.py` |
| 7. Наблюдаемость | `domain/errors.py` (`__str__`), поведение `@observe`, отсутствие трассировки в `routes/health.py` |
| 8. Тестируемость | доменные ошибки без инфраструктуры, тесты на подмене транспорта |

## Решения, которые нужно подтвердить

1. **`/ready` обращается к порту напрямую, без use case.** Правило `api → application → domain` формально нарушается: это один вызов без логики, и отдельный use case был бы пустой прослойкой. Если хотите строгость, добавлю `application/check_readiness.py`.
2. **Проверка готовности через `httpx`, а не через клиент OpenAI.** Это исключает трассировку проверки и не зависит от обёртки Langfuse. Цена: отдельный HTTP-клиент и явная зависимость `httpx`.
3. **Модель без тега сравнивается как `<имя>:latest`.** Это моё допущение о поведении Ollama: в `/v1/models` показываются имена с тегами. Проверить стоит при ручной проверке.
4. **Тело `/ready` не в формате `{"error": ...}`.** Это ответ проверки состояния, а не ошибка запроса. Если нужна полная однородность, формат можно изменить.
5. **Код `429` от модели даёт `502`** (подпадает под «иной 4xx»). Отдельного кода для лимитов у Ollama нет, поэтому выделять его не стал.
6. **Заголовок `Retry-After` в `503` не добавляется.** Требованием он не задан.
7. **Поведение `openai` при нечитаемом теле ответа** (проверено при реализации): `APIResponseValidationError` не возникает, вместо него приходят `AttributeError`, `JSONDecodeError` и подобные встроенные исключения. Таблица соответствий дополнена, они превращаются в `502`.
8. **OpenAPI-описание ошибок** (`responses=` в роутах) не включено, документации `/docs` будет не хватать схем ошибок. Это можно добавить отдельно.
9. **Пустой ответ модели даёт `502` (подтверждено).** Рассматривались `500`, `503` и `200` с запасным текстом. Выбран `502`: сбой на стороне модели, повтор запроса может помочь. Это меняет поведение этапа 1, где `content: null` приводил к `200` с пустым `answer`. Различие между пустым и нечитаемым ответом остаётся в `reason` (`empty_completion` и `invalid_response`), клиенту оно не показывается.
