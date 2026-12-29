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
