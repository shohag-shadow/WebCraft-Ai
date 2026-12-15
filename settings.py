import json
import os
from typing import Literal, Optional
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

ReasoningLevel = Literal["minimal", "low", "medium", "high", "xhigh", "max"]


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


class ChatModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("MODEL_NAME", "gpt-6.2-sol")
    MODEL_PROVIDER: str = os.getenv("MODEL_PROVIDER", "openai")
    BASE_URL: Optional[str] = os.getenv("BASE_URL")
    API_KEY: str = os.getenv("API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("REASONING_EFFORT", "medium")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", 1))


class Fallback1ModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("FALLBACK_1_MODEL_NAME", "gpt-5.4-mini")
    MODEL_PROVIDER: str = os.getenv("FALLBACK_1_MODEL_PROVIDER", "openai")
    BASE_URL: Optional[str] = os.getenv("FALLBACK_1_BASE_URL")
    API_KEY: str = os.getenv("FALLBACK_1_API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("FALLBACK_1_TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("FALLBACK_1_REASONING_EFFORT")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("FALLBACK_1_MAX_RETRIES", 1))


class Fallback2ModelSettings(ModelConfig):
    MODEL_NAME: str = os.getenv("FALLBACK_2_MODEL_NAME", "claude-sonnet-4-6")
    MODEL_PROVIDER: str = os.getenv("FALLBACK_2_MODEL_PROVIDER", "anthropic")
    BASE_URL: Optional[str] = os.getenv("FALLBACK_2_BASE_URL")
    API_KEY: str = os.getenv("FALLBACK_2_API_KEY", "none")
    TEMPERATURE: Optional[float] = float(os.getenv("FALLBACK_2_TEMPERATURE", 0.0))
    REASONING_EFFORT: Optional[ReasoningLevel] = os.getenv("FALLBACK_2_REASONING_EFFORT")  # type: ignore
    MAX_RETRIES: int = int(os.getenv("FALLBACK_2_MAX_RETRIES", 1))


database_settings = DatabaseSettings()
auth_settings = AuthSettings()
chat_model_settings = ChatModelSettings()
fallback_1_settings = Fallback1ModelSettings()
fallback_2_settings = Fallback2ModelSettings()

if __name__ == "__main__":
    all_settings = {
        "database": database_settings.model_dump(),
        "auth": auth_settings.model_dump(),
        "chat_model": chat_model_settings.model_dump(),
        "fallback_1": fallback_1_settings.model_dump(),
        "fallback_2": fallback_2_settings.model_dump(),
    }
    print(json.dumps(all_settings, indent=2))
