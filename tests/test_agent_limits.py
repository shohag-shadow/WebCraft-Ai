import asyncio
import unittest
from dataclasses import dataclass, replace
from typing import Any
from unittest.mock import patch

from agent.limits import (
    AGENT_LIMITS,
    AgentLimits,
    AgentLimitsMiddleware,
    get_agent_limits,
)
from agent.runtime import run_agent_call


@dataclass
class FakeModel:
    bound_kwargs: dict[str, Any]

    def bind(self, **kwargs: Any) -> "FakeModel":
        return replace(self, bound_kwargs={**self.bound_kwargs, **kwargs})


@dataclass
class FakeRequest:
    model: FakeModel

    def override(self, **kwargs: Any) -> "FakeRequest":
        return replace(self, **kwargs)


class AgentLimitsTests(unittest.IsolatedAsyncioTestCase):
    async def test_output_limit_is_applied_to_the_active_request_model(self):
        middleware = AgentLimitsMiddleware("website_generator_agent[home]")
        request = FakeRequest(model=FakeModel(bound_kwargs={}))

        async def handler(limited_request: FakeRequest) -> str:
            self.assertEqual(
                limited_request.model.bound_kwargs["max_tokens"],
                AGENT_LIMITS["website_generator_agent"].max_output_tokens,
            )
            return "generated"

        self.assertEqual(
            await middleware.awrap_model_call(request, handler),
            "generated",
        )

    async def test_model_request_deadline_cancels_a_slow_attempt(self):
        middleware = AgentLimitsMiddleware("niche_analyser_agent")
        middleware._limits = replace(
            AGENT_LIMITS["niche_analyser_agent"],
            model_request_timeout_seconds=0.01,
        )

        async def handler(_request: FakeRequest) -> None:
            await asyncio.sleep(0.1)

        with self.assertRaises(TimeoutError):
            await middleware.awrap_model_call(
                FakeRequest(model=FakeModel(bound_kwargs={})),
                handler,
            )

    async def test_agent_call_uses_its_named_timeout(self):
        limits = AgentLimits(
            max_output_tokens=1_000,
            timeout_seconds=0.01,
            model_request_timeout_seconds=0.01,
        )

        class SlowAgent:
            async def ainvoke(self, _payload: dict[str, Any]) -> None:
                await asyncio.sleep(0.1)

        with patch("agent.runtime.get_agent_limits", return_value=limits):
            with self.assertRaisesRegex(TimeoutError, "test_agent timed out"):
                await run_agent_call(
                    SlowAgent(),
                    {},
                    agent_name="test_agent",
                )

    def test_manager_has_large_budget_and_agent_aliases_resolve(self):
        self.assertEqual(AGENT_LIMITS["manager"].max_output_tokens, 12_000)
        self.assertEqual(AGENT_LIMITS["website_generator_agent"].timeout_seconds, 600)
        self.assertEqual(
            get_agent_limits("qa_agent[about]"),
            AGENT_LIMITS["qa_agent"],
        )

    async def test_workflow_deadline_cancels_the_active_graph(self):
        from services.celery import _run_with_cancellation

        cancelled = asyncio.Event()

        async def pending_graph() -> None:
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        with patch("services.celery.redis_client.get", return_value=None):
            with self.assertRaisesRegex(TimeoutError, "timed out after"):
                await _run_with_cancellation(
                    pending_graph(),
                    "test-task",
                    timeout_seconds=0.01,
                )
        self.assertTrue(cancelled.is_set())


if __name__ == "__main__":
    unittest.main()
