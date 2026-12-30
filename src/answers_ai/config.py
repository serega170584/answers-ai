from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", protected_namespaces=())

    langfuse_host: str
    langfuse_public_key: SecretStr
    langfuse_secret_key: SecretStr
    ollama_url: str
    model: str
    llm_timeout_seconds: float = 30.0


class JwtSettings(BaseSettings):
    """Настройки проверки и выпуска JWT.

    Отдельный класс: скрипт выпуска токена не должен требовать ключи Langfuse и Ollama.
    Путь к ключу относительный и считается от каталога запуска.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    jwt_public_key_path: Path = Path(".keys/jwt_public.pem")
    jwt_issuer: str = "answers-ai-dev"
    jwt_audience: str = "answers-ai"
