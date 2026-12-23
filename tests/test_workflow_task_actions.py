import asyncio
import json
import ssl
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api import workflow_poll
from api.routers import brand_workflow
from services import celery


class CeleryTLSConfigurationTests(unittest.TestCase):
    def test_redis_broker_and_backend_require_validated_tls(self):
        self.assertEqual(
            celery.celery_app.conf.broker_use_ssl["ssl_cert_reqs"],
            ssl.CERT_REQUIRED,
        )
        self.assertEqual(
            celery.celery_app.conf.redis_backend_use_ssl["ssl_cert_reqs"],
            ssl.CERT_REQUIRED,
        )


class WorkflowTaskActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_reuses_last_job_payload_and_resumes_checkpoint(self):
        task_id = "task-id"
        payload = {
            "task_id": task_id,
            "user_message": "Run the workflow",
            "is_first_turn": True,
            "brand_name": "Example",
            "business_niche": "Travel",
            "user_prompt": "Create a travel business",
            "record_chat": False,
            "selected_element_id": None,
            "selected_page_slug": None,
            "resume_existing": False,
        }

        async def get_value(key):
            return {
                workflow_poll.job_key(task_id): "previous-job",
                workflow_poll.cancel_key(task_id): None,
                workflow_poll.active_key(task_id): None,
                workflow_poll.job_payload_key(task_id): json.dumps(payload),
            }.get(key)

        previous = SimpleNamespace(state="FAILURE")
        with (
            patch.object(brand_workflow, "_require_task_owner", new_callable=AsyncMock),
            patch.object(
                brand_workflow.redis_client,
                "get",
                new_callable=AsyncMock,
                side_effect=get_value,
            ),
            patch.object(brand_workflow.redis_client, "delete", new_callable=AsyncMock),
            patch.object(brand_workflow.redis_client, "set", new_callable=AsyncMock),
            patch.object(brand_workflow, "AsyncResult", return_value=previous),
            patch.object(brand_workflow.run_brand_manager_task, "apply_async") as dispatch,
        ):
            response = await brand_workflow.retry_workflow_task(
                task_id, SimpleNamespace(id=1)
            )

        dispatched_payload = dispatch.call_args.kwargs["kwargs"]
        self.assertEqual(dispatched_payload["user_message"], payload["user_message"])
        self.assertTrue(dispatched_payload["resume_existing"])
        self.assertEqual(response.task_id, task_id)
        self.assertEqual(response.status, "queued")

    async def test_cancel_marks_task_and_revokes_queued_job(self):
        task_id = "task-id"

        async def get_value(key):
            return "job-id" if key == workflow_poll.job_key(task_id) else None

        queued_job = SimpleNamespace(ready=lambda: False)
        with (
            patch.object(brand_workflow, "_require_task_owner", new_callable=AsyncMock),
            patch.object(
                brand_workflow.redis_client,
                "get",
                new_callable=AsyncMock,
                side_effect=get_value,
            ),
            patch.object(brand_workflow.redis_client, "set", new_callable=AsyncMock) as redis_set,
            patch.object(brand_workflow, "AsyncResult", return_value=queued_job),
            patch.object(brand_workflow.celery_app.control, "revoke") as revoke,
        ):
            response = await brand_workflow.cancel_workflow_task(
                task_id, SimpleNamespace(id=1)
            )

        redis_set.assert_awaited_once_with(
            workflow_poll.cancel_key(task_id), "1", ex=workflow_poll.TASK_TTL_SECONDS
        )
        revoke.assert_called_once_with("job-id", terminate=False)
        self.assertEqual(response.status, "cancelling")

    async def test_delete_removes_stored_task_and_checkpoint(self):
        task_id = "task-id"
        keys = {
            workflow_poll.job_key(task_id): "job-id",
            workflow_poll.active_key(task_id): None,
            workflow_poll.cancel_key(task_id): None,
        }
        task_result = SimpleNamespace(
            ready=lambda: True,
            forget=unittest.mock.Mock(),
        )

        class FakeCheckpointer:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def setup(self):
                return None

            async def adelete_thread(self, deleted_task_id):
                self.deleted_task_id = deleted_task_id

        checkpointer = FakeCheckpointer()
        with (
            patch.object(brand_workflow, "_require_task_owner", new_callable=AsyncMock),
            patch.object(
                brand_workflow.redis_client,
                "get",
                new_callable=AsyncMock,
                side_effect=lambda key: keys.get(key),
            ),
            patch.object(brand_workflow.redis_client, "delete", new_callable=AsyncMock) as redis_delete,
            patch.object(brand_workflow, "AsyncResult", return_value=task_result),
            patch.object(
                brand_workflow.AsyncPostgresSaver,
                "from_conn_string",
                return_value=checkpointer,
            ),
        ):
            response = await brand_workflow.delete_workflow_task(
                task_id, SimpleNamespace(id=1)
            )

        self.assertEqual(checkpointer.deleted_task_id, task_id)
        task_result.forget.assert_called_once()
        self.assertIn(workflow_poll.owner_key(task_id), redis_delete.call_args.args)
        self.assertEqual(response.status, "deleted")

    async def test_cancel_watches_active_graph_cooperatively(self):
        stopped = asyncio.Event()

        async def blocked_work():
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with patch.object(celery.redis_client, "get", side_effect=[None, "1"]):
            with self.assertRaises(celery.WorkflowCancelled):
                await celery._run_with_cancellation(blocked_work(), "task-id")

        self.assertTrue(stopped.is_set())


if __name__ == "__main__":
    unittest.main()
