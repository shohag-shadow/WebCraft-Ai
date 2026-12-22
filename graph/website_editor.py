import json
import logging
from typing import Any, TypedDict

from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from agent.editor_qa import review_edited_page
from agent.models import (
    better_api_key_middleware,
    better_model,
    fallback_1,
    fallback_2,
    main_model,
)
from agent.runtime import run_agent_call
from agent.website_editor import (
    EDITOR_SYSTEM_PROMPT,
    EDITOR_USER_PROMPT,
    WebsiteEditorDecision,
    WebsiteEditorResult,
    _build_editor_tools,
)
from tools.beautiful_soup import ensure_wireframe_section_ids

logger = logging.getLogger(__name__)
MAX_EDITOR_ATTEMPTS = 2


class WebsiteEditorState(TypedDict, total=False):
    user_prompt: str
    section_id: str | None
    brand_name: str
    website_wireframe: dict[str, Any]
    design_system: dict[str, Any]
    shared_components: dict[str, Any]
    website_content: dict[str, Any]
    page_specs: list[dict[str, Any]]
    page_context: list[dict[str, Any]]
    pages: list[str]
    decision: dict[str, Any]
    edit_attempts: int
    touched_page_indices: list[int]
    qa_attempts: int
    qa_passed: bool
    qa_report: dict[str, Any]
    result: dict[str, Any]


async def editor_agent_node(state: WebsiteEditorState) -> dict[str, Any]:
    """Run one structured editing attempt against isolated working page copies."""
    pages_before = list(state.get("pages") or [])
    editor_tools, working_pages = _build_editor_tools(pages_before)
    editor_agent = create_agent(
        model=better_model,
        system_prompt=EDITOR_SYSTEM_PROMPT,
        tools=editor_tools,
        response_format=WebsiteEditorDecision,
        middleware=[
            ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
            better_api_key_middleware,
        ],
    )
    attempt = int(state.get("edit_attempts", 0) or 0) + 1
    prompt = EDITOR_USER_PROMPT.format(
        brand_name=state.get("brand_name", ""),
        user_prompt=state.get("user_prompt", ""),
        section_id=state.get("section_id") or "not provided",
        website_wireframe=json.dumps(state.get("website_wireframe") or {}, default=str),
        design_system=json.dumps(state.get("design_system") or {}, default=str),
        shared_components=json.dumps(state.get("shared_components") or {}, default=str),
        website_content=json.dumps(state.get("website_content") or {}, default=str),
        page_context=json.dumps(state.get("page_context") or [], default=str),
        qa_feedback=json.dumps(state.get("qa_report") or {}, default=str),
    )
    result = await run_agent_call(
        editor_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name=f"website_editor_agent[attempt-{attempt}]",
    )
    decision: WebsiteEditorDecision = result["structured_response"]
    changed_indices = [
        index
        for index, (before, after) in enumerate(zip(pages_before, working_pages))
        if before != after
    ]

    if decision.status == "needs_clarification":
        if not decision.clarification_question:
            raise ValueError(
                "Website editor requested clarification without providing a question."
            )
        if changed_indices:
            logger.warning(
                "Discarding uncommitted editor tool changes because clarification is required"
            )
        working_pages = pages_before
        changed_indices = []
    elif decision.status == "no_change" or not changed_indices:
        if changed_indices:
            logger.warning(
                "Discarding editor tool changes because the structured result was not updated"
            )
        working_pages = pages_before
        changed_indices = []
        if decision.status == "updated":
            decision = WebsiteEditorDecision(
                status="no_change",
                summary="The editor did not produce any HTML changes.",
            )

    touched = set(state.get("touched_page_indices") or [])
    touched.update(changed_indices)
    return {
        "pages": working_pages,
        "decision": decision.model_dump(),
        "edit_attempts": attempt,
        "touched_page_indices": sorted(touched),
    }


async def editor_qa_node(state: WebsiteEditorState) -> dict[str, Any]:
    """Run structure and editor-specific page QA inside the editing subgraph."""
    writer = get_stream_writer()
    pages = list(state.get("pages") or [])
    page_specs = state.get("page_specs") or []
    touched = state.get("touched_page_indices") or []
    page_reports: dict[str, Any] = {}
    errors: list[dict[str, Any]] = []

    writer(
        {
            "node": "website_editor_qa_node",
            "status": "started",
            "message": "Validating the edited pages...",
        }
    )
    for index in touched:
        spec = page_specs[index]
        blueprint = spec["blueprint"]
        html, structure_report = ensure_wireframe_section_ids(
            pages[index],
            blueprint,
        )
        pages[index] = html
        if structure_report["passed"]:
            report = await review_edited_page(
                user_prompt=state.get("user_prompt", ""),
                editor_summary=str((state.get("decision") or {}).get("summary", "")),
                all_pages=spec["all_pages"],
                page_name=spec["page_name"],
                page_slug=spec["slug"],
                page_file_name=spec["file_name"],
                page_wireframe=blueprint,
                design_system=state.get("design_system") or {},
                shared_components=state.get("shared_components") or {},
                page_content=spec["copy"],
                page_html=html,
            )
        else:
            report = {
                "passed": False,
                "score": 0,
                "summary": "The edit did not preserve the page's wireframe section structure.",
                "errors": [
                    {
                        "severity": "major",
                        "location": "wireframe section structure",
                        "description": message,
                        "fix_instruction": (
                            "Restore one top-level <section> inside <main> for each "
                            "wireframe section, in wireframe order."
                        ),
                    }
                    for message in structure_report["errors"]
                ],
            }
        report["section_id_qa"] = structure_report
        page_reports[spec["slug"]] = report
        errors.extend(
            {"page": spec["slug"], **error}
            for error in report.get("errors", [])
            if isinstance(error, dict)
        )

    passed = bool(touched) and all(
        bool(report.get("passed")) for report in page_reports.values()
    )
    qa_report = {
        "passed": passed,
        "pages": page_reports,
        "errors": errors,
        "summary": (
            "Editor QA passed for all changed pages."
            if passed
            else "Editor QA found issues in the requested edit."
        ),
    }
    attempt = int(state.get("qa_attempts", 0) or 0) + 1
    writer(
        {
            "node": "website_editor_qa_node",
            "status": "completed" if passed else "failed",
            "message": qa_report["summary"],
            "data": {"qa_report": qa_report},
        }
    )
    return {
        "pages": pages,
        "qa_report": qa_report,
        "qa_passed": passed,
        "qa_attempts": attempt,
    }


def route_after_editor_agent(state: WebsiteEditorState) -> str:
    decision = state.get("decision") or {}
    if decision.get("status") == "updated" and state.get("touched_page_indices"):
        return "editor_qa_node"
    return "editor_result_node"


def route_after_editor_qa(state: WebsiteEditorState) -> str:
    if (
        state.get("qa_passed")
        or int(state.get("edit_attempts", 0) or 0) >= MAX_EDITOR_ATTEMPTS
    ):
        return "editor_result_node"
    return "editor_agent_node"


async def editor_result_node(state: WebsiteEditorState) -> dict[str, Any]:
    decision = WebsiteEditorDecision.model_validate(state.get("decision") or {})
    qa_report = state.get("qa_report") or {}
    if decision.status == "needs_clarification":
        status = "needs_clarification"
    elif decision.status == "updated" and qa_report.get("passed"):
        status = "updated"
    elif qa_report and not qa_report.get("passed"):
        status = "qa_failed"
    else:
        status = "no_change"

    summary = decision.summary
    if status == "qa_failed":
        summary = (
            "The requested edit did not pass editor QA after one repair attempt. "
            "No changes were saved. "
            + str(qa_report.get("summary") or "")
        )
    return {
        "result": WebsiteEditorResult(
            status=status,
            summary=summary,
            clarification_question=decision.clarification_question,
            changed_page_numbers=[
                index + 1
                for index in (state.get("touched_page_indices") or [])
            ]
            if status == "updated"
            else [],
            qa_report=qa_report,
        ).model_dump(),
    }


def build_website_editor_graph():
    builder = StateGraph(WebsiteEditorState)
    builder.add_node("editor_agent_node", editor_agent_node)
    builder.add_node("editor_qa_node", editor_qa_node)
    builder.add_node("editor_result_node", editor_result_node)
    builder.add_edge(START, "editor_agent_node")
    builder.add_conditional_edges(
        "editor_agent_node",
        route_after_editor_agent,
        {
            "editor_qa_node": "editor_qa_node",
            "editor_result_node": "editor_result_node",
        },
    )
    builder.add_conditional_edges(
        "editor_qa_node",
        route_after_editor_qa,
        {
            "editor_agent_node": "editor_agent_node",
            "editor_result_node": "editor_result_node",
        },
    )
    builder.add_edge("editor_result_node", END)
    return builder.compile()
