import json
import unittest
from unittest.mock import AsyncMock, patch

from api import workflow_poll


class WorkflowPollTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_follow_up_keeps_existing_website_and_user_chat(self):
        snapshot = {
            "generated_website": {
                "pages": ["<html><body>Existing website</body></html>"],
                "html": "<html><body>Existing website</body></html>",
            }
        }
        chat_messages = [
            workflow_poll.ChatMessage(role="user", content="Change the hero button.")
        ]

        with (
            patch("api.workflow_poll.load_history", new_callable=AsyncMock, return_value=[]),
            patch(
                "api.workflow_poll.load_chat_messages",
                new_callable=AsyncMock,
                return_value=chat_messages,
            ),
            patch("api.workflow_poll.load_snapshot", new_callable=AsyncMock, return_value=snapshot),
            patch("api.workflow_poll.load_meta", new_callable=AsyncMock, return_value={}),
            patch.object(workflow_poll.redis_client, "get", new_callable=AsyncMock) as redis_get,
        ):
            async def get_value(key):
                return "job-id" if key == workflow_poll.job_key("task-id") else None

            redis_get.side_effect = get_value
            response = await workflow_poll.build_poll_response(
                task_id="task-id",
                celery_state="FAILURE",
                task_info={"error": "Provider rate limit exceeded."},
            )

        self.assertEqual(response.state, "failed")
        self.assertEqual(response.result, snapshot)
        self.assertEqual(response.error, "Provider rate limit exceeded.")
        self.assertEqual(response.chat_messages[-1].role, "user")

    async def test_edit_failure_intent_is_preserved_in_chat_messages(self):
        stored_message = {
            "role": "assistant",
            "content": "The edit was completed.",
            "manager_response": {
                "intent": "edit_failed",
                "message": "The edit failed QA. No changes were saved.",
            },
        }

        with patch.object(
            workflow_poll.redis_client,
            "lrange",
            new_callable=AsyncMock,
            return_value=[json.dumps(stored_message)],
        ):
            messages = await workflow_poll.load_chat_messages("task-id")

        self.assertEqual(
            messages[0].manager_response.intent,
            "edit_failed",
        )
        self.assertEqual(
            messages[0].manager_response.message,
            "The edit failed QA. No changes were saved.",
        )

    async def test_existing_website_snapshot_remains_available_during_follow_up_jobs(self):
        snapshot = {
            "generated_website": {
                "pages": ["<html><body>Existing website</body></html>"],
                "html": "<html><body>Existing website</body></html>",
            }
        }

        with (
            patch("api.workflow_poll.load_history", new_callable=AsyncMock, return_value=[]),
            patch("api.workflow_poll.load_chat_messages", new_callable=AsyncMock, return_value=[]),
            patch("api.workflow_poll.load_snapshot", new_callable=AsyncMock, return_value=snapshot),
            patch("api.workflow_poll.load_meta", new_callable=AsyncMock, return_value={}),
            patch.object(workflow_poll.redis_client, "get", new_callable=AsyncMock) as redis_get,
        ):
            async def get_value(key):
                return "job-id" if key == workflow_poll.job_key("task-id") else None

            redis_get.side_effect = get_value
            for celery_state, expected_state in (
                ("PENDING", "queued"),
                ("PROGRESS", "running"),
                ("RETRY", "retrying"),
            ):
                with self.subTest(celery_state=celery_state):
                    response = await workflow_poll.build_poll_response(
                        task_id="task-id",
                        celery_state=celery_state,
                        task_info=None,
                    )

                self.assertEqual(response.state, expected_state)
                self.assertEqual(response.result, snapshot)

    async def test_cancelled_task_reports_cancelling_until_worker_stops(self):
        async def get_value(key):
            return {
                workflow_poll.job_key("task-id"): "job-id",
                workflow_poll.cancel_key("task-id"): "1",
                workflow_poll.active_key("task-id"): "1",
            }.get(key)

        with (
            patch("api.workflow_poll.load_history", new_callable=AsyncMock, return_value=[]),
            patch("api.workflow_poll.load_chat_messages", new_callable=AsyncMock, return_value=[]),
            patch("api.workflow_poll.load_snapshot", new_callable=AsyncMock, return_value=None),
            patch("api.workflow_poll.load_meta", new_callable=AsyncMock, return_value={}),
            patch.object(
                workflow_poll.redis_client,
                "get",
                new_callable=AsyncMock,
                side_effect=get_value,
            ),
        ):
            response = await workflow_poll.build_poll_response(
                task_id="task-id",
                celery_state="REVOKED",
                task_info=None,
            )

        self.assertEqual(response.state, "cancelling")
        self.assertEqual(response.message, "Stopping the workflow...")


if __name__ == "__main__":
    unittest.main()
