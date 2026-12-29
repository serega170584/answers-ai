import os

# Тесты не должны ходить в реальный Langfuse. Переменная читается SDK при создании клиента,
# поэтому задаётся до импорта langfuse в тестируемых модулях.
os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
