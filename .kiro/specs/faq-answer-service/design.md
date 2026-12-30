# Дизайн: faq-answer-service (этап 1)

## Обзор
Один эндпоинт `POST /v1/answer`. Запрос проходит слои `api → application → domain ← adapters`. Use case ищет контекст, выбирает промпт, вызывает модель и возвращает ответ вместе с `trace_id`. Трассировка в Langfuse встроена в use case и адаптер модели, но не влияет на результат запроса.

## Архитектура

```mermaid
flowchart LR
  client[Клиент] -->|POST /v1/answer| route[api: routes/answer.py]
  route --> uc[application: AnswerQuestion]
  uc --> ret[[Retriever]]
  uc --> llm[[LLMClient]]
  uc --> prompts[domain: prompts]
  ret -.реализует.-> mem[adapters: retriever_memory]
  llm -.реализует.-> oai[adapters: llm_openai_compat]
  oai --> ollama[(Ollama)]
  uc -.трейс.-> lf[(Langfuse)]
  oai -.generation.-> lf
```

### Последовательность
```mermaid
sequenceDiagram
  participant C as Клиент
  participant R as Route
  participant U as AnswerQuestion
  participant T as Retriever
  participant L as LLMClient
  C->>R: POST /v1/answer {question}, Authorization: Bearer
  R->>R: проверка токена и валидация схемы
  R->>U: execute(question, user_id)
  U->>U: открыть трейс (user_id, теги)
  U->>T: search(question) [спан retrieve]
  T-->>U: documents
  U->>U: build_messages(question, documents)
  U->>L: complete(messages) [generation]
  L-->>U: Completion
  U->>U: записать context_found, взять trace_id
  U-->>R: Answer(text, trace_id)
  R-->>C: 200 {answer, trace_id}
```

## Компоненты и интерфейсы

### Домен (`domain/`)
Без импортов FastAPI, openai, langfuse.

**models.py**
- `Document(id: str, title: str, text: str, keywords: tuple[str, ...])`
- `Message(role: Literal["system", "user"], content: str)`
- `Completion(text: str, model: str)`
- `Answer(text: str, trace_id: str | None, context_found: bool)`

**ports.py** (Protocol)
- `Retriever.search(question: str) -> list[Document]` (async)
- `LLMClient.complete(messages: list[Message]) -> Completion` (async)

Порты асинхронные сразу, чтобы на этапе 5 (стриминг) не менять сигнатуры и обвязку.

**prompts.py**
- `build_messages(question: str, documents: list[Document]) -> list[Message]`
- Если `documents` непуст: system-сообщение с инструкциями "отвечай только по контексту, кратко, на языке вопроса" и блоком контекста, user-сообщение с вопросом.
- Если `documents` пуст: system-сообщение "по вопросу в базе знаний нет информации; не выдумывай факты о компании, скажи, что информации нет; на общие вопросы отвечать можно", user-сообщение с вопросом.
- Вопрос попадает только в роль `user`. Тексты промптов лежат константами в этом модуле.

### Application (`application/answer_question.py`)
`AnswerQuestion(retriever: Retriever, llm: LLMClient)`

`async execute(question: str, user_id: str) -> Answer`:
1. Открыть корневой трейс (декоратор из `observability/tracing.py`), записать `user_id` и теги `faq`, `local-llama`.
2. `documents = await self._retrieve(question)`. Метод обёрнут в декоратор спана `retrieve`.
3. `messages = build_messages(question, documents)`.
4. `completion = await llm.complete(messages)`.
5. Записать в метаданные трейса `context_found = bool(documents)`.
6. Вернуть `Answer(text, trace_id=current_trace_id(), context_found)`.

### Observability (`observability/tracing.py`)
Тонкая обёртка над Langfuse SDK. Нужна, чтобы `application` не импортировал `langfuse` напрямую и чтобы все сбои трейсинга глушились в одном месте.
- `traced_root(name)` и `traced_span(name)`: декораторы поверх `@observe`.
- `trace_context(user_id, tags, metadata)`: контекстный менеджер поверх `propagate_attributes`. Ошибка SDK при входе логируется, а блок всё равно выполняется. Исключения самого блока не подавляются.
- `current_trace_id() -> str | None`: внутри `try/except`.
- `init_langfuse(settings)`: создаёт клиент `Langfuse(public_key, secret_key, host)` из настроек и возвращает его.
- `shutdown_langfuse(client)`: `flush()` внутри `try/except`.

**Версии SDK.** Установлены `langfuse 5.3.0` и `openai 3.76.1`. В Langfuse 5.x нет `update_current_trace`: атрибуты трейса (`user_id`, теги, метаданные) задаются через `propagate_attributes`, который распространяет их на все вложенные спаны. Use case вызывает `trace_context` дважды: сначала с `user_id` и тегами (до поиска), затем с `context_found` (вокруг вызова модели). Так `user_id` и теги есть и у спана `retrieve`, а `context_found` у корневого спана и generation.

### Адаптеры (`adapters/`)
**llm_openai_compat.py**: `OpenAICompatLLM(base_url, model, timeout)`
- Использует `AsyncOpenAI` из `langfuse.openai`, поэтому вызов сам становится generation с токенами и временем внутри текущего трейса.
- Параметры вызова: `temperature=0.2`, `timeout=LLM_TIMEOUT_SECONDS`, `max_retries=0`.
- `api_key="ollama"` (значение-заглушка, Ollama его не проверяет).
- Возвращает `Completion(text=choices[0].message.content, model=...)`.

**retriever_memory.py**: `InMemoryRetriever(documents)`
- Документ подходит, если любое из его `keywords` содержится в вопросе (регистр не учитывается).
- Возвращает не более 3 подходящих документов в порядке объявления.
- Начальный набор: 3 документа (возврат, доставка, оплата). Это временные данные для этапа 1.

### API (`api/`)
**schemas.py**
- `AnswerRequest`: `question: str`, валидатор `strip()`, длина 1-1000, иначе `422`.
- `AnswerResponse`: `answer: str`, `trace_id: str | None`.

**dependencies.py**
- `get_user_id`: проверяет токен `Authorization: Bearer` через порт `TokenVerifier` и возвращает `sub`; при отсутствии или недействительности токена `401` (спека `jwt-auth`). Первоначально пользователь определялся заголовком `X-User-Id`, он заменён.
- `get_answer_question(request)`: берёт собранный use case из `app.state`.

**routes/answer.py**: `POST /v1/answer`, `async def`, вызывает use case и возвращает `AnswerResponse`.

### Сборка (`main.py`, `config.py`)
**config.py**: `Settings(BaseSettings)`
- `langfuse_host: str`, `langfuse_public_key: SecretStr`, `langfuse_secret_key: SecretStr`
- `ollama_url: str`, `model: str`, `llm_timeout_seconds: float` (по умолчанию 30)
- Читает окружение и `.env`. Отсутствие обязательного поля роняет запуск с сообщением pydantic.

**main.py**
- `lifespan`: читает `Settings`, вызывает `init_langfuse`, собирает `InMemoryRetriever`, `OpenAICompatLLM`, `AnswerQuestion` и кладёт в `app.state`. При остановке вызывает `shutdown_langfuse()`.
- Регистрирует роутер `answer`.

## Модель данных
Собственной БД нет. Документы лежат в памяти процесса и создаются при старте. Трейсы хранит Langfuse.

## Обработка ошибок

| Ситуация | Поведение | Код |
|---|---|---|
| Пустой или слишком длинный `question` | Pydantic | 422 |
| Нет токена или он недействителен | зависимость `get_user_id` (спека `jwt-auth`) | 401 |
| Ошибка или таймаут модели | исключение не перехватывается, FastAPI отвечает | 500 |
| Ошибка Langfuse при записи атрибутов, чтении `trace_id`, `flush` | перехватывается в `tracing.py`, пишется в лог | ответ не меняется |

Для ошибок модели на этапе 1 отдельного типа исключения нет. Исключение попадает в трейс через `@observe`. Типизированные ошибки (`LLMUnavailable` и другие) и коды `502` и `503` вводятся на этапе 2.

SDK Langfuse отправляет данные в фоне и не блокирует запрос, поэтому недоступность Langfuse не замедляет ответ.

## Конфигурация и безопасность
- Ключи Langfuse хранятся как `SecretStr` и в логи не попадают.
- `.env` читается через `pydantic-settings`. Так как `pydantic-settings` не копирует значения в `os.environ`, клиент Langfuse создаётся явно из `Settings`, а не через `get_client()` на переменных окружения.
- В трейс на этапе 1 пишутся вход и выход без маскирования. Это принятое ограничение до этапа 3.

## Стратегия тестирования

| Уровень | Что проверяем | Инструменты |
|---|---|---|
| Unit: `prompts` | Разные сообщения для пустого и непустого контекста, вопрос только в роли `user` | pytest |
| Unit: `InMemoryRetriever` | Совпадение по ключевым словам, регистр, лимит 3 | pytest |
| Unit: `AnswerQuestion` | С контекстом, без контекста, пробрасывание ошибки модели, `context_found` | заглушки портов, без сети |
| Unit: `tracing` | Сбой Langfuse не приводит к исключению | monkeypatch |
| API: `/v1/answer` | `200`, `422` (пустой и длинный вопрос), `400` (заголовок), формат ответа | TestClient с подменой зависимостей |

В тестах трейсинг выключен (`LANGFUSE_TRACING_ENABLED=false`), реальные Langfuse и Ollama не нужны.

## Соответствие требованиям

| Требование | Где реализовано |
|---|---|
| 1. Приём вопроса | `schemas.py`, `dependencies.py`, `routes/answer.py` |
| 2. Поиск контекста | `AnswerQuestion._retrieve`, `Retriever`, `retriever_memory.py` |
| 3. Ответ с контекстом | `prompts.py`, `llm_openai_compat.py` |
| 4. Ответ без контекста | `prompts.py` |
| 5. Трассировка | `tracing.py`, `AnswerQuestion`, `llm_openai_compat.py`, `main.py` (lifespan) |
| 6. Вызов модели | `llm_openai_compat.py` (таймаут, `max_retries=0`), поведение 500 по умолчанию |
| 7. Конфигурация | `config.py` |
| 8. Структура и тестируемость | порты в `domain/ports.py`, тесты на заглушках |

## Решения, которые нужно подтвердить

1. **`observability/tracing.py` появляется уже на этапе 1.** В `structure.md` и в списке файлов этапа 1 этого модуля нет, а `observability/` отнесён к этапу 3. Но без него `application` пришлось бы импортировать `langfuse` напрямую, что нарушает правило зависимостей. Предлагаю добавить в этап 1 один файл `observability/tracing.py` и обновить `structure.md`. Маскирование в этот же пакет попадёт на этапе 3.
2. **Весь код асинхронный.** Это стоит немного усложнить сейчас, но избавит от переписывания на этапе 5.
3. **`trace_id` может быть `null`.** Если трейсинг отключён или ключи неверны, SDK может не вернуть идентификатор. Тогда поле в ответе будет `null`. Это уточняет пункт 1.1 требований, где `trace_id` описан как строка.
4. **`max_retries=0` у клиента модели.** По умолчанию клиент openai повторяет запрос дважды, что скрыло бы настоящий таймаут и нарушило бы лимит времени. Ретраи вернутся на этапе 2 с понятной политикой.
5. **Проверено при реализации.** Обёртка `langfuse.openai` использует клиент, созданный явно через `Langfuse(...)`, без переменных окружения. Generation вложена в корневой спан и содержит `user_id`, теги, `context_found`, модель и токены (проверено на встроенном в память экспортёре спанов).

## Наблюдения при реализации
- **`user_id` только US-ASCII, до 200 символов.** Langfuse отклоняет остальные значения. Поэтому токен с не-ASCII `sub` отклоняется с `401` (`domain/identity.validate_user_id`, спека `jwt-auth`).
- **Трейсинг отключён или ключей нет:** `trace_id` равен `None`, в ответе `trace_id: null`.
- **Langfuse недоступен:** запрос не блокируется (порядка 10 мс), исключений нет. `flush()` при остановке сервиса блокируется примерно на 3 секунды (повторы отправки) и пишет ошибки в лог.
- **Тесты** выключают трейсинг через `tests/conftest.py` (`LANGFUSE_TRACING_ENABLED=false`).
