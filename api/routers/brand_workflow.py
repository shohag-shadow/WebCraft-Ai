import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Optional

from celery.result import AsyncResult
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from api.routers.auth import get_current_user
from logging_config import log_context
from api.workflow_poll import (
    TASK_TTL_SECONDS,
    TaskPollResponse,
    active_key,
    build_poll_response,
    cancel_key,
    job_key,
    job_payload_key,
    load_meta,
    load_snapshot,
    messages_key,
    meta_key,
    owner_key,
    redis_client,
)
from database.schemas.user import User
from services.celery import celery_app, run_brand_manager_task
from settings import checkpointer_url

workflow_router = APIRouter(prefix="/workflow", tags=["workflow"])
logger = logging.getLogger(__name__)


class CreateTaskRequest(BaseModel):
    business_name: str = Field(..., min_length=1, max_length=200, description="Name of the business.")
    business_type: str = Field(
        ..., min_length=1, max_length=200, description="Type of business or niche (e.g. coffee shop, SaaS)."
    )
    description: str = Field(
        ..., min_length=1, max_length=8000, description="Detailed description of the business with as much info as possible."
    )


class ContinueTaskRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Follow-up feedback or message for the workflow.")
    selected_element_id: Optional[str] = Field(default=None, min_length=1, max_length=512)
    selected_page_slug: Optional[str] = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_selected_element(self):
        if bool(self.selected_element_id) != bool(self.selected_page_slug):
            raise ValueError(
                "selected_element_id and selected_page_slug must be provided together."
            )
        return self


class QuestionAnswer(BaseModel):
    question_id: str = Field(..., min_length=1)
    question: Optional[str] = None
    question_type: Optional[str] = None
    selected_option_ids: list[str] = Field(default_factory=list)
    selected_labels: list[str] = Field(default_factory=list)
    custom: Optional[str] = None
    option_custom: dict[str, str] = Field(default_factory=dict)


class BrandGuidelineDecisionRequest(BaseModel):
    approved: bool
    answers: list[QuestionAnswer] = Field(default_factory=list)


class TaskDispatchedResponse(BaseModel):
    task_id: str
    job_id: str
    status: str = "queued"


class TaskListItem(BaseModel):
    task_id: str
    business_name: str = ""
    business_type: str = ""
    description: str = ""
    created_at: Optional[str] = None
    brand_guideline_approved: bool = False
    has_website: bool = False
    state: str = "queued"


class TaskActionResponse(BaseModel):
    task_id: str
    status: str


async def _require_task_owner(task_id: str, user_id: int) -> None:
    owner = await redis_client.get(owner_key(task_id))  # type: ignore[misc]
    if not owner:
        logger.warning("Task access denied: task not found or expired")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found or expired.",
        )
    if str(owner) != str(user_id):
        logger.warning("Task access denied: owner mismatch (owner_id=%s)", owner)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this task.",
        )


def _build_initial_message(payload: CreateTaskRequest) -> str:
    return (
        "Create a complete brand strategy for this business.\n"
        f"Business name: {payload.business_name}\n"
        f"Business type: {payload.business_type}\n"
        f"Business description: {payload.description}\n\n"
        "Start the full research pipeline (niche, audience, competitor, SEO) and then "
        "generate the brand guideline with approval questions for the user."
    )


def _build_decision_message(payload: BrandGuidelineDecisionRequest) -> str:
    decision = "APPROVED" if payload.approved else "CHANGES REQUESTED"
    lines = [
        "The user submitted the brand guideline review form.",
        f"Decision: {decision}",
    ]
    if payload.answers:
        lines.append("Answers:")
        for answer in payload.answers:
            parts: list[str] = []
            if answer.selected_labels:
                parts.append("selected: " + ", ".join(answer.selected_labels))
            elif answer.selected_option_ids:
                parts.append("selected: " + ", ".join(answer.selected_option_ids))
            if answer.custom and answer.custom.strip():
                parts.append("custom answer: " + answer.custom.strip())
            for option_id, note in answer.option_custom.items():
                if note and note.strip():
                    parts.append(f"dislikes option '{option_id}', prefers: {note.strip()}")
            detail = "; ".join(parts) if parts else "no answer"
            label = answer.question or answer.question_id
            lines.append(f"- {label} [{answer.question_id}]: {detail}")
    if not payload.answers:
        lines.append("Answers: none provided.")

    if payload.approved:
        lines.append(
            "Action: call `approve_brand_guideline`, then call `call_website_wireframe` "
            "to start the website generation phase."
        )
    else:
        lines.append(
            "Action: call `call_brand_guideline` with a clear summary of the user's "
            "answers, selected options, and custom notes as the `user_prompt`."
        )
    return "\n".join(lines)


async def _dispatch_job(
    task_id: str,
    user_message: str,
    is_first_turn: bool = False,
    brand_name: str = "",
    business_niche: str = "",
    user_prompt: str = "",
    chat_message: Optional[str] = None,
    selected_element_id: Optional[str] = None,
    selected_page_slug: Optional[str] = None,
) -> str:
    job_id = uuid.uuid4().hex
    record_chat = bool(chat_message and chat_message.strip())
    with log_context(task_id=task_id, job_id=job_id):
        if record_chat and chat_message:
            payload = {
                "role": "user",
                "content": chat_message.strip(),
                "created_at": datetime.now(timezone.utc).timestamp(),
            }
            if selected_element_id and selected_page_slug:
                payload["selected_element_id"] = selected_element_id
                payload["selected_page_slug"] = selected_page_slug
            key = messages_key(task_id)
            await redis_client.rpush(key, json.dumps(payload))  # type: ignore[misc]
            await redis_client.expire(key, TASK_TTL_SECONDS)  # type: ignore[misc]
            logger.info("Stored user chat message: chars=%d", len(payload["content"]))
        logger.info(
            "Dispatching workflow job: first_turn=%s brand=%r record_chat=%s message_chars=%d",
            is_first_turn,
            brand_name,
            record_chat,
            len(user_message or ""),
        )
        job_payload = {
            "task_id": task_id,
            "user_message": user_message,
            "is_first_turn": is_first_turn,
            "brand_name": brand_name,
            "business_niche": business_niche,
            "user_prompt": user_prompt,
            "record_chat": record_chat,
            "selected_element_id": selected_element_id,
            "selected_page_slug": selected_page_slug,
            "resume_existing": False,
        }
        try:
            run_brand_manager_task.apply_async(kwargs=job_payload, task_id=job_id)
            await redis_client.set(
                job_payload_key(task_id),
                json.dumps(job_payload),
                ex=TASK_TTL_SECONDS,
            )
            await redis_client.set(job_key(task_id), job_id, ex=TASK_TTL_SECONDS)
        except Exception:
            logger.exception("Failed to dispatch workflow job")
            raise
        logger.info("Workflow job queued")
    return job_id


@workflow_router.post(
    "/tasks",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_workflow_task(
    payload: CreateTaskRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Create a new workflow task. The task id is also the LangGraph thread id."""
    task_id = uuid.uuid4().hex
    user_message = _build_initial_message(payload)
    with log_context(user_id=current_user.id, task_id=task_id):
        logger.info(
            "Creating workflow task: business=%r type=%r description_chars=%d",
            payload.business_name,
            payload.business_type,
            len(payload.description),
        )
        meta = {
            "business_name": payload.business_name,
            "business_type": payload.business_type,
            "description": payload.description,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            await redis_client.set(owner_key(task_id), str(current_user.id), ex=TASK_TTL_SECONDS)
            await redis_client.set(meta_key(task_id), json.dumps(meta), ex=TASK_TTL_SECONDS)
        except Exception:
            logger.exception("Failed to store task metadata in Redis")
            raise

        job_id = await _dispatch_job(
            task_id=task_id,
            user_message=user_message,
            is_first_turn=True,
            brand_name=payload.business_name,
            business_niche=payload.business_type,
            user_prompt=payload.description,
        )
        logger.info("Workflow task created: job=%s", job_id)

    return TaskDispatchedResponse(task_id=task_id, job_id=job_id, status="queued")


@workflow_router.get("/tasks", response_model=list[TaskListItem])
async def list_workflow_tasks(
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[TaskListItem]:
    """List all workflow tasks owned by the current user."""
    items: list[TaskListItem] = []
    with log_context(user_id=current_user.id):
        try:
            keys = [key async for key in redis_client.scan_iter(match="task_owner:*")]
        except Exception:
            logger.exception("Failed to scan task keys in Redis")
            raise
        for key in keys:
            owner = await redis_client.get(key)  # type: ignore[misc]
            if str(owner) != str(current_user.id):
                continue
            task_id = key.split(":", 1)[1]
            meta = await load_meta(task_id)
            snapshot = await load_snapshot(task_id)
            current_job_id = await redis_client.get(job_key(task_id))  # type: ignore[misc]
            task_result = (
                AsyncResult(current_job_id, app=celery_app) if current_job_id else None
            )
            poll = await build_poll_response(
                task_id=task_id,
                celery_state=task_result.state if task_result else "PENDING",
                task_info=(
                    task_result.info
                    if task_result
                    and task_result.state in {"PROGRESS", "RETRY", "FAILURE", "SUCCESS"}
                    else None
                ),
            )
            items.append(
                TaskListItem(
                    task_id=task_id,
                    business_name=str(meta.get("business_name", "")),
                    business_type=str(meta.get("business_type", "")),
                    description=str(meta.get("description", "")),
                    created_at=meta.get("created_at"),
                    brand_guideline_approved=bool(
                        snapshot and snapshot.get("brand_guideline_approved")
                    ),
                    has_website=bool(
                        snapshot
                        and isinstance(snapshot.get("generated_website"), dict)
                        and (
                            (snapshot.get("generated_website") or {}).get("html")
                            or any(
                                isinstance(page, str) and page
                                for page in (snapshot.get("generated_website") or {}).get("pages") or []
                            )
                        )
                    ),
                    state=poll.state,
                )
            )
        items.sort(key=lambda item: item.created_at or "", reverse=True)
        logger.info("Listed workflow tasks: user_tasks=%d total_owner_keys=%d", len(items), len(keys))
    return items


@workflow_router.post(
    "/tasks/{task_id}/messages",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_task_message(
    task_id: str,
    payload: ContinueTaskRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Send a follow-up message to an existing workflow task (same LangGraph thread)."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)

        existing_job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        if not existing_job_id:
            logger.warning("Cannot send message: task job id not found or expired")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found or expired.",
            )

        prev_job = AsyncResult(existing_job_id, app=celery_app)
        if not prev_job.ready():
            logger.warning(
                "Cannot send message: previous job still running (job=%s state=%s)",
                existing_job_id,
                prev_job.state,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A task is already running for this workflow. Wait for it to complete.",
            )

        logger.info(
            "Sending follow-up message: previous_job=%s state=%s chars=%d",
            existing_job_id,
            prev_job.state,
            len(payload.message),
        )
        meta = await load_meta(task_id)
        job_id = await _dispatch_job(
            task_id=task_id,
            user_message=payload.message,
            is_first_turn=False,
            brand_name=str(meta.get("business_name", "")),
            business_niche=str(meta.get("business_type", "")),
            user_prompt=str(meta.get("description", "")),
            chat_message=payload.message,
            selected_element_id=payload.selected_element_id,
            selected_page_slug=payload.selected_page_slug,
        )
        logger.info("Follow-up message dispatched: job=%s", job_id)
    return TaskDispatchedResponse(task_id=task_id, job_id=job_id, status="queued")


@workflow_router.post(
    "/tasks/{task_id}/retry",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_workflow_task(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Retry the last failed or cancelled workflow job using its original inputs."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)
        existing_job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        if not existing_job_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found or expired.",
            )
        previous = AsyncResult(existing_job_id, app=celery_app)
        was_cancelled = bool(await redis_client.get(cancel_key(task_id)))  # type: ignore[misc]
        if not was_cancelled and previous.state not in {"FAILURE", "REVOKED", "IGNORED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only failed or cancelled tasks can be retried.",
            )
        if await redis_client.get(active_key(task_id)):  # type: ignore[misc]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The task is still stopping. Try again shortly.",
            )
        raw_payload = await redis_client.get(job_payload_key(task_id))  # type: ignore[misc]
        try:
            payload = json.loads(raw_payload) if raw_payload else None
        except (TypeError, ValueError):
            payload = None
        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This task cannot be retried because its original request has expired.",
            )

        payload["resume_existing"] = True
        job_id = uuid.uuid4().hex
        await redis_client.delete(cancel_key(task_id))  # type: ignore[misc]
        try:
            run_brand_manager_task.apply_async(kwargs=payload, task_id=job_id)
        except Exception:
            if was_cancelled:
                await redis_client.set(
                    cancel_key(task_id), "1", ex=TASK_TTL_SECONDS
                )  # type: ignore[misc]
            logger.exception("Failed to dispatch workflow retry")
            raise
        await redis_client.set(
            job_payload_key(task_id),
            json.dumps(payload),
            ex=TASK_TTL_SECONDS,
        )
        await redis_client.set(job_key(task_id), job_id, ex=TASK_TTL_SECONDS)  # type: ignore[misc]
        logger.info("Workflow retry dispatched: previous_job=%s job=%s", existing_job_id, job_id)
    return TaskDispatchedResponse(task_id=task_id, job_id=job_id, status="queued")


@workflow_router.post(
    "/tasks/{task_id}/cancel",
    response_model=TaskActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def cancel_workflow_task(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskActionResponse:
    """Request cancellation of a queued or running workflow task."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)
        job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        if not job_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found or expired.",
            )
        if await redis_client.get(cancel_key(task_id)):  # type: ignore[misc]
            return TaskActionResponse(task_id=task_id, status="cancelling")
        task_result = AsyncResult(job_id, app=celery_app)
        if task_result.ready():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This task has already finished.",
            )
        await redis_client.set(cancel_key(task_id), "1", ex=TASK_TTL_SECONDS)  # type: ignore[misc]
        celery_app.control.revoke(job_id, terminate=False)
        logger.info("Workflow cancellation requested: job=%s", job_id)
    return TaskActionResponse(task_id=task_id, status="cancelling")


@workflow_router.delete(
    "/tasks/{task_id}",
    response_model=TaskActionResponse,
)
async def delete_workflow_task(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskActionResponse:
    """Delete a finished or cancelled task and its stored workflow data."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)
        if await redis_client.get(active_key(task_id)):  # type: ignore[misc]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cancel the running task and wait for it to stop before removing it.",
            )
        job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        task_result = AsyncResult(job_id, app=celery_app) if job_id else None
        is_cancelled = bool(await redis_client.get(cancel_key(task_id)))  # type: ignore[misc]
        if not is_cancelled and (task_result is None or not task_result.ready()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cancel a queued or running task before removing it.",
            )

        async with AsyncPostgresSaver.from_conn_string(checkpointer_url) as checkpointer:
            await checkpointer.setup()
            await checkpointer.adelete_thread(task_id)
        if task_result:
            task_result.forget()
        if is_cancelled:
            await redis_client.set(cancel_key(task_id), "deleted", ex=60)  # type: ignore[misc]
        redis_keys = [
            owner_key(task_id),
            meta_key(task_id),
            job_key(task_id),
            job_payload_key(task_id),
            messages_key(task_id),
            f"workflow:events:{task_id}",
            f"workflow:snapshot:{task_id}",
            f"workflow:dlq:{task_id}",
        ]
        if not is_cancelled:
            redis_keys.append(cancel_key(task_id))
        await redis_client.delete(
            *redis_keys
        )  # type: ignore[misc]
        logger.info("Workflow task deleted")
    return TaskActionResponse(task_id=task_id, status="deleted")


@workflow_router.post(
    "/tasks/{task_id}/brand-guideline",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_brand_guideline_form(
    task_id: str,
    payload: BrandGuidelineDecisionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Submit the approval form (approve or request changes) for the brand guideline."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)

        existing_job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        if not existing_job_id:
            logger.warning("Cannot submit brand guideline: task job id not found or expired")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found or expired.",
            )

        prev_job = AsyncResult(existing_job_id, app=celery_app)
        if not prev_job.ready():
            logger.warning(
                "Cannot submit brand guideline: previous job still running (job=%s state=%s)",
                existing_job_id,
                prev_job.state,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A task is already running for this workflow. Wait for it to complete.",
            )

        logger.info(
            "Submitting brand guideline decision: approved=%s answers=%d",
            payload.approved,
            len(payload.answers),
        )
        meta = await load_meta(task_id)
        message = _build_decision_message(payload)
        job_id = await _dispatch_job(
            task_id=task_id,
            user_message=message,
            is_first_turn=False,
            brand_name=str(meta.get("business_name", "")),
            business_niche=str(meta.get("business_type", "")),
            user_prompt=str(meta.get("description", "")),
        )
        logger.info("Brand guideline decision dispatched: job=%s", job_id)
    return TaskDispatchedResponse(task_id=task_id, job_id=job_id, status="queued")


@workflow_router.get(
    "/tasks/{task_id}",
    response_model=TaskPollResponse,
)
async def poll_workflow_task(
    task_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    since: int = 0,
) -> TaskPollResponse:
    """Poll a workflow task. Returns phase, progress, steps, and streamed events."""
    with log_context(user_id=current_user.id, task_id=task_id):
        await _require_task_owner(task_id, current_user.id)

        job_id: str | None = await redis_client.get(job_key(task_id))  # type: ignore[misc]
        if not job_id:
            logger.warning("Cannot poll task: job id not found")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found.",
            )

        task_result = AsyncResult(job_id, app=celery_app)
        state = task_result.state
        info = task_result.info if state in {"PROGRESS", "RETRY", "FAILURE", "SUCCESS"} else None
        logger.debug("Polling task: job=%s celery_state=%s since=%d", job_id, state, since)

        response = await build_poll_response(
            task_id=task_id,
            celery_state=state,
            task_info=info,
            since=since,
        )
        logger.debug(
            "Poll result: job=%s state=%s phase=%s progress=%d steps=%d history=%d",
            job_id,
            response.state,
            response.phase,
            response.progress,
            len(response.steps),
            len(response.history),
        )
        return response
