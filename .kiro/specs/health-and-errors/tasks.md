# План реализации: health-and-errors (этап 2)

Каждая задача опирается на предыдущие. Ссылки вида "Треб. N.M" указывают на критерии в `requirements.md`. Звёздочка (`*`) отмечает задачи с тестами.

- [x] 1. Доменный слой
  - [x] 1.1 `domain/errors.py`: `LLMError` с атрибутом `reason` и `__str__` вида `"<ИмяКласса>: <reason>"`, подклассы `LLMUnavailable` и `LLMBadResponse`
    - _Треб. 3, 4, 7.1, 8.1_
  - [x] 1.2 `domain/models.py`: добавить `Readiness(ready, reason)`; `domain/ports.py`: добавить порт `ReadinessCheck.check()`
    - _Треб. 2.1, 8.1_
  - [x]* 1.3 Тесты `tests/domain/test_errors.py`: `__str__` содержит имя класса и `reason`, оба подкласса наследуют `LLMError`, `reason` доступен как атрибут
    - _Треб. 7.1, 8.1_

- [x] 2. Преобразование ошибок модели в адаптере
  - [x] 2.1 `adapters/llm_openai_compat.py`: обернуть вызов в `try/except` по таблице из дизайна (порядок: `APITimeoutError`, `APIConnectionError`, `NotFoundError`, `APIStatusError` с `>= 500`, прочие `APIStatusError`, `APIResponseValidationError`); все ошибки через `raise ... from exc`
    - _Треб. 3.1, 3.2, 3.3, 3.4, 4.3, 8.2_
  - [x] 2.2 Там же: после ответа проверять пустой `choices` (`no_choices`) и пустой или пробельный текст (`empty_completion`)
    - _Треб. 4.1, 4.2_
  - [x]* 2.3 Обновить `tests/adapters/test_llm_openai_compat.py`: ошибка 500 теперь `LLMUnavailable`, таймаут тоже
    - _Треб. 3.2, 3.3_
  - [x]* 2.4 Добавить тесты на подменённом транспорте: ошибка соединения, 404, 400, 429, пустой `choices`, пустой текст, текст из пробелов; у каждого проверить тип ошибки, `reason` и наличие исходного исключения в `__cause__`
    - _Треб. 3.1, 3.4, 4.1, 4.2, 4.3_
  - [x]* 2.5 Выяснить, какое исключение даёт `openai` на не-JSON теле ответа, и добавить для него тест. Если это не `APIResponseValidationError`, дополнить таблицу в `design.md` и ветку `except`
    - _Треб. 4.2_

- [x] 3. Проверка готовности
  - [x] 3.1 `pyproject.toml`: перенести `httpx` из `dev` в основные зависимости; переустановить окружение
    - _Треб. 2.1_
  - [x] 3.2 `adapters/ollama_readiness.py`: `OllamaReadiness(base_url, model, timeout=3.0)`; запрос `GET {base_url}/models`, поиск `MODEL` в `data[].id`, для модели без тега сравнение с `<имя>:latest`; результаты `ready`, `unreachable`, `bad_response`, `model_not_found`
    - _Треб. 2.1, 2.2, 2.3, 2.4, 2.5_
  - [x]* 3.3 Тесты `tests/adapters/test_ollama_readiness.py` на подменённом транспорте: модель найдена; модель без тега находит `:latest`; модели нет в списке; ошибка соединения; таймаут; ответ не 200; тело не JSON; тело без поля `data`
    - _Треб. 2.2, 2.3_

- [x] 4. Единый формат ошибок в API
  - [x] 4.1 `api/errors.py`: `ApiError`, функция `error_body`, функция `register_exception_handlers` с обработчиками `ApiError`, `RequestValidationError`, `StarletteHTTPException`, `LLMUnavailable`, `LLMBadResponse`, `Exception`; для `422` формировать `details` только из имени поля и сообщения; логировать `LLMError` на уровне warning, а необработанные исключения через `logger.exception`
    - _Треб. 3.5, 4.4, 5.1, 5.2, 5.3, 6.1, 6.2, 6.4, 6.5_
  - [x] 4.2 `api/dependencies.py`: `get_user_id` выбрасывает `ApiError(400, "invalid_user_id", ...)` вместо `HTTPException` (позже заменено спекой `jwt-auth`: проверка токена, `401`)
    - _Треб. 6.3, 6.6_
  - [x]* 4.3 Обновить тесты этапа 1 в `tests/api/test_answer_route.py`: для `400` и `422` проверять новое тело (`code`, `message`, `details`), коды ответов оставить прежними
    - _Треб. 6.2, 6.3, 6.6, 8.5_
  - [x]* 4.4 Новые тесты `tests/api/test_errors.py` с `TestClient(app, raise_server_exceptions=False)`:
    - `LLMUnavailable` даёт `503` и `llm_unavailable`;
    - `LLMBadResponse` даёт `502` и `llm_bad_response`;
    - неожиданное исключение даёт `500` и `internal_error`;
    - в телах `502`, `503`, `500` нет адреса Ollama, имени модели и текста исключения;
    - в `details` для `422` нет `input` и значения вопроса;
    - несуществующий путь даёт `404` с `http_error`, `GET /v1/answer` даёт `405`
    - _Треб. 3.5, 4.4, 5.1, 5.2, 6.4, 6.5_

- [x] 5. Эндпоинты health и ready
  - [x] 5.1 `api/routes/health.py`: `GET /health` без зависимостей, `GET /ready` через `ReadinessCheck` (`200` или `503` с `reason`); в `api/dependencies.py` добавить `get_readiness_check`
    - _Треб. 1.1, 1.2, 2.2, 2.3, 2.6_
  - [x] 5.2 `main.py`: создать `OllamaReadiness` в `lifespan` и положить в `app.state.readiness`, вызвать `register_exception_handlers(app)` (уже сделано в задаче 4), подключить роутер `health`; убедиться, что старт сервиса не зависит от доступности Ollama
    - _Треб. 2.1, 5.1, 6.1_
  - [x]* 5.3 Тесты `tests/api/test_health.py` с подменой зависимости: `/health` отдаёт `200` и не вызывает проверку готовности; `/ready` отдаёт `200 ready`, а при `ready=False` отдаёт `503` и `reason`; в теле нет адреса и текстов исключений
    - _Треб. 1.1, 1.2, 2.2, 2.3, 2.6_

- [x] 6. Контрольная точка: автоматические проверки
  - Выполнить `make check`: линтер, форматирование и все тесты (этапа 1 и этапа 2). Исправить замечания.

- [x] 7. Документация и инструменты
  - [x] 7.1 Обновить Postman-коллекцию: добавить запросы `GET /health` и `GET /ready`, в проверки ошибок добавить проверку `error.code` (`validation_error`, `invalid_user_id`; второй код позже заменён проверками `401` в спеке `jwt-auth`); добавить запросы на `404` и `405`
    - _Треб. 6.1, 6.2, 6.3, 6.4_
  - [x] 7.2 Обновить steering: `structure.md` (новые файлы и пометка, что `api` читает состояние через порт `ReadinessCheck`), `product.md` (этап 2 в разделе текущих), `observability.md` (ошибки помечаются на корневом спане, `/health` и `/ready` не трассируются)
    - _Треб. 7.1, 7.2_

- [ ] 8. Проверка вручную с реальными Langfuse и Ollama (запросы к `/v1/answer` требуют токена: `make jwt-keys`, затем `make -s token`)
  - [ ] 8.1 Запустить сервис, вызвать `GET /health` и `GET /ready`: `200`, `ready`. В Langfuse новых трейсов от этих запросов нет
    - _Треб. 1.1, 2.2, 7.2_
  - [ ] 8.2 Указать в `MODEL` имя без тега (например, `qwen2.5-coder`) и проверить, что `/ready` считает модель найденной (`:latest` у Ollama). Затем указать несуществующую модель: `/ready` отдаёт `503`, `reason=model_not_found`, а `POST /v1/answer` отдаёт `503` и `llm_unavailable`
    - _Треб. 2.3, 3.4_
  - [ ] 8.3 Остановить Ollama: `/ready` отдаёт `503` и `unreachable`, `POST /v1/answer` отдаёт `503`. Тело не содержит адреса и текстов исключений
    - _Треб. 2.3, 3.1, 3.5, 5.2_
  - [ ] 8.4 Установить `LLM_TIMEOUT_SECONDS=1` и отправить запрос на «холодную» модель: `503`, в трейсе Langfuse корневой спан с уровнем ERROR и сообщением `LLMUnavailable: timeout`
    - _Треб. 3.2, 7.1_
  - [ ] 8.5 Отправить пустой вопрос, запрос без токена, неизвестный путь: во всех случаях тело в формате `{"error": {...}}` (без токена ожидается `401` и `missing_token`)
    - _Треб. 6.1, 6.2, 6.3, 6.4_

## Примечания
- Задачи 1–5 не требуют работающих Langfuse и Ollama, все проверки идут на подменённом транспорте и заглушках.
- Задача 2.5 может изменить дизайн: если `openai` ведёт себя на битом ответе иначе, чем ожидалось, правим таблицу и ветки `except`, остальные задачи не меняются.
- Задача 8.2 проверяет допущение о `:latest`. Если Ollama ведёт себя иначе, правится только `ollama_readiness.py`.
- Задачи 8.1–8.5 требуют запущенного Langfuse и Ollama. Для 8.4 `LLM_TIMEOUT_SECONDS=1` задаётся временно.
