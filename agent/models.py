
from langchain.chat_models import init_chat_model
from settings import (
    ModelConfig,
    chat_model_settings,
    fallback_1_settings,
    fallback_2_settings,
)


def build_chat_model(cfg: ModelConfig):
    kwargs = {
        "model": cfg.MODEL_NAME,
        "model_provider": cfg.MODEL_PROVIDER,
        "api_key": cfg.API_KEY,
        "temperature": cfg.TEMPERATURE,
        "max_retries": cfg.MAX_RETRIES,
    }
    if cfg.BASE_URL:
        kwargs["base_url"] = cfg.BASE_URL
    if cfg.REASONING_EFFORT:
        kwargs["reasoning_effort"] = cfg.REASONING_EFFORT
    return init_chat_model(**kwargs)


main_model = build_chat_model(chat_model_settings)
fallback_1 = build_chat_model(fallback_1_settings)
fallback_2 = build_chat_model(fallback_2_settings)

