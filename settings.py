import json
import os
import re
from typing import Literal, Optional
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

ReasoningLevel = Literal["minimal", "low", "medium", "high", "xhigh", "max"]


def _env_positive_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_list(name: str) -> list[str]:
    raw = os.getenv(name, "")
    if not raw.strip():
        return []
    return [item for item in re.split(r"[\s,]+", raw.strip()) if item]


AGENT_TIMEOUT_SECONDS = _env_positive_float("AGENT_TIMEOUT_SECONDS", 180.0)
WORKFLOW_TIMEOUT_SECONDS = _env_positive_float("WORKFLOW_TIMEOUT_SECONDS", 1800.0)
# Provider-level timeouts are additionally bounded by each agent's model-call limit.
MODEL_TIMEOUT_SECONDS = _env_positive_float("MODEL_TIMEOUT_SECONDS", 60.0)


class DatabaseSettings(BaseModel):
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/helpflow_db"
    )


class AuthSettings(BaseModel):
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "This is a secreat")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 30))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 30))


class ModelConfig(BaseModel):
    MODEL_NAME: str
    MODEL_PROVIDER: str
    BASE_URL: Optional[str] = None
    API_KEY: str = "none"
    TEMPERATURE: Optional[float] = 0.0
    REASONING_EFFORT: Optional[ReasoningLevel] = None
    MAX_RETRIES: int = 1
    TIMEOUT_SECONDS: float = MODEL_TIMEOUT_SECONDS


class ChatModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("MODEL_NAME", "gpt-6.2-sol")
    MODEL_PROVIDER: str = os.getenv("MODEL_PROVIDER", "openai")
    BASE_URL: Optional[str] = os.getenv("BASE_URL")
    API_KEY: str = os.getenv("API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("REASONING_EFFORT", "low")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", 1))
    TIMEOUT_SECONDS: float = _env_positive_float("MODEL_TIMEOUT_SECONDS", MODEL_TIMEOUT_SECONDS)


class Fallback1ModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("FALLBACK_1_MODEL_NAME", "gpt-5.4-mini")
    MODEL_PROVIDER: str = os.getenv("FALLBACK_1_MODEL_PROVIDER", "openai")
    BASE_URL: Optional[str] = os.getenv("FALLBACK_1_BASE_URL")
    API_KEY: str = os.getenv("FALLBACK_1_API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("FALLBACK_1_TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("FALLBACK_1_REASONING_EFFORT")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("FALLBACK_1_MAX_RETRIES", 1))
    TIMEOUT_SECONDS: float = _env_positive_float("FALLBACK_1_TIMEOUT_SECONDS", MODEL_TIMEOUT_SECONDS)


class Fallback2ModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("FALLBACK_2_MODEL_NAME", "claude-sonnet-4-6")
    MODEL_PROVIDER: str = os.getenv("FALLBACK_2_MODEL_PROVIDER", "anthropic")
    BASE_URL: Optional[str] = os.getenv("FALLBACK_2_BASE_URL")
    API_KEY: str = os.getenv("FALLBACK_2_API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("FALLBACK_2_TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("FALLBACK_2_REASONING_EFFORT")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("FALLBACK_2_MAX_RETRIES", 1))
    TIMEOUT_SECONDS: float = _env_positive_float("FALLBACK_2_TIMEOUT_SECONDS", MODEL_TIMEOUT_SECONDS)

class BetterModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("BETTER_MODEL_NAME", "")
    MODEL_PROVIDER: str = os.getenv("BETTER_MODEL_PROVIDER", "openai")
    BASE_URL: Optional[str] = os.getenv("BETTER_MODEL_BASE_URL")
    API_KEY: str = os.getenv("BETTER_MODEL_API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("BETTER_MODEL_TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("BETTER_MODEL_REASONING_EFFORT")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("BETTER_MODEL_MAX_RETRIES", 1))
    TIMEOUT_SECONDS: float = _env_positive_float("BETTER_MODEL_TIMEOUT_SECONDS", MODEL_TIMEOUT_SECONDS)


class CelerySettings(BaseModel):
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv(
        "CELERY_RESULT_BACKEND", "redis://localhost:6379/1"
    )
    WORKFLOW_REDIS_URL: str = os.getenv(
        "WORKFLOW_REDIS_URL",
        os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
    )
    MAX_RETRIES: int = int(os.getenv("CELERY_MAX_RETRIES", 3))
    DEAD_LETTER_QUEUE: str = os.getenv("CELERY_DEAD_LETTER_QUEUE", "workflow_dlq")


def build_checkpointer_url(database_url: str) -> str:
    """Convert the SQLAlchemy URL into a plain libpq URL for the Postgres checkpointer."""
    return database_url.replace("+psycopg", "").replace("+psycopg2", "")

database_settings = DatabaseSettings()
checkpointer_url = build_checkpointer_url(database_settings.DATABASE_URL)
auth_settings = AuthSettings()
chat_model_settings = ChatModelSettings()
fallback_1_settings = Fallback1ModelSettings()
fallback_2_settings = Fallback2ModelSettings()
better_model_settings = BetterModelSettings()
celery_settings = CelerySettings()
agent_timeout_seconds = AGENT_TIMEOUT_SECONDS
api_keys_list = _env_list("API_KEYS_LIST")
