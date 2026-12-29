# Структура проекта

## Правило зависимостей
`api → application → domain ← adapters`

- `domain` не импортирует FastAPI, openai, langfuse и другие библиотеки инфраструктуры.
- `application` зависит от портов из `domain`. К Langfuse он обращается только через `observability/tracing.py` и не импортирует `langfuse` напрямую.
- `adapters` реализуют порты.
- `api` занимается только HTTP: валидация, заголовки, коды ответа.
- Зависимости собираются в `dependencies.py` и `main.py`.

## Раскладка этапа 1
```
answers-ai/
├── .kiro/steering/
├── src/answers_ai/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   ├── routes/answer.py
│   │   ├── schemas.py
│   │   └── dependencies.py
│   ├── application/
│   │   └── answer_question.py
│   ├── domain/
│   │   ├── models.py
│   │   ├── ports.py
│   │   └── prompts.py
│   ├── adapters/
│   │   ├── llm_openai_compat.py
│   │   └── retriever_memory.py
│   └── observability/
│       └── tracing.py
├── tests/
│   ├── domain/
│   ├── adapters/
│   ├── application/
│   ├── observability/
│   └── api/
├── .env.example
├── .gitignore
└── pyproject.toml
```

## Порты (domain/ports.py)
- `Retriever.search(question) -> list[Document]`
- `LLMClient.complete(messages) -> Completion`

## Соглашения
- Один use case в одном модуле.
- Тесты зеркалят структуру `src/`.
- Use case тестируется на заглушках портов, без сети.
