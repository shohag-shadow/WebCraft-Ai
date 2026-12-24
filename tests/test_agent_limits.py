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

    async def test_generator_model_request_gets_300_seconds(self):
        middleware = AgentLimitsMiddleware("website_generator_agent")
        request = FakeRequest(model=FakeModel(bound_kwargs={}))

        async def handler(limited_request: FakeRequest) -> str:
            self.assertEqual(
                limited_request.model.bound_kwargs["timeout"],
                300,
            )
            self.assertEqual(
                AGENT_LIMITS["website_generator_agent"].model_timeout_seconds,
                300,
            )
            self.assertIsNone(
                AGENT_LIMITS["website_generator_agent"].timeout_seconds
            )
            return "generated"

        self.assertEqual(
            await middleware.awrap_model_call(request, handler),
            "generated",
        )

    async def test_generator_model_request_sets_http_client_timeout(self):
        from langchain_openai import ChatOpenAI

        model = ChatOpenAI(
            model="test-model",
            api_key="test-key",
            base_url="https://example.invalid/v1",
            timeout=90,
        )
        middleware = AgentLimitsMiddleware("website_generator_agent")
        request = FakeRequest(model=model)

        async def handler(limited_request: FakeRequest) -> str:
            timed = limited_request.model
            self.assertEqual(timed.request_timeout, 300)
            self.assertEqual(timed.stream_chunk_timeout, 300)
            self.assertEqual(timed.root_async_client.timeout, 300)
            self.assertEqual(timed.max_retries, 0)
            self.assertEqual(timed.kwargs["max_tokens"], 16_000)
            self.assertNotIn("timeout", timed.kwargs)
            return "generated"

        self.assertEqual(
            await middleware.awrap_model_call(request, handler),
            "generated",
        )

    async def test_model_request_uses_the_full_agent_timeout(self):
        middleware = AgentLimitsMiddleware("content_agent")
        request = FakeRequest(model=FakeModel(bound_kwargs={}))

        async def handler(limited_request: FakeRequest) -> str:
            self.assertEqual(
                limited_request.model.bound_kwargs["timeout"],
                AGENT_LIMITS["content_agent"].timeout_seconds,
            )
            return "generated"

        self.assertEqual(
            await middleware.awrap_model_call(request, handler),
            "generated",
        )

    async def test_agent_call_uses_its_named_timeout(self):
        limits = AgentLimits(
            max_output_tokens=1_000,
            timeout_seconds=0.01,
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

    def test_generation_and_qa_models_get_300_second_requests_with_no_retries(self):
        for name in (
            "shared_components_agent",
            "shared_qa_agent",
            "website_generator_agent",
            "qa_agent",
        ):
            limits = AGENT_LIMITS[name]
            self.assertEqual(limits.model_timeout_seconds, 300)
            self.assertIsNone(limits.timeout_seconds)

    async def test_agent_call_without_limit_skips_outer_timeout(self):
        class FastAgent:
            async def ainvoke(self, _payload: dict[str, Any]) -> str:
                return "ok"

        with patch.object(
            asyncio, "wait_for", side_effect=AssertionError("outer timeout used")
        ):
            result = await run_agent_call(
                FastAgent(),
                {},
                agent_name="website_generator_agent[home]",
            )
        self.assertEqual(result, "ok")

    def test_manager_has_large_budget_and_agent_aliases_resolve(self):
        self.assertEqual(AGENT_LIMITS["manager"].max_output_tokens, 12_000)
        self.assertEqual(AGENT_LIMITS["manager"].timeout_seconds, 300)
        self.assertEqual(
            get_agent_limits("qa_agent[about]"),
            AGENT_LIMITS["qa_agent"],
        )

    def test_agent_timeouts_follow_the_audit_table(self):
        expected = {
            "niche_analyser_agent": 210,
            "audience_analyser_agent": 210,
            "competitor_analyser_agent": 210,
            "seo_analyser_agent": 210,
            "design_system_agent": 210,
            "brand_guideline_agent": 300,
            "wireframe_agent": 300,
            "content_agent": 300,
            "shared_components_agent": None,
            "shared_qa_agent": None,
            "website_editor_qa_agent": 210,
            "qa_agent": None,
            "website_generator_agent": None,
            "website_editor_agent": 600,
            "manager": 300,
        }
        self.assertEqual(
            {name: limits.timeout_seconds for name, limits in AGENT_LIMITS.items()},
            expected,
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
