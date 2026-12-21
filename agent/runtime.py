"""Shared helpers for calling sub-agents with a hard timeout."""

import asyncio
import logging
from typing import Any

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
    limit = timeout if timeout is not None else agent_timeout_seconds
    try:
        return await asyncio.wait_for(agent.ainvoke(payload), timeout=limit)
    except asyncio.TimeoutError:
        logger.error("Agent %s timed out after %gs", agent_name, limit)
        raise TimeoutError(
            f"{agent_name} timed out after {limit:g} seconds"
        ) from None
