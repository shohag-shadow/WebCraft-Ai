import asyncio
import json
import logging
import ssl
import time
import traceback
from typing import Any

import redis
from celery import Celery
from celery.exceptions import Ignore
from celery.signals import (
    setup_logging,
    worker_process_init,
    worker_ready,
    worker_shutdown,
)
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from logging_config import configure_logging, log_context

configure_logging("worker")

from agent.context import reset_active_checkpointer, set_active_checkpointer
from agent.manager import build_manager_agent
from settings import WORKFLOW_TIMEOUT_SECONDS, celery_settings, checkpointer_url

logger = logging.getLogger(__name__)


def _configure_celery_logging(**_: Any) -> None:
    """Keep Celery's own and application logs on the shared stdout logger."""
    configure_logging("worker")
    for name in ("celery", "celery.task", "celery.redirected"):
        logging.getLogger(name).propagate = True


setup_logging.connect(_configure_celery_logging, weak=False)

celery_app = Celery(
    "brand_strategy_worker",
    broker=celery_settings.CELERY_BROKER_URL,
    backend=celery_settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    broker_use_ssl={"ssl_cert_reqs": ssl.CERT_REQUIRED},
    redis_backend_use_ssl={"ssl_cert_reqs": ssl.CERT_REQUIRED},
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=60 * 60 * 24 * 7,
    task_default_queue="celery",
    worker_hijack_root_logger=False,
)

EVENT_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
SNAPSHOT_TTL_SECONDS = 60 * 60 * 24 * 7
MAX_RETRIES = celery_settings.MAX_RETRIES
DEAD_LETTER_QUEUE = celery_settings.DEAD_LETTER_QUEUE
ACTIVE_TTL_SECONDS = 120

redis_client = redis.Redis.from_url(
    celery_settings.WORKFLOW_REDIS_URL, decode_responses=True
)

_checkpointer_initialized = False
_worker_loop: asyncio.AbstractEventLoop | None = None


def _get_worker_loop() -> asyncio.AbstractEventLoop:
    """Return one long-lived event loop per worker process.

    Chat model clients are created at import time and cache async HTTP
    connections. Using a new event loop for every job closes the old loop while
    those clients still hold resources tied to it, which causes
    ``RuntimeError: Event loop is closed`` on later jobs and retries.
    """
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
        logger.info("Created persistent worker event loop")
    return _worker_loop


def events_key(task_id: str) -> str:
    return f"workflow:events:{task_id}"


def snapshot_key(task_id: str) -> str:
    return f"workflow:snapshot:{task_id}"


def dlq_key(task_id: str) -> str:
    return f"workflow:dlq:{task_id}"


def messages_key(task_id: str) -> str:
    return f"workflow:messages:{task_id}"


def cancel_key(task_id: str) -> str:
    return f"task_cancelled:{task_id}"


def active_key(task_id: str) -> str:
    return f"task_active:{task_id}"


class WorkflowCancelled(Exception):
    """Raised when a user requests cancellation of an active workflow."""


async def _run_with_cancellation(
    awaitable: Any,
    task_id: str,
    timeout_seconds: float = WORKFLOW_TIMEOUT_SECONDS,
) -> Any:
    """Cancel the active graph on request or after its workflow deadline."""
    if await asyncio.to_thread(redis_client.get, cancel_key(task_id)):
        raise WorkflowCancelled

    execution = asyncio.create_task(awaitable)
    last_heartbeat = time.monotonic()
    deadline = last_heartbeat + timeout_seconds
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Workflow {task_id} timed out after {timeout_seconds:g} seconds"
                )
            done, _ = await asyncio.wait(
                {execution},
                timeout=min(1, remaining),
            )
            if done:
                return await execution
            if time.monotonic() - last_heartbeat >= 30:
                await asyncio.to_thread(
                    redis_client.expire,
                    active_key(task_id),
                    ACTIVE_TTL_SECONDS,
                )
                last_heartbeat = time.monotonic()
            if await asyncio.to_thread(redis_client.get, cancel_key(task_id)):
                execution.cancel()
                try:
                    await execution
                except asyncio.CancelledError:
                    pass
                raise WorkflowCancelled
    except BaseException:
        if not execution.done():
            execution.cancel()
            try:
                await execution
            except asyncio.CancelledError:
                pass
        raise


def append_chat_message(
    task_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Store one chat message for the task's site workspace conversation."""
    if not content or not content.strip():
        return
    key = messages_key(task_id)
    payload = {"role": role, "content": content.strip(), "created_at": time.time()}
    if metadata:
        payload.update(metadata)
    redis_client.rpush(key, json.dumps(payload, default=str))
    redis_client.expire(key, EVENT_TTL_SECONDS)
    logger.info("Chat message stored: role=%s chars=%d", role, len(payload["content"]))


def append_event(task_id: str, chunk: Any, job_id: str | None = None) -> dict[str, Any]:
    """Persist one streamed workflow event in Redis and return the normalized event."""
    if not isinstance(chunk, dict):
        chunk = {"message": str(chunk)}
    key = events_key(task_id)
    index = int(redis_client.rpush(key, json.dumps({"__pending__": True}))) - 1
    event: dict[str, Any] = {
        **chunk,
        "index": index,
        "timestamp": time.time(),
        "job_id": job_id,
    }
    redis_client.lset(key, index, json.dumps(event, default=str))
    redis_client.expire(key, EVENT_TTL_SECONDS)
    logger.debug(
        "Workflow event stored: index=%d node=%s status=%s",
        index,
        chunk.get("node"),
        chunk.get("status"),
    )
    return event


def _normalize_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
                elif isinstance(block.get("text"), str):
                    parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts).strip()
    if content is None:
        return ""
    return str(content)


def _structured_manager_response(state: dict[str, Any]) -> dict[str, str] | None:
    response = state.get("structured_response")
    if hasattr(response, "model_dump"):
        response = response.model_dump()
    if not isinstance(response, dict):
        return None
    intent = response.get("intent")
    message = response.get("message")
    if intent not in {"answer", "website_updated", "pick_element"}:
        return None
    if not isinstance(message, str) or not message.strip():
        return None
    return {"intent": intent, "message": message.strip()}


def _manager_state_is_finished(values: dict[str, Any]) -> bool:
    """True only when the manager ended with a final assistant reply."""
    messages = values.get("messages") or []
    if not messages:
        return False
    last = messages[-1]
    if isinstance(last, dict):
        msg_type = last.get("type") or last.get("role")
        content = last.get("content")
        tool_calls = last.get("tool_calls")
    else:
        msg_type = getattr(last, "type", None)
        content = getattr(last, "content", None)
        tool_calls = getattr(last, "tool_calls", None)
    if msg_type not in ("ai", "assistant"):
        return False
    if tool_calls:
        return False
    return bool(
        _structured_manager_response(values)
        or _normalize_content(content).strip()
    )


def _latest_editor_result(state: dict[str, Any]) -> dict[str, Any] | None:
    messages = state.get("messages") or []
    latest_user_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if (
                getattr(messages[index], "type", None) in {"human", "user"}
                or (
                    isinstance(messages[index], dict)
                    and (
                        messages[index].get("type") in {"human", "user"}
                        or messages[index].get("role") == "user"
                    )
                )
            )
        ),
        -1,
    )
    for message in reversed(messages[latest_user_index + 1 :]):
        message_type = (
            (message.get("type") or message.get("role"))
            if isinstance(message, dict)
            else getattr(message, "type", None)
        )
        if message_type != "tool":
            continue
        message_name = (
            message.get("name") if isinstance(message, dict) else getattr(message, "name", None)
        )
        if message_name not in (None, "call_website_editor", "undo_website_edit"):
            continue
        content = (
            message.get("content")
            if isinstance(message, dict)
            else getattr(message, "content", None)
        )
        try:
            result = json.loads(_normalize_content(content))
        except (TypeError, ValueError):
            continue
        if isinstance(result, dict) and isinstance(result.get("status"), str):
            return result
    return None


def _assistant_chat_metadata(state: dict[str, Any]) -> dict[str, Any]:
    """Persist the structured manager reply and expose its picker action to chat."""
    manager_response = _structured_manager_response(state)
    editor_result = _latest_editor_result(state)
    editor_status = editor_result.get("status") if editor_result else None
    requests_pick = (
        editor_status == "needs_clarification"
        and isinstance(editor_result.get("clarification_question"), str)
        and bool(editor_result["clarification_question"].strip())
    ) if editor_result else False
    if editor_status == "qa_failed":
        failure_summary = editor_result.get("summary")
        return {
            "manager_response": {
                "intent": "edit_failed",
                "message": (
                    failure_summary
                    if isinstance(failure_summary, str) and failure_summary.strip()
                    else "The edit was not applied because it failed quality checks."
                ),
            }
        }
    if manager_response:
        if requests_pick:
            manager_response["intent"] = "pick_element"
        elif editor_status in {"updated", "undone"}:
            manager_response["intent"] = "website_updated"
        elif editor_status == "no_change":
            manager_response["intent"] = "answer"
        metadata: dict[str, Any] = {"manager_response": manager_response}
        if manager_response["intent"] == "pick_element":
            metadata["action"] = "pick_element"
        return metadata
    if requests_pick:
        return {"action": "pick_element"}
    return {}


async def _execute_manager_stream(
    task_instance: Any,
    task_id: str,
    user_message: str,
    is_first_turn: bool = False,
    brand_name: str = "",
    business_niche: str = "",
    user_prompt: str = "",
    record_chat: bool = False,
    selected_element_id: str | None = None,
    selected_page_slug: str | None = None,
    is_retry: bool = False,
) -> dict[str, Any]:
    global _checkpointer_initialized

    job_id = getattr(task_instance.request, "id", None)
    config: Any = {"configurable": {"thread_id": task_id}}
    manager_user_message = user_message
    if selected_element_id and selected_page_slug:
        manager_user_message += (
            "\n\n[The user selected an element in the website preview. For an edit, "
            "use the selected element and page from manager state as the exact target.]"
        )
    inputs: dict[str, Any] = {
        "messages": [{"role": "user", "content": manager_user_message}],
        "selected_element_id": selected_element_id,
        "selected_page_slug": selected_page_slug,
    }
    if is_first_turn:
        inputs["brand_guideline_approved"] = False
        inputs["brand_name"] = brand_name
        inputs["business_niche"] = business_niche
        inputs["user_prompt"] = user_prompt

    final_state: dict[str, Any] = {}
    event_count = 0

    logger.info(
        "Starting manager stream: first_turn=%s brand=%r record_chat=%s message_chars=%d loop=%s",
        is_first_turn,
        brand_name,
        record_chat,
        len(user_message or ""),
        id(asyncio.get_running_loop()),
    )

    try:
        async with AsyncPostgresSaver.from_conn_string(checkpointer_url) as checkpointer:
            if not _checkpointer_initialized:
                logger.info("Initializing Postgres checkpointer tables (first run in this worker)")
                await checkpointer.setup()
                _checkpointer_initialized = True

            manager_agent = build_manager_agent(checkpointer)
            logger.debug("Manager agent built for thread_id=%s", task_id)

            stream_inputs: dict[str, Any] | None = inputs
            already_finished = False
            if is_retry:
                snapshot_state = await manager_agent.aget_state(config)
                if snapshot_state is not None and snapshot_state.created_at:
                    snapshot_values = dict(snapshot_state.values)
                    if snapshot_state.next:
                        logger.warning(
                            "Resuming manager graph from checkpoint: next_nodes=%s",
                            list(snapshot_state.next),
                        )
                        stream_inputs = None
                    elif _manager_state_is_finished(snapshot_values):
                        logger.info("Manager graph already finished; reusing checkpoint state")
                        final_state = snapshot_values
                        already_finished = True
                    else:
                        logger.warning(
                            "Manager checkpoint is incomplete with no pending nodes; restarting manager graph"
                        )
                        stream_inputs = inputs

            context_token = set_active_checkpointer(checkpointer)
            try:
                if not already_finished:
                    async for namespace, mode, chunk in manager_agent.astream(
                        stream_inputs,  # type: ignore[arg-type]
                        config=config,
                        stream_mode=["custom", "values"],
                        subgraphs=True,
                    ):
                        if mode == "custom":
                            event = append_event(task_id, chunk, job_id=job_id)
                            event_count += 1
                            if isinstance(chunk, dict):
                                logger.info(
                                    "Workflow event: node=%s status=%s message=%s",
                                    chunk.get("node"),
                                    chunk.get("status"),
                                    chunk.get("message"),
                                )
                            task_instance.update_state(
                                state="PROGRESS",
                                meta={
                                    "latest_event": event,
                                    "event_index": event["index"],
                                    "job_id": job_id,
                                },
                            )
                        elif mode == "values" and not namespace:
                            final_state = chunk  # type: ignore[assignment]
                            logger.debug(
                                "Manager state updated: keys=%s messages=%d",
                                sorted(final_state.keys()),
                                len(final_state.get("messages", [])),
                            )
            finally:
                reset_active_checkpointer(context_token)
    except Exception:
        logger.exception(
            "Manager stream failed: first_turn=%s events_emitted=%d",
            is_first_turn,
            event_count,
        )
        raise

    messages = final_state.get("messages", [])
    manager_response = _structured_manager_response(final_state)
    if manager_response:
        final_reply = manager_response["message"]
    else:
        final_reply = _normalize_content(messages[-1].content) if messages else ""

    snapshot = {
        "reply": final_reply,
        "brand_name": final_state.get("brand_name", brand_name),
        "business_niche": final_state.get("business_niche", business_niche),
        "brand_guideline": final_state.get("brand_guideline", {}),
        "approval_questions": final_state.get("brand_guideline_questions", []),
        "brand_guideline_approved": bool(final_state.get("brand_guideline_approved", False)),
        "website_wireframe": final_state.get("website_wireframe", {}),
        "design_system": final_state.get("design_system", {}),
        "website_content": final_state.get("website_content", {}),
        "shared_components": final_state.get("shared_components", {}),
        "shared_qa_report": final_state.get("shared_qa_report", {}),
        "shared_qa_passed": bool(final_state.get("shared_qa_passed", False)),
        "generated_website": final_state.get("generated_website", {}),
        "qa_report": final_state.get("qa_report", {}),
        "qa_passed": final_state.get("qa_passed", False),
    }
    redis_client.set(
        snapshot_key(task_id),
        json.dumps(snapshot, default=str),
        ex=SNAPSHOT_TTL_SECONDS,
    )

    if record_chat and final_reply:
        append_chat_message(
            task_id,
            "assistant",
            final_reply,
            metadata=_assistant_chat_metadata(final_state),
        )

    website = snapshot.get("generated_website") or {}
    html = website.get("html") if isinstance(website, dict) else None
    logger.info(
        "Manager stream completed: events=%d reply_chars=%d guideline_approved=%s "
        "website_html_chars=%d qa_passed=%s",
        event_count,
        len(final_reply),
        snapshot["brand_guideline_approved"],
        len(html) if isinstance(html, str) else 0,
        bool(snapshot.get("qa_passed")),
    )

    return {
        "status": "completed",
        **snapshot,
    }


def send_to_dlq(
    task_id: str,
    job_id: str | None,
    error: str,
    args: list[Any],
    trace: str,
) -> None:
    """Publish a failed job to the dead-letter queue and keep a Redis copy."""
    payload = {
        "task_id": task_id,
        "job_id": job_id,
        "task_name": "run_brand_manager_task",
        "error": error,
        "traceback": trace,
        "args": args,
        "failed_at": time.time(),
    }
    try:
        redis_client.set(dlq_key(task_id), json.dumps(payload), ex=EVENT_TTL_SECONDS)
    except Exception:
        logger.exception("Could not store dead-letter payload in Redis")
    try:
        celery_app.send_task(
            "workflow.dead_letter",
            args=[payload],
            queue=DEAD_LETTER_QUEUE,
        )
        logger.error(
            "Task %s (job %s) exhausted retries and was sent to DLQ '%s'",
            task_id,
            job_id,
            DEAD_LETTER_QUEUE,
        )
    except Exception:
        logger.exception("Could not publish dead-letter message")


@celery_app.task(name="workflow.dead_letter")
def workflow_dead_letter(payload: dict[str, Any]) -> dict[str, Any]:
    """Consumer stub for the dead-letter queue. Keeps payloads inspectable."""
    logger.error("Dead-letter task received: %s", json.dumps(payload, default=str))
    return {"status": "dead_lettered", "task_id": payload.get("task_id")}


@worker_process_init.connect
def _configure_worker_process_logging(**_: Any) -> None:
    _configure_celery_logging()


@worker_ready.connect
def _log_worker_ready(sender: Any = None, **_: Any) -> None:
    logger.info("Celery worker ready: %s", getattr(sender, "hostname", "unknown"))


@worker_shutdown.connect
def _close_worker_loop(**_: Any) -> None:
    global _worker_loop
    if _worker_loop is not None and not _worker_loop.is_closed():
        logger.info("Closing persistent worker event loop")
        _worker_loop.close()
    _worker_loop = None


@celery_app.task(
    bind=True,
    name="run_brand_manager_task",
    max_retries=MAX_RETRIES,
)
def run_brand_manager_task(
    self,
    task_id: str,
    user_message: str,
    is_first_turn: bool = False,
    brand_name: str = "",
    business_niche: str = "",
    user_prompt: str = "",
    record_chat: bool = False,
    selected_element_id: str | None = None,
    selected_page_slug: str | None = None,
    resume_existing: bool = False,
) -> dict[str, Any]:
    job_id = self.request.id
    with log_context(task_id=task_id, job_id=job_id):
        logger.info(
            "Worker received task: first_turn=%s brand=%r record_chat=%s retries=%d/%d",
            is_first_turn,
            brand_name,
            record_chat,
            self.request.retries,
            self.max_retries,
        )
        try:
            redis_client.set(active_key(task_id), "1", ex=ACTIVE_TTL_SECONDS)
            if redis_client.get(cancel_key(task_id)):
                raise WorkflowCancelled
            loop = _get_worker_loop()
            result = loop.run_until_complete(
                _run_with_cancellation(
                    _execute_manager_stream(
                        task_instance=self,
                        task_id=task_id,
                        user_message=user_message,
                        is_first_turn=is_first_turn,
                        brand_name=brand_name,
                        business_niche=business_niche,
                        user_prompt=user_prompt,
                        record_chat=record_chat,
                        selected_element_id=selected_element_id,
                        selected_page_slug=selected_page_slug,
                        is_retry=self.request.retries > 0 or resume_existing,
                    ),
                    task_id,
                )
            )
            logger.info("Worker finished task successfully")
            return result
        except WorkflowCancelled:
            logger.info("Workflow cancellation acknowledged")
            self.update_state(state="REVOKED", meta={"task_id": task_id})
            raise Ignore()
        except Ignore:
            logger.warning("Worker task raised Ignore; stopping without retry")
            raise
        except Exception as exc:
            retries_done = self.request.retries
            error_text = f"{type(exc).__name__}: {exc}"
            if retries_done < self.max_retries:
                attempt = retries_done + 1
                countdown = min(60, 2 ** attempt)
                logger.warning(
                    "Worker task failed; scheduling retry %d/%d in %ds: %s",
                    attempt,
                    self.max_retries,
                    countdown,
                    error_text,
                    exc_info=True,
                )
                append_event(
                    task_id,
                    {
                        "node": "celery_worker",
                        "status": "retrying",
                        "message": (
                            f"Something went wrong. Retrying the workflow "
                            f"(attempt {attempt}/{self.max_retries})..."
                        ),
                        "error": error_text,
                        "attempt": attempt,
                        "max_retries": self.max_retries,
                    },
                    job_id=job_id,
                )
                # Celery sets the RETRY state itself with proper exception info.
                raise self.retry(exc=exc, countdown=countdown)

            trace = traceback.format_exc()
            logger.exception(
                "Worker task failed permanently after %d retries: %s",
                self.max_retries,
                error_text,
            )
            append_event(
                task_id,
                {
                    "node": "celery_worker",
                    "status": "failed",
                    "message": "The workflow failed after all retry attempts.",
                    "error": error_text,
                    "attempt": retries_done + 1,
                    "max_retries": self.max_retries,
                },
                job_id=job_id,
            )
            send_to_dlq(
                task_id=task_id,
                job_id=job_id,
                error=error_text,
                args=[
                    task_id,
                    user_message,
                    is_first_turn,
                    brand_name,
                    business_niche,
                    user_prompt,
                    record_chat,
                    selected_element_id,
                    selected_page_slug,
                ],
                trace=trace,
            )
            # Re-raise so Celery marks the task FAILURE with a valid exception payload.
            raise
        finally:
            redis_client.delete(active_key(task_id))
