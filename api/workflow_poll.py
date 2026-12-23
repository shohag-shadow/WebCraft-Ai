import json
import logging
from typing import Any, Literal, Optional

import redis.asyncio as aioredis
from pydantic import BaseModel, Field, ValidationError

from settings import celery_settings

logger = logging.getLogger(__name__)

TASK_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
MAX_RETRIES = celery_settings.MAX_RETRIES

redis_client = aioredis.from_url(celery_settings.WORKFLOW_REDIS_URL, decode_responses=True)


def owner_key(task_id: str) -> str:
    return f"task_owner:{task_id}"


def meta_key(task_id: str) -> str:
    return f"task_meta:{task_id}"


def job_key(task_id: str) -> str:
    return f"task_job:{task_id}"


def job_payload_key(task_id: str) -> str:
    return f"task_job_payload:{task_id}"


def cancel_key(task_id: str) -> str:
    return f"task_cancelled:{task_id}"


def active_key(task_id: str) -> str:
    return f"task_active:{task_id}"


def events_key(task_id: str) -> str:
    return f"workflow:events:{task_id}"


def snapshot_key(task_id: str) -> str:
    return f"workflow:snapshot:{task_id}"


def messages_key(task_id: str) -> str:
    return f"workflow:messages:{task_id}"


WORKFLOW_STEPS: list[dict[str, str]] = [
    {"id": "niche_analyser_node", "label": "Niche analysis", "phase": "research"},
    {"id": "audience_analyser_node", "label": "Audience analysis", "phase": "research"},
    {"id": "competitor_analyser_node", "label": "Competitor analysis", "phase": "research"},
    {"id": "seo_analyser_node", "label": "SEO analysis", "phase": "research"},
    {"id": "brand_guideline_node", "label": "Brand guidelines", "phase": "brand_guideline"},
    {"id": "website_wireframe_node", "label": "Website wireframe", "phase": "site_generation"},
    {"id": "design_system_node", "label": "Design system", "phase": "site_generation"},
    {"id": "content_generator_node", "label": "Website content", "phase": "site_generation"},
    {"id": "shared_components_node", "label": "Shared layout", "phase": "site_generation"},
    {"id": "shared_components_qa_node", "label": "Shared layout QA", "phase": "site_generation"},
    {"id": "website_generator_node", "label": "Website code", "phase": "site_generation"},
    {"id": "qa_reviewer_node", "label": "QA review", "phase": "site_generation"},
]

STEP_IDS = {step["id"] for step in WORKFLOW_STEPS}
SITE_GENERATION_NODES = {
    "website_wireframe_node",
    "design_system_node",
    "content_generator_node",
    "shared_components_node",
    "shared_components_qa_node",
    "website_generator_node",
    "qa_reviewer_node",
}

PHASE_LABELS: dict[str, str] = {
    "queued": "Waiting to start",
    "research": "Researching your market",
    "brand_guideline": "Creating brand guidelines",
    "awaiting_approval": "Brand guidelines ready for review",
    "site_generation": "Generating your website",
    "completed": "Workflow complete",
    "failed": "Workflow failed",
    "cancelled": "Workflow cancelled",
    "cancelling": "Stopping the workflow",
    "retrying": "Retrying after an error",
}


class PollStep(BaseModel):
    id: str
    label: str
    phase: str
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    message: Optional[str] = None
    attempts: int = 0


class TaskBusiness(BaseModel):
    business_name: str = ""
    business_type: str = ""
    description: str = ""


class StructuredManagerResponse(BaseModel):
    intent: Literal["answer", "website_updated", "pick_element", "edit_failed"]
    message: str


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: Optional[float] = None
    action: Optional[Literal["pick_element"]] = None
    manager_response: Optional[StructuredManagerResponse] = None
    selected_element_id: Optional[str] = None
    selected_page_slug: Optional[str] = None


class TaskPollResponse(BaseModel):
    task_id: str
    job_id: Optional[str] = None
    state: str
    phase: str
    phase_label: str
    progress: int = 0
    message: str
    steps: list[PollStep] = Field(default_factory=list)
    latest_event: Optional[dict[str, Any]] = None
    history: list[dict[str, Any]] = Field(default_factory=list)
    chat_messages: list[ChatMessage] = Field(default_factory=list)
    brand_guideline: Optional[dict[str, Any]] = None
    approval_questions: list[dict[str, Any]] = Field(default_factory=list)
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = MAX_RETRIES
    business: TaskBusiness = Field(default_factory=TaskBusiness)
    created_at: Optional[str] = None


async def load_history(task_id: str) -> list[dict[str, Any]]:
    raw_events = await redis_client.lrange(events_key(task_id), 0, -1)  # type: ignore[misc]
    history: list[dict[str, Any]] = []
    for raw in raw_events:
        try:
            event = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("Skipping malformed workflow event in Redis events list")
            continue
        if isinstance(event, dict):
            history.append(event)
    return history


async def load_chat_messages(task_id: str) -> list[ChatMessage]:
    raw_messages = await redis_client.lrange(messages_key(task_id), 0, -1)  # type: ignore[misc]
    messages: list[ChatMessage] = []
    for raw in raw_messages:
        try:
            item = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("Skipping malformed chat message in Redis messages list")
            continue
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            logger.warning("Skipping invalid chat message: role=%r", role)
            continue
        created = item.get("created_at")
        raw_manager_response = item.get("manager_response")
        manager_response = None
        if isinstance(raw_manager_response, dict):
            try:
                manager_response = StructuredManagerResponse.model_validate(
                    raw_manager_response
                )
            except ValidationError:
                logger.warning("Ignoring invalid structured manager response in chat")
        messages.append(
            ChatMessage(
                role=role,
                content=content,
                created_at=float(created) if isinstance(created, (int, float)) else None,
                action=(
                    item.get("action")
                    if item.get("action") in {"pick_element"}
                    else None
                ),
                manager_response=manager_response,
                selected_element_id=(
                    item.get("selected_element_id")
                    if isinstance(item.get("selected_element_id"), str)
                    else None
                ),
                selected_page_slug=(
                    item.get("selected_page_slug")
                    if isinstance(item.get("selected_page_slug"), str)
                    else None
                ),
            )
        )
    return messages


async def load_snapshot(task_id: str) -> Optional[dict[str, Any]]:
    raw = await redis_client.get(snapshot_key(task_id))  # type: ignore[misc]
    if not raw:
        return None
    try:
        snapshot = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("Workflow snapshot in Redis is not valid JSON")
        return None
    return snapshot if isinstance(snapshot, dict) else None


async def load_meta(task_id: str) -> dict[str, Any]:
    raw = await redis_client.get(meta_key(task_id))  # type: ignore[misc]
    if not raw:
        return {}
    try:
        meta = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("Task metadata in Redis is not valid JSON")
        return {}
    return meta if isinstance(meta, dict) else {}


SNAPSHOT_STEP_FIELDS: dict[str, str] = {
    "niche_analyser_node": "industry_characteristics",
    "audience_analyser_node": "audience_analysis",
    "competitor_analyser_node": "competitor_analysis",
    "seo_analyser_node": "seo_analysis",
    "brand_guideline_node": "brand_guideline",
    "website_wireframe_node": "website_wireframe",
    "design_system_node": "design_system",
    "content_generator_node": "website_content",
    "shared_components_node": "shared_components",
    "shared_components_qa_node": "shared_qa_report",
    "website_generator_node": "generated_website",
    "qa_reviewer_node": "qa_report",
}


def _build_steps(
    history: list[dict[str, Any]],
    snapshot: Optional[dict[str, Any]] = None,
) -> list[PollStep]:
    status_by_node: dict[str, str] = {}
    message_by_node: dict[str, str] = {}
    attempts_by_node: dict[str, int] = {}

    for event in history:
        node = event.get("node")
        if node not in STEP_IDS:
            continue
        status = event.get("status")
        if status == "started":
            status_by_node[node] = "running"
            attempts_by_node[node] = attempts_by_node.get(node, 0) + 1
        elif status == "completed":
            status_by_node[node] = "completed"
        elif status == "failed":
            status_by_node[node] = "failed"
        if isinstance(event.get("message"), str):
            message_by_node[node] = event["message"]

    steps: list[PollStep] = []
    for definition in WORKFLOW_STEPS:
        node_id = definition["id"]
        status = status_by_node.get(node_id, "pending")
        if status == "pending" and snapshot:
            field_name = SNAPSHOT_STEP_FIELDS.get(node_id)
            if field_name and snapshot.get(field_name):
                status = "completed"
        steps.append(
            PollStep(
                id=node_id,
                label=definition["label"],
                phase=definition["phase"],
                status=status,  # type: ignore[arg-type]
                message=message_by_node.get(node_id),
                attempts=attempts_by_node.get(node_id, 0),
            )
        )
    return steps


def _latest_active_phase(
    history: list[dict[str, Any]],
    celery_state: str,
    snapshot: Optional[dict[str, Any]],
) -> tuple[str, str]:
    """Return (state, phase) based on Celery state, events, and snapshot."""
    if celery_state in {"PENDING", "RECEIVED"}:
        return "queued", "queued"
    if celery_state == "FAILURE":
        return "failed", "failed"

    last_node_event: Optional[dict[str, Any]] = None
    for event in reversed(history):
        if event.get("node") in STEP_IDS:
            last_node_event = event
            break

    has_site_events = any(event.get("node") in SITE_GENERATION_NODES for event in history)
    brand_done = any(
        event.get("node") == "brand_guideline_node" and event.get("status") == "completed"
        for event in history
    )
    website = (snapshot or {}).get("generated_website") or {}
    has_website = isinstance(website, dict) and (
        bool(website.get("html"))
        or any(isinstance(page, str) and page for page in website.get("pages") or [])
    )
    if snapshot and snapshot.get("brand_guideline"):
        brand_done = True
    if has_website:
        has_site_events = True

    if celery_state == "RETRY":
        if has_site_events:
            return "retrying", "site_generation"
        if last_node_event:
            phase = next(
                (step["phase"] for step in WORKFLOW_STEPS if step["id"] == last_node_event.get("node")),
                "research",
            )
            return "retrying", phase
        return "retrying", "research"

    if celery_state in {"PROGRESS", "STARTED"}:
        if has_site_events:
            return "running", "site_generation"
        if last_node_event:
            phase = next(
                (step["phase"] for step in WORKFLOW_STEPS if step["id"] == last_node_event.get("node")),
                "research",
            )
            return "running", phase
        return "running", "research"

    if celery_state == "SUCCESS":
        approved = bool(snapshot and snapshot.get("brand_guideline_approved"))
        questions = (snapshot or {}).get("approval_questions") or []
        if has_site_events:
            return "completed", "completed"
        if brand_done and questions and not approved:
            return "awaiting_approval", "awaiting_approval"
        if brand_done and not approved:
            return "awaiting_approval", "awaiting_approval"
        return "completed", "completed"

    return "queued", "queued"


async def build_poll_response(
    task_id: str,
    celery_state: str,
    task_info: Any,
    since: int = 0,
) -> TaskPollResponse:
    history = await load_history(task_id)
    chat_messages = await load_chat_messages(task_id)
    snapshot = await load_snapshot(task_id)
    meta = await load_meta(task_id)
    job_id = await redis_client.get(job_key(task_id))  # type: ignore[misc]
    cancelled = bool(await redis_client.get(cancel_key(task_id)))  # type: ignore[misc]
    stopping = bool(await redis_client.get(active_key(task_id)))  # type: ignore[misc]

    steps = _build_steps(history, snapshot)
    if cancelled:
        state_name, phase = (
            ("cancelling", "cancelling") if stopping else ("cancelled", "cancelled")
        )
    else:
        state_name, phase = _latest_active_phase(history, celery_state, snapshot)
    if state_name == "running":
        # Mark the first pending step as running when the worker just started.
        if not any(step.status == "running" for step in steps):
            for step in steps:
                if step.status == "pending":
                    step.status = "running"
                    break

    completed_count = sum(1 for step in steps if step.status == "completed")
    running_count = sum(1 for step in steps if step.status == "running")
    progress = int(round((completed_count + running_count * 0.5) / len(steps) * 100))
    if state_name == "awaiting_approval":
        progress = max(progress, 50)
    if state_name in {"completed", "failed"}:
        progress = 100 if state_name == "completed" else progress

    latest_event = history[-1] if history else None
    job_events = [
        event
        for event in history
        if not job_id or not event.get("job_id") or event.get("job_id") == job_id
    ]

    error: Optional[str] = None
    retry_count = 0
    if isinstance(task_info, dict):
        if task_info.get("error"):
            error = str(task_info["error"])
        if isinstance(task_info.get("attempt"), int):
            retry_count = task_info["attempt"]
    elif task_info and celery_state == "FAILURE":
        error = str(task_info)

    for event in job_events:
        status = event.get("status")
        if status == "retrying":
            attempt = event.get("attempt")
            retry_count = max(retry_count, attempt if isinstance(attempt, int) else 1)
            if not error and event.get("error"):
                error = str(event["error"])
        elif status == "failed":
            attempt = event.get("attempt")
            if isinstance(attempt, int):
                retry_count = max(retry_count, attempt)
            if not error and event.get("error"):
                error = str(event["error"])

    if state_name == "awaiting_approval":
        message = "Your brand guidelines are ready. Review them and answer the questions below."
    elif state_name == "queued":
        message = "Your task is queued and will start shortly."
    elif state_name == "retrying":
        message = (
            error
            or (isinstance(task_info, dict) and str(task_info.get("error", "")))
            or "Something went wrong. Retrying..."
        )
    elif state_name == "failed":
        message = error or "The workflow failed after all retry attempts."
    elif state_name == "cancelled":
        message = "The workflow was cancelled."
    elif state_name == "cancelling":
        message = "Stopping the workflow..."
    elif state_name == "completed":
        message = "The workflow completed successfully."
    elif latest_event and isinstance(latest_event.get("message"), str):
        message = latest_event["message"]
    else:
        message = PHASE_LABELS.get(phase, "Working...")

    retry_count = min(retry_count, MAX_RETRIES)

    filtered_history: list[dict[str, Any]] = []
    for event in history:
        try:
            index = int(event.get("index", 0))
        except (TypeError, ValueError):
            continue
        if index >= since:
            filtered_history.append(event)

    brand_guideline = None
    approval_questions: list[dict[str, Any]] = []
    result: Optional[dict[str, Any]] = None
    if snapshot:
        brand_guideline = snapshot.get("brand_guideline") or None
        approval_questions = snapshot.get("approval_questions") or []
        result = snapshot
    if state_name == "awaiting_approval" or state_name == "completed":
        if not snapshot and isinstance(task_info, dict):
            result = task_info

    return TaskPollResponse(
        task_id=task_id,
        job_id=job_id,
        state=state_name,
        phase=phase,
        phase_label=PHASE_LABELS.get(phase, phase.replace("_", " ").title()),
        progress=progress,
        message=message,
        steps=steps,
        latest_event=latest_event,
        history=filtered_history,
        chat_messages=chat_messages,
        brand_guideline=brand_guideline,
        approval_questions=approval_questions,
        result=result,
        error=error,
        retry_count=retry_count,
        max_retries=MAX_RETRIES,
        business=TaskBusiness(
            business_name=str(meta.get("business_name", "")),
            business_type=str(meta.get("business_type", "")),
            description=str(meta.get("description", "")),
        ),
        created_at=meta.get("created_at"),
    )
