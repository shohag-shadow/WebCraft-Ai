"""Per-agent output and execution budgets."""

from dataclasses import dataclass
from typing import Any

from langchain.agents.middleware import AgentMiddleware


@dataclass(frozen=True)
class AgentLimits:
    max_output_tokens: int
    timeout_seconds: float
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
    "shared_components_agent": AgentLimits(5_000, 300),
    "shared_qa_agent": AgentLimits(2_000, 210),
    "website_generator_agent": AgentLimits(16_000, 300, 300),
    "qa_agent": AgentLimits(3_000, 300),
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

    def _limited_request(self, request: Any) -> Any:
        model_timeout = (
            self._limits.model_timeout_seconds
            if self._limits.model_timeout_seconds is not None
            else self._limits.timeout_seconds
        )
        return request.override(
            model=request.model.bind(
                max_tokens=self._limits.max_output_tokens,
                timeout=model_timeout,
            )
        )

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        return handler(self._limited_request(request))

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        return await handler(self._limited_request(request))
