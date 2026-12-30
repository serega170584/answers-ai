.DEFAULT_GOAL := help

PYTHON ?= python3.12
VENV := .venv
BIN := $(VENV)/bin
PORT ?= 8000
LANGFUSE_DIR := infra/langfuse
COMPOSE := docker compose --project-directory $(LANGFUSE_DIR)
KEYS_DIR := .keys
SUB ?= dev-user
TTL ?= 3600

.PHONY: help install run test lint format check jwt-keys token \
	langfuse-up langfuse-down langfuse-stop langfuse-ps langfuse-logs

help: ## Показать список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## Создать .venv и установить зависимости
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -e ".[dev]"

run: ## Запустить сервис с автоперезагрузкой (PORT=8000)
	$(BIN)/uvicorn answers_ai.main:app --reload --port $(PORT)

test: ## Запустить тесты
	$(BIN)/pytest

lint: ## Проверить код линтером
	$(BIN)/ruff check .

format: ## Отформатировать код
	$(BIN)/ruff format .

check: ## Линтер, проверка форматирования и тесты
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .
	$(BIN)/pytest

jwt-keys: ## Создать пару ключей RS256 в .keys/ (существующие не перезаписывает)
	@test ! -e $(KEYS_DIR)/jwt_private.pem || { echo "Ключи уже есть в $(KEYS_DIR)/. Удалите их вручную, если нужны новые."; exit 1; }
	@mkdir -p $(KEYS_DIR)
	@umask 077 && openssl genrsa -out $(KEYS_DIR)/jwt_private.pem 2048
	@openssl rsa -in $(KEYS_DIR)/jwt_private.pem -pubout -out $(KEYS_DIR)/jwt_public.pem
	@chmod 600 $(KEYS_DIR)/jwt_private.pem
	@echo "Готово: $(KEYS_DIR)/jwt_private.pem (приватный, не коммитить) и $(KEYS_DIR)/jwt_public.pem"

token: ## Выпустить JWT для разработки (SUB=dev-user TTL=3600), только токен в вывод
	@$(BIN)/python scripts/issue_token.py --sub "$(SUB)" --ttl "$(TTL)"

langfuse-up: ## Запустить стек Langfuse в фоне
	$(COMPOSE) up -d

langfuse-stop: ## Остановить Langfuse, контейнеры и данные сохраняются
	$(COMPOSE) stop

langfuse-down: ## Удалить контейнеры Langfuse, данные в томах сохраняются
	$(COMPOSE) down

langfuse-ps: ## Показать статус контейнеров Langfuse
	$(COMPOSE) ps

langfuse-logs: ## Показать логи Langfuse (SERVICE=langfuse-web, по умолчанию все)
	$(COMPOSE) logs -f --tail 100 $(SERVICE)
