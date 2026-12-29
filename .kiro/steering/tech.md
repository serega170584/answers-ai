# Технологии

## Стек этапа 1
- Python 3.12
- FastAPI, Uvicorn
- Pydantic v2, pydantic-settings
- Пакет `openai` как клиент к Ollama (OpenAI-совместимый API)
- Langfuse Python SDK 5.x (`@observe`, `propagate_attributes`, `langfuse.openai`)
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

В репозитории лежит `.env.example` без значений, `.env` в `.gitignore`.

## Правила
- Конфигурация только из переменных окружения через pydantic-settings.
- Секреты и ключи не пишутся в код и логи.
- У вызова модели есть таймаут.
- Новые зависимости добавляются, только если без них нельзя.
- Код и идентификаторы на английском, документация на русском.

## Команды
Выполняются из корня `answers-ai/`. Окружение: `python3.12`, `venv` в `.venv/`.

- Установка: `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"`
- Запуск: `.venv/bin/uvicorn answers_ai.main:app --reload --port 8000`
- Тесты: `.venv/bin/pytest` (трейсинг выключается в `tests/conftest.py`)
- Линтер: `.venv/bin/ruff check .`
- Форматирование: `.venv/bin/ruff format .`
