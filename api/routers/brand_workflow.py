import uuid
from typing import Annotated, Any, Optional
import redis.asyncio as aioredis
from celery.result import AsyncResult
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.routers.auth import get_current_user
from database.schemas.user import User
from services.celery import celery_app, run_brand_manager_task

workflow_router = APIRouter(prefix="/workflow", tags=["workflow"])

redis_client = aioredis.from_url("redis://localhost:6379/1", decode_responses=True)
THREAD_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


class CreateThreadRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Initial brand and website strategy prompt.")


class ContinueThreadRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Follow-up feedback or approval message.")


class TaskDispatchedResponse(BaseModel):
    thread_id: str
    task_id: str
    status: str = "queued"


class ThreadPollResponse(BaseModel):
    thread_id: str
    task_id: str
    state: str
    latest_event: Optional[dict[str, Any]] = None
    history: list[dict[str, Any]] = Field(default_factory=list)
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None


def _build_thread_id(user_id: int) -> str:
    return f"user-{user_id}-{uuid.uuid4().hex}"


def _verify_thread_ownership(thread_id: str, user_id: int) -> None:
    expected_prefix = f"user-{user_id}-"
    if not thread_id.startswith(expected_prefix):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this thread.",
        )


@workflow_router.post(
    "/threads",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_workflow_thread(
    payload: CreateThreadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Create a new workflow thread and dispatch the initial analysis Celery task."""
    thread_id = _build_thread_id(current_user.id)

    task = run_brand_manager_task.delay(
        thread_id=thread_id,
        user_message=payload.prompt,
        is_first_turn=True,
    )
    task_id = str(task.id)

    await redis_client.set(f"thread_task:{thread_id}", task_id, ex=THREAD_TTL_SECONDS)

    return TaskDispatchedResponse(
        thread_id=thread_id,
        task_id=task_id,
        status="queued",
    )


@workflow_router.post(
    "/threads/{thread_id}/messages",
    response_model=TaskDispatchedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_thread_message(
    thread_id: str,
    payload: ContinueThreadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> TaskDispatchedResponse:
    """Send a follow-up message (refinement or brand guideline approval) to an existing thread."""
    _verify_thread_ownership(thread_id, current_user.id)

    existing_task_id: str | None = await redis_client.get(f"thread_task:{thread_id}") #type: ignore
    if not existing_task_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found or expired.",
        )

    prev_task = AsyncResult(existing_task_id, app=celery_app)
    if not prev_task.ready():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A task is already running for this thread. Wait for it to complete.",
        )

    task = run_brand_manager_task.delay(
        thread_id=thread_id,
        user_message=payload.message,
        is_first_turn=False,
    )
    task_id = str(task.id)

    await redis_client.set(f"thread_task:{thread_id}", task_id, ex=THREAD_TTL_SECONDS)

    return TaskDispatchedResponse(
        thread_id=thread_id,
        task_id=task_id,
        status="queued",
    )


@workflow_router.get(
    "/threads/{thread_id}",
    response_model=ThreadPollResponse,
)
async def poll_workflow_thread(
    thread_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    since: int = 0,
) -> ThreadPollResponse:
    """
    Poll the active task for a thread using its `thread_id`.
    Optional query param `since` returns only events from index `since` onward.
    """
    _verify_thread_ownership(thread_id, current_user.id)

    task_id: str | None = await redis_client.get(f"thread_task:{thread_id}") #type: ignore
    if not task_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found.",
        )

    task_result = AsyncResult(task_id, app=celery_app)
    state = task_result.state

    if state == "PROGRESS" and isinstance(task_result.info, dict):
        full_history = task_result.info.get("history", [])
        return ThreadPollResponse(
            thread_id=thread_id,
            task_id=task_id,
            state=state,
            latest_event=task_result.info.get("latest_event"),
            history=full_history[since:],
        )

    if state == "SUCCESS":
        output = task_result.result or {}
        full_history = output.get("history", [])
        return ThreadPollResponse(
            thread_id=thread_id,
            task_id=task_id,
            state=state,
            latest_event=full_history[-1] if full_history else None,
            history=full_history[since:],
            result=output,
        )

    if state == "FAILURE":
        return ThreadPollResponse(
            thread_id=thread_id,
            task_id=task_id,
            state=state,
            error=str(task_result.info),
        )

    return ThreadPollResponse(
        thread_id=thread_id,
        task_id=task_id,
        state=state,
    )
