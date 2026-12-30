# План реализации: faq-answer-service (этап 1)

Каждая задача опирается на предыдущие. Ссылки вида "Треб. N.M" указывают на критерии в `requirements.md`.

- [x] 1. Подготовить документацию и каркас проекта
  - [x] 1.1 Обновить `.kiro/steering/structure.md`: добавить `observability/tracing.py` в раскладку этапа 1 и уточнить, что `application` обращается к Langfuse только через этот модуль
    - _Треб. 8.1, 8.2_
  - [x] 1.2 Создать `pyproject.toml` (Python 3.12, зависимости: fastapi, uvicorn, pydantic, pydantic-settings, openai, langfuse>=3; dev: pytest, pytest-asyncio, httpx, ruff), `.gitignore` (включая `.env`), `.env.example` с именами переменных без значений
    - _Треб. 7.1_
  - [x] 1.3 Создать пустые пакеты `src/answers_ai/{api,api/routes,application,domain,adapters,observability}` с `__init__.py` и каталоги `tests/{application,api,domain,adapters,observability}`
  - [x] 1.4 Заполнить раздел "Команды" в `tech.md` (запуск, тесты, линтер)

- [x] 2. Реализовать доменный слой
  - [x] 2.1 `domain/models.py`: `Document`, `Message`, `Completion`, `Answer`
    - _Треб. 8.2_
  - [x] 2.2 `domain/ports.py`: асинхронные `Retriever.search` и `LLMClient.complete` как `Protocol`
    - _Треб. 8.1_
  - [x] 2.3 `domain/prompts.py`: `build_messages` с двумя вариантами промпта (с контекстом и без), вопрос только в роли `user`
    - _Треб. 3.1, 3.2, 4.1, 4.2, 4.3_
  - [x]* 2.4 Тесты `tests/domain/test_prompts.py`: разные system-сообщения для пустого и непустого контекста, вопрос не попадает в system, контекст попадает в system
    - _Треб. 3.2, 4.1_
  - [x]* 2.5 Проверка границы слоя: тест или проверка, что модули `domain` не импортируют `fastapi`, `openai`, `langfuse`
    - _Треб. 8.2_

- [x] 3. Реализовать конфигурацию
  - [x] 3.1 `config.py`: `Settings` с `langfuse_host`, `langfuse_public_key` и `langfuse_secret_key` (`SecretStr`), `ollama_url`, `model`, `llm_timeout_seconds` (по умолчанию 30); чтение из окружения и `.env`
    - _Треб. 7.1, 7.3, 6.1_
  - [x]* 3.2 Тесты `tests/test_config.py`: чтение значений, ошибка при отсутствии обязательного поля, секреты не попадают в `repr`
    - _Треб. 7.2, 7.3_

- [x] 4. Реализовать адаптеры
  - [x] 4.1 `adapters/retriever_memory.py`: `InMemoryRetriever` с поиском по ключевым словам без учёта регистра, лимит 3 документа, начальный набор из 3 документов (возврат, доставка, оплата)
    - _Треб. 2.1, 2.2, 2.3_
  - [x]* 4.2 Тесты `tests/adapters/test_retriever_memory.py`: совпадение, регистр, отсутствие совпадений, лимит 3
    - _Треб. 2.2, 2.3_
  - [x] 4.3 `adapters/llm_openai_compat.py`: `OpenAICompatLLM` на `AsyncOpenAI` из `langfuse.openai`, `temperature=0.2`, `timeout` из настроек, `max_retries=0`, `api_key="ollama"`; возвращает `Completion`
    - _Треб. 3.3, 5.3, 6.1, 6.2_
  - [x]* 4.4 Тест `tests/adapters/test_llm_openai_compat.py` с подменой HTTP-клиента: параметры запроса (`temperature`, `model`, роли сообщений), ошибка пробрасывается наружу
    - _Треб. 3.3, 6.2_

- [x] 5. Реализовать модуль трассировки
  - [x] 5.1 `observability/tracing.py`: `init_langfuse(settings)`, декораторы `traced_root` и `traced_span`, `set_trace_attributes`, `current_trace_id`, `shutdown_langfuse`; все обращения к SDK, кроме декораторов, обёрнуты в `try/except` с логированием
    - _Треб. 5.1, 5.2, 5.5, 5.6, 5.7_
  - [x] 5.2 Проверить гипотезу из дизайна: обёртка `langfuse.openai` использует клиент, созданный явно через `Langfuse(...)`. Если нет, записывать значения в окружение перед инициализацией, и зафиксировать решение в `design.md`
    - _Треб. 5.3_
  - [x]* 5.3 Тесты `tests/observability/test_tracing.py`: сбой SDK в `set_trace_attributes`, `current_trace_id` и `shutdown_langfuse` не вызывает исключений
    - _Треб. 5.6, 5.7_

- [x] 6. Реализовать use case
  - [x] 6.1 `application/answer_question.py`: `AnswerQuestion.execute` с корневым трейсом, спаном `retrieve`, выбором промпта, вызовом модели, записью `context_found` и возвратом `Answer` с `trace_id`
    - _Треб. 2.1, 2.2, 2.3, 3.1, 4.1, 5.1, 5.2, 5.4, 5.5_
  - [x]* 6.2 Тесты `tests/application/test_answer_question.py` на заглушках портов: с контекстом, без контекста (модель всё равно вызывается), `context_found` в результате, ошибка модели пробрасывается
    - _Треб. 2.3, 4.1, 5.4, 6.2, 8.3_

- [x] 7. Реализовать API
  - [x] 7.1 `api/schemas.py`: `AnswerRequest` (`strip`, длина 1-1000), `AnswerResponse` (`answer`, `trace_id: str | None`)
    - _Треб. 1.1, 1.2, 1.3_
  - [x] 7.2 `api/dependencies.py`: `get_user_id` (отсутствует, пуст или длиннее 128 символов даёт `400`), `get_answer_question` (позже заменено спекой `jwt-auth`: токен вместо заголовка `X-User-Id`, `401`)
    - _Треб. 1.4, 1.5_
  - [x] 7.3 `api/routes/answer.py`: `POST /v1/answer`
    - _Треб. 1.1_
  - [x] 7.4 `main.py`: `lifespan` собирает зависимости и кладёт в `app.state`, вызывает `shutdown_langfuse` при остановке, подключает роутер
    - _Треб. 5.7, 7.2_
  - [x]* 7.5 Тесты `tests/api/test_answer_route.py` с подменой зависимостей: `200` и формат ответа, `422` для пустого и длинного вопроса, `400` для отсутствующего и слишком длинного `X-User-Id` (позже заменено проверками токена в `tests/api/test_auth.py`), `trace_id` из use case попадает в ответ
    - _Треб. 1.1, 1.2, 1.3, 1.4, 1.5_

- [x] 8. Контрольная точка: автоматические проверки
  - Запустить `ruff` и весь набор тестов, исправить замечания. Трейсинг в тестах выключен (`LANGFUSE_TRACING_ENABLED=false`).

- [ ] 9. Проверка вручную с реальными Langfuse и Ollama (запросы к `/v1/answer` требуют токена: `make jwt-keys`, затем `make -s token`)
  - [ ] 9.1 Запустить сервис с настоящими ключами и моделью, отправить запрос с известным вопросом (например, про доставку): ответ опирается на контекст, в Langfuse виден трейс с `user_id`, тегами, спаном `retrieve`, generation с токенами и `context_found=true`
    - _Треб. 3.1, 5.1, 5.2, 5.3, 5.4_
  - [ ] 9.2 Отправить вопрос без совпадений: модель вызвана, ответ не выдумывает факты о компании, `context_found=false`
    - _Треб. 4.1, 4.2, 5.4_
  - [ ] 9.3 Остановить Langfuse и повторить запрос: ответ приходит, в логе есть ошибка трейсинга
    - _Треб. 5.6_
  - [ ] 9.4 Остановить Ollama и повторить запрос: возвращается `503` с кодом `llm_unavailable` (после этапа 2; первоначально ожидался `500`)
    - _Треб. 6.2_
  - [ ] 9.5 Остановить сервис и убедиться, что последние трейсы дошли до Langfuse
    - _Треб. 5.7_

## Примечания
- Задачи со звёздочкой (`*`) это тесты. Их можно пропустить ради быстрого MVP, но я рекомендую выполнять вместе с кодом.
- Порядок: домен и конфигурация не зависят от внешних систем, поэтому их можно проверять без Langfuse и Ollama. Реальные системы нужны только для задачи 5.2 и контрольной проверки в задаче 9.
- Задача 5.2 может изменить дизайн. Если гипотеза не подтвердится, правим `design.md` и `tracing.py`, а остальные задачи остаются прежними.
