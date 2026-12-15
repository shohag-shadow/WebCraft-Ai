import asyncio
from typing import Any
from celery import Celery

from agent.manager import manager_agent
from settings import celery_settings

celery_app = Celery(
    "brand_strategy_worker",
    broker=celery_settings.CELERY_BROKER_URL,
    backend=celery_settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
)


async def _execute_manager_stream(
    task_instance: Any,
    thread_id: str,
    user_message: str,
    is_first_turn: bool = False,
) -> dict[str, Any]:
    config: Any = {"configurable": {"thread_id": thread_id}}
    inputs: dict[str, Any] = {
        "messages": [{"role": "user", "content": user_message}],
    }
    if is_first_turn:
        inputs["brand_guideline_approved"] = False

    custom_logs: list[dict[str, Any]] = []
    final_state: dict[str, Any] = {}

    async for namespace, mode, chunk in manager_agent.astream(
        inputs,  # type: ignore
        config=config,
        stream_mode=["custom", "values"],
        subgraphs=True,
    ):
        if mode == "custom":
            custom_logs.append(chunk)  # type: ignore
            task_instance.update_state(
                state="PROGRESS",
                meta={
                    "latest_event": chunk,
                    "history": custom_logs,
                },
            )
        elif mode == "values" and not namespace:
            final_state = chunk  # type: ignore

    messages = final_state.get("messages", [])
    final_reply = messages[-1].content if messages else ""

    return {
        "status": "completed",
        "history": custom_logs,
        "reply": final_reply,
        "brand_guideline": final_state.get("brand_guideline", {}),
        "website_wireframe": final_state.get("website_wireframe", {}),
    }


@celery_app.task(bind=True, name="run_brand_manager_task")
def run_brand_manager_task(
    self,
    thread_id: str,
    user_message: str,
    is_first_turn: bool = False,
) -> dict[str, Any]:
    return asyncio.run(
        _execute_manager_stream(
            task_instance=self,
            thread_id=thread_id,
            user_message=user_message,
            is_first_turn=is_first_turn,
        )
    )
