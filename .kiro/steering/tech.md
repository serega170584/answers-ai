# Технологии

## Стек
- Python 3.12
- FastAPI, Uvicorn
- Pydantic v2, pydantic-settings
- Пакет `openai` как клиент к Ollama (OpenAI-совместимый API)
- Langfuse Python SDK 5.x (`@observe`, `propagate_attributes`, `langfuse.openai`)
- PyJWT с `cryptography` (проверка JWT, алгоритм RS256)
- pytest, httpx
- ruff
- pyproject.toml

## Внешние системы (запускаются отдельно)
- Langfuse self-hosted, `http://localhost:3000`
- Ollama, `http://localhost:11434/v1`, модель задаётся переменной `MODEL`

Собственной базы данных у сервиса на этапе 1 нет. Знания хранятся в памяти процесса за портом `Retriever`.

## Переменные окружения
- `LANGFUSE_HOST`
- `LANGFUSE_PUBLIC_KEY`
- `LANGFUSE_SECRET_KEY`
- `OLLAMA_URL`
- `MODEL`
- `LLM_TIMEOUT_SECONDS`
- `JWT_PUBLIC_KEY_PATH` (по умолчанию `.keys/jwt_public.pem`)
- `JWT_ISSUER` (по умолчанию `answers-ai-dev`)
- `JWT_AUDIENCE` (по умолчанию `answers-ai`)

В репозитории лежит `.env.example` без значений, `.env` в `.gitignore`.

## Аутентификация
- Клиент передаёт `Authorization: Bearer <JWT>`, пользователь определяется полем `sub`.
- Принимается только RS256, проверка идёт публичным ключом. Приватный ключ сервису не нужен и при загрузке отклоняется.
- Ключи для разработки: `make jwt-keys` создаёт пару в `.keys/` (каталог в `.gitignore`), `make -s token SUB=ivan` выпускает токен.
- Выпуск токена (`scripts/issue_token.py`) только для разработки, в продакшене токены выпускает внешняя сторона.
- Токены и ключи не пишутся в логи, трейсы и ответы.

## Правила
- Конфигурация только из переменных окружения через pydantic-settings.
- Секреты и ключи не пишутся в код и логи.
- У вызова модели есть таймаут.
- Новые зависимости добавляются, только если без них нельзя.
- Код и идентификаторы на английском, документация на русском.

## Команды
Выполняются из корня `answers-ai/`. Окружение: `python3.12`, `venv` в `.venv/`.

Все команды доступны через `make` (`make help` показывает список).

- Установка: `make install`
- Запуск: `make run` (порт 8000, `PORT=9000` меняет порт)
- Тесты: `make test` (трейсинг выключается в `tests/conftest.py`)
- Линтер: `make lint`
- Форматирование: `make format`
- Всё сразу (линтер, формат, тесты): `make check`
- Ключи JWT: `make jwt-keys`
- Токен для разработки: `make -s token SUB=ivan TTL=3600`
- Стек Langfuse: `make langfuse-up`, `langfuse-stop`, `langfuse-down`, `langfuse-ps`, `langfuse-logs`
