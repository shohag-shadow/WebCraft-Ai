"""Per-page website generation and QA repair subgraph.

The execution graph fans out one call of this subgraph per page with LangGraph
Send, so all pages run in parallel. Inside one page, the subgraph runs:
generate -> QA -> (repair loop if QA fails) -> result.
"""

import logging
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import StateGraph, START, END

from agent.qa_reviewer import review_page
from agent.website_generator import generate_page_html
from tools.beautiful_soup import ensure_wireframe_section_ids

logger = logging.getLogger(__name__)
# Per-page: one generation and one QA call normally; at most one repair cycle.
MAX_GENERATION_ATTEMPTS = 2
MAX_QA_ATTEMPTS = 2


class PagePipelineState(TypedDict, total=False):
    # Page inputs (from the execution graph Send payload)
    brand_name: str
    user_prompt: str
    brand_guideline: dict[str, Any]
    design_system: dict[str, Any]
    shared_components: dict[str, Any]
    all_pages: list[dict[str, Any]]
    page_name: str
    page_slug: str
    page_file_name: str
    page_order: int
    page_wireframe: dict[str, Any]
    page_content: dict[str, Any]
    global_content: dict[str, Any]
    existing_html: str
    qa_first: bool

    # Internal page state (names do not clash with execution state keys)
    page_html: str
    page_generate_error: str
    page_qa_error: str
    page_qa_report: dict[str, Any]
    page_qa_passed: bool
    page_generate_attempts: int
    page_qa_attempts: int
    page_structure_report: dict[str, Any]

    # Result merged into the parent execution state
    page_results: list[dict[str, Any]]


class PagePipelineOutput(TypedDict):
    """Only the page result is exposed to the parent execution graph."""

    page_results: list[dict[str, Any]]


def route_page_start(state: PagePipelineState) -> str:
    """Run deterministic section-ID QA before reviewing generated or existing HTML."""
    if state.get("qa_first") and state.get("existing_html"):
        return "page_structure_qa_node"
    return "page_generate_node"


def route_after_page_generate(state: PagePipelineState) -> str:
    """Continue after a successful generation, retry after a failure, or stop."""
    if not state.get("page_generate_error"):
        return "page_structure_qa_node"
    if int(state.get("page_generate_attempts", 0) or 0) >= MAX_GENERATION_ATTEMPTS:
        return "page_result_node"
    return "page_generate_node"


def route_after_page_qa(state: PagePipelineState) -> str:
    """Stop when QA passes or a limit is reached; else repair."""
    if state.get("page_qa_passed"):
        return "page_result_node"
    if state.get("page_qa_error"):
        return "page_result_node"
    if int(state.get("page_qa_attempts", 0) or 0) >= MAX_QA_ATTEMPTS:
        return "page_result_node"
    if int(state.get("page_generate_attempts", 0) or 0) >= MAX_GENERATION_ATTEMPTS:
        return "page_result_node"
    return "page_generate_node"


async def page_generate_node(state: PagePipelineState) -> dict[str, Any]:
    """Generate the HTML for this one page."""
    writer = get_stream_writer()
    page_slug = state.get("page_slug", "")
    page_name = state.get("page_name", "")
    qa_attempts = int(state.get("page_qa_attempts", 0) or 0)
    attempt = int(state.get("page_generate_attempts", 0) or 0) + 1

    writer(
        {
            "node": "website_generator_node",
            "status": "started",
            "message": (
                f"Generating code for page '{page_name}' "
                f"(attempt {attempt}/{MAX_GENERATION_ATTEMPTS})..."
            ),
            "page": page_slug,
        }
    )
    try:
        html = await generate_page_html(
            brand_name=state.get("brand_name", ""),
            user_prompt=state.get("user_prompt", ""),
            brand_guideline=state.get("brand_guideline", {}),
            design_system=state.get("design_system", {}),
            shared_components=state.get("shared_components", {}),
            all_pages=state.get("all_pages", []),
            page_name=page_name,
            page_slug=page_slug,
            page_file_name=state.get("page_file_name", ""),
            page_wireframe=state.get("page_wireframe", {}),
            page_content=state.get("page_content", {}),
            global_content=state.get("global_content", {}),
            existing_html=state.get("page_html") or state.get("existing_html", ""),
            qa_report=state.get("page_qa_report") if qa_attempts > 0 else None,
        )
    except Exception as exc:
        logger.exception("Website generator failed for page '%s'", page_slug)
        writer(
            {
                "node": "website_generator_node",
                "status": "failed",
                "message": f"Website code failed for '{page_name}': {exc}",
                "error": f"{type(exc).__name__}: {exc}",
                "page": page_slug,
            }
        )
        return {
            "page_generate_error": f"{type(exc).__name__}: {exc}",
            "page_generate_attempts": attempt,
        }

    writer(
        {
            "node": "website_generator_node",
            "status": "completed",
            "message": (
                f"Website code generated for page '{page_name}' "
                f"(attempt {attempt}/{MAX_GENERATION_ATTEMPTS})."
            ),
            "page": page_slug,
        }
    )
    return {
        "page_html": html,
        "page_generate_error": "",
        "page_generate_attempts": attempt,
    }


async def page_structure_qa_node(state: PagePipelineState) -> dict[str, Any]:
    """Assign wireframe IDs and report section structure mismatches deterministically."""
    writer = get_stream_writer()
    page_slug = state.get("page_slug", "")
    page_name = state.get("page_name", "")
    html = state.get("page_html") or state.get("existing_html", "")
    writer(
        {
            "node": "section_id_qa_node",
            "status": "started",
            "message": f"Checking wireframe section IDs for page '{page_name}'...",
            "page": page_slug,
        }
    )
    updated_html, report = ensure_wireframe_section_ids(
        html,
        state.get("page_wireframe", {}),
    )
    writer(
        {
            "node": "section_id_qa_node",
            "status": "completed",
            "message": (
                f"Section ID QA {'PASSED' if report['passed'] else 'FAILED'} "
                f"for page '{page_name}'."
            ),
            "page": page_slug,
            "data": {"section_id_report": report},
        }
    )
    return {
        "page_html": updated_html,
        "page_structure_report": report,
    }


async def page_qa_node(state: PagePipelineState) -> dict[str, Any]:
    """Run QA on this one page and record the attempt count."""
    writer = get_stream_writer()
    page_slug = state.get("page_slug", "")
    page_name = state.get("page_name", "")
    attempt = int(state.get("page_qa_attempts", 0) or 0) + 1
    html = state.get("page_html") or state.get("existing_html", "")

    writer(
        {
            "node": "qa_reviewer_node",
            "status": "started",
            "message": (
                f"Running QA on page '{page_name}' "
                f"(attempt {attempt}/{MAX_QA_ATTEMPTS})..."
            ),
            "page": page_slug,
        }
    )
    try:
        report = await review_page(
            all_pages=state.get("all_pages", []),
            page_name=page_name,
            page_slug=page_slug,
            page_file_name=state.get("page_file_name", ""),
            page_wireframe=state.get("page_wireframe", {}),
            design_system=state.get("design_system", {}),
            shared_components=state.get("shared_components", {}),
            page_content=state.get("page_content", {}),
            page_html=html,
        )
    except Exception as exc:
        logger.exception("QA review failed for page '%s'", page_slug)
        error = f"{type(exc).__name__}: {exc}"
        writer(
            {
                "node": "qa_reviewer_node",
                "status": "failed",
                "message": f"QA review failed for '{page_name}': {exc}",
                "error": error,
                "page": page_slug,
            }
        )
        return {
            "page_qa_error": error,
            "page_qa_passed": False,
            "page_qa_attempts": attempt,
        }

    structure_report = state.get("page_structure_report") or {}
    structure_errors = structure_report.get("errors") or []
    if structure_errors:
        report["errors"] = [
            *report.get("errors", []),
            *[
                {
                    "severity": "major",
                    "location": "wireframe section structure",
                    "description": error,
                    "fix_instruction": (
                        "Render exactly one top-level <section> inside <main> for each "
                        "wireframe section, in wireframe order, and preserve each section_id."
                    ),
                }
                for error in structure_errors
            ],
        ]
    report["section_id_qa"] = structure_report
    passed = bool(report.get("passed")) and bool(structure_report.get("passed", True))
    report["passed"] = passed
    writer(
        {
            "node": "qa_reviewer_node",
            "status": "completed",
            "message": (
                f"QA {'PASSED' if passed else 'FAILED'} for page '{page_name}' "
                f"(attempt {attempt}/{MAX_QA_ATTEMPTS}, score {report.get('score', 0)}/100)."
            ),
            "page": page_slug,
            "data": {"qa_report": report},
        }
    )
    if not passed:
        logger.warning(
            "QA failed for page '%s' on attempt %d/%d: errors=%d",
            page_slug,
            attempt,
            MAX_QA_ATTEMPTS,
            len(report.get("errors") or []),
        )
    return {
        "page_html": html,
        "page_qa_report": report,
        "page_qa_passed": passed,
        "page_qa_attempts": attempt,
    }


async def page_result_node(state: PagePipelineState) -> dict[str, Any]:
    """Return this page's final result to the parent execution graph."""
    page_slug = state.get("page_slug", "")
    html = state.get("page_html") or state.get("existing_html", "")
    report = state.get("page_qa_report") or {}
    passed = bool(state.get("page_qa_passed"))
    generate_attempts = int(state.get("page_generate_attempts", 0) or 0)
    qa_attempts = int(state.get("page_qa_attempts", 0) or 0)

    error = state.get("page_generate_error") or state.get("page_qa_error") or ""
    failed = bool(error) or not str(html).strip()
    if failed:
        passed = False
        error = error or f"No HTML was generated for page '{state.get('page_name', '')}'."
    logger.info(
        "Page pipeline finished: page=%s passed=%s failed=%s generate_attempts=%d qa_attempts=%d html_chars=%d",
        page_slug,
        passed,
        failed,
        generate_attempts,
        qa_attempts,
        len(html),
    )
    return {
        "page_results": [
            {
                "slug": page_slug,
                "order": int(state.get("page_order", 0) or 0),
                "page_name": state.get("page_name", ""),
                "file_name": state.get("page_file_name", ""),
                "html": html,
                "qa_report": report,
                "qa_passed": passed,
                "failed": failed,
                "error": error,
                "qa_attempts": qa_attempts,
                "generate_attempts": generate_attempts,
            }
        ]
    }


def build_page_pipeline_graph(checkpointer=None):
    """Build the per-page generate + QA subgraph."""
    builder = StateGraph(
        PagePipelineState,
        input_schema=PagePipelineState,
        output_schema=PagePipelineOutput,
    )

    builder.add_node("page_generate_node", page_generate_node)
    builder.add_node("page_structure_qa_node", page_structure_qa_node)
    builder.add_node("page_qa_node", page_qa_node)
    builder.add_node("page_result_node", page_result_node)

    builder.add_conditional_edges(
        START,
        route_page_start,
        {
            "page_generate_node": "page_generate_node",
            "page_structure_qa_node": "page_structure_qa_node",
        },
    )
    builder.add_conditional_edges(
        "page_generate_node",
        route_after_page_generate,
        {
            "page_generate_node": "page_generate_node",
            "page_structure_qa_node": "page_structure_qa_node",
            "page_result_node": "page_result_node",
        },
    )
    builder.add_edge("page_structure_qa_node", "page_qa_node")
    builder.add_conditional_edges(
        "page_qa_node",
        route_after_page_qa,
        {
            "page_generate_node": "page_generate_node",
            "page_result_node": "page_result_node",
        },
    )
    builder.add_edge("page_result_node", END)

    return builder.compile(checkpointer=checkpointer)


page_pipeline_graph = build_page_pipeline_graph()
