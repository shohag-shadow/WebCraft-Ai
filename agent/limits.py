"""Per-agent output and execution budgets."""

from dataclasses import dataclass
from threading import Lock
from typing import Any

from langchain.agents.middleware import AgentMiddleware


@dataclass(frozen=True)
class AgentLimits:
    max_output_tokens: int
    timeout_seconds: float | None
    model_timeout_seconds: float | None = None


AGENT_LIMITS: dict[str, AgentLimits] = {
    "manager": AgentLimits(12_000, 300),
    "niche_analyser_agent": AgentLimits(1_500, 210),
    "audience_analyser_agent": AgentLimits(2_500, 210),
    "competitor_analyser_agent": AgentLimits(2_500, 210),
    "seo_analyser_agent": AgentLimits(2_500, 210),
    "brand_guideline_agent": AgentLimits(3_500, 300),
    "wireframe_agent": AgentLimits(8_000, 300),
    "design_system_agent": AgentLimits(1_500, 210),
    "content_agent": AgentLimits(4_000, 300),
    "shared_components_agent": AgentLimits(5_000, None, 300),
    "shared_qa_agent": AgentLimits(2_000, None, 300),
    "website_generator_agent": AgentLimits(16_000, None, 300),
    "qa_agent": AgentLimits(3_000, None, 300),
    "website_editor_agent": AgentLimits(6_000, 600),
    "website_editor_qa_agent": AgentLimits(2_000, 210),
}


def get_agent_limits(agent_name: str) -> AgentLimits | None:
    """Resolve static or per-page/per-attempt agent names to their shared budget."""
    if agent_name in AGENT_LIMITS:
        return AGENT_LIMITS[agent_name]
    for prefix, limits in AGENT_LIMITS.items():
        if agent_name.startswith(f"{prefix}["):
            return limits
    return None


class AgentLimitsMiddleware(AgentMiddleware):
    """Apply one agent's output-token cap and full-timeout model requests."""

    def __init__(self, agent_name: str) -> None:
        super().__init__()
        limits = get_agent_limits(agent_name)
        if limits is None:
            raise ValueError(f"No limits configured for agent {agent_name!r}")
        self._limits = limits
        self._models: dict[int, Any] = {}
        self._lock = Lock()

    def _with_model_timeout(self, model: Any, timeout: float) -> Any:
        """Rebuild an OpenAI-style chat model with a real client timeout.

        ``bind(timeout=...)`` only adds a request body field. The HTTP client
        keeps the timeout from model construction. Rebuild the clients here so
        the per-agent timeout applies to the actual request.
        """
        if not hasattr(model, "request_timeout"):
            return model
        key = id(model)
        with self._lock:
            cached = self._models.get(key)
        if cached is not None:
            return cached
        update: dict[str, Any] = {
            "request_timeout": timeout,
            "max_retries": 0,
            "client": None,
            "async_client": None,
            "root_client": None,
            "root_async_client": None,
            "http_client": None,
            "http_async_client": None,
        }
        if hasattr(model, "stream_chunk_timeout"):
            update["stream_chunk_timeout"] = timeout
        rebuilt = model.model_copy(update=update)
        validate = getattr(rebuilt, "validate_environment", None)
        if callable(validate):
            rebuilt = validate()
        with self._lock:
            self._models[key] = rebuilt
        return rebuilt

    def _limited_request(self, request: Any) -> Any:
        model_timeout = (
            self._limits.model_timeout_seconds
            if self._limits.model_timeout_seconds is not None
            else self._limits.timeout_seconds
        )
        model = request.model
        if hasattr(model, "request_timeout") and model_timeout is not None:
            model = self._with_model_timeout(model, model_timeout)
            model = model.bind(max_tokens=self._limits.max_output_tokens)
        elif model_timeout is not None:
            model = model.bind(
                max_tokens=self._limits.max_output_tokens,
                timeout=model_timeout,
            )
        else:
            model = model.bind(max_tokens=self._limits.max_output_tokens)
        return request.override(model=model)

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        return handler(self._limited_request(request))

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        return await handler(self._limited_request(request))
