"""Shared helpers for calling sub-agents with a hard timeout."""

import asyncio
import logging
from typing import Any

from agent.limits import get_agent_limits
from settings import agent_timeout_seconds

logger = logging.getLogger(__name__)


async def run_agent_call(
    agent: Any,
    payload: dict[str, Any],
    *,
    agent_name: str,
    timeout: float | None = None,
) -> Any:
    """Invoke one agent and fail with TimeoutError after the configured limit."""
    agent_limits = get_agent_limits(agent_name)
    limit = timeout
    if limit is None and agent_limits is not None:
        limit = agent_limits.timeout_seconds
    elif limit is None:
        limit = agent_timeout_seconds
    if limit is None:
        return await agent.ainvoke(payload)
    try:
        return await asyncio.wait_for(agent.ainvoke(payload), timeout=limit)
    except asyncio.TimeoutError:
        logger.error("Agent %s timed out after %gs", agent_name, limit)
        raise TimeoutError(
            f"{agent_name} timed out after {limit:g} seconds"
        ) from None
