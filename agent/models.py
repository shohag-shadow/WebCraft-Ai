import itertools
import logging
from threading import Lock

from langchain.agents.middleware import AgentMiddleware
from langchain.chat_models import init_chat_model
from settings import (
    ModelConfig,
    api_keys_list,
    chat_model_settings,
    fallback_1_settings,
    fallback_2_settings,
    better_model_settings,
)


logger = logging.getLogger(__name__)


def build_chat_model(cfg: ModelConfig, api_key: str | None = None):
    logger.info(
        "Building chat model: provider=%s model=%s temperature=%s max_retries=%s "
        "timeout=%ss base_url=%s",
        cfg.MODEL_PROVIDER,
        cfg.MODEL_NAME,
        cfg.TEMPERATURE,
        cfg.MAX_RETRIES,
        cfg.TIMEOUT_SECONDS,
        cfg.BASE_URL or "default",
    )
    kwargs = {
        "model": cfg.MODEL_NAME,
        "model_provider": cfg.MODEL_PROVIDER,
        "api_key": api_key or cfg.API_KEY,
        "temperature": cfg.TEMPERATURE,
        "max_retries": cfg.MAX_RETRIES,
        "timeout": cfg.TIMEOUT_SECONDS,
    }
    if cfg.BASE_URL:
        kwargs["base_url"] = cfg.BASE_URL
    if cfg.REASONING_EFFORT:
        kwargs["reasoning_effort"] = cfg.REASONING_EFFORT
    return init_chat_model(**kwargs)


class ApiKeyRotationMiddleware(AgentMiddleware):
    """Use the next API key from API_KEYS_LIST for each model request.

    Does nothing when API_KEYS_LIST is not set.
    """

    def __init__(self, cfg: ModelConfig) -> None:
        super().__init__()
        self._default_cfg = cfg
        self._keys = list(api_keys_list)
        self._counter = itertools.count()
        self._lock = Lock()
        self._models: dict[tuple[int, str], object] = {}

    def _cfg_for(self, model) -> ModelConfig:
        for known_model, known_cfg in _KNOWN_MODELS:
            if model is known_model:
                return known_cfg
        return self._default_cfg

    def _next_model(self, model):
        cfg = self._cfg_for(model)
        with self._lock:
            index = next(self._counter) % len(self._keys)
        key = self._keys[index]
        cache_key = (id(cfg), key)
        rotated = self._models.get(cache_key)
        if rotated is None:
            rotated = build_chat_model(cfg, api_key=key)
            self._models[cache_key] = rotated
        logger.info(
            "Using API key #%d for model %s", index + 1, cfg.MODEL_NAME
        )
        return rotated

    def wrap_model_call(self, request, handler):
        if not self._keys:
            return handler(request)
        return handler(request.override(model=self._next_model(request.model)))

    async def awrap_model_call(self, request, handler):
        if not self._keys:
            return await handler(request)
        return await handler(
            request.override(model=self._next_model(request.model))
        )


main_model = build_chat_model(chat_model_settings)
fallback_1 = build_chat_model(fallback_1_settings)
fallback_2 = build_chat_model(fallback_2_settings)
better_model = build_chat_model(better_model_settings)

# Map model objects to their config so rotation also covers fallback models.
_KNOWN_MODELS = (
    (main_model, chat_model_settings),
    (fallback_1, fallback_1_settings),
    (fallback_2, fallback_2_settings),
    (better_model, better_model_settings),
)

main_api_key_middleware = ApiKeyRotationMiddleware(chat_model_settings)
better_api_key_middleware = ApiKeyRotationMiddleware(better_model_settings)

