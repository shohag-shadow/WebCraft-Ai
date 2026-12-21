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

logger = logging.getLogger(__name__)
# Per-page: one generation and one QA call normally; at most one repair cycle.
MAX_GENERATION_ATTEMPTS = 2
MAX_QA_ATTEMPTS = 2


class PagePipelineState(TypedDict, total=False):
    # Page inputs (from the execution graph Send payload)
    brand_name: str
    user_prompt: str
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
    page_qa_report: dict[str, Any]
    page_qa_passed: bool
    page_generate_attempts: int
    page_qa_attempts: int

    # Result merged into the parent execution state
    page_results: list[dict[str, Any]]


class PagePipelineOutput(TypedDict):
    """Only the page result is exposed to the parent execution graph."""

    page_results: list[dict[str, Any]]


def route_page_start(state: PagePipelineState) -> str:
    """Run QA first when an existing page HTML must be audited."""
    if state.get("qa_first") and state.get("existing_html"):
        return "page_qa_node"
    return "page_generate_node"


def route_after_page_qa(state: PagePipelineState) -> str:
    """Stop when QA passes or a limit is reached; else repair."""
    if state.get("page_qa_passed"):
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
        raise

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
    return {"page_html": html, "page_generate_attempts": attempt}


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
        writer(
            {
                "node": "qa_reviewer_node",
                "status": "failed",
                "message": f"QA review failed for '{page_name}': {exc}",
                "error": f"{type(exc).__name__}: {exc}",
                "page": page_slug,
            }
        )
        raise

    passed = bool(report.get("passed"))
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

    logger.info(
        "Page pipeline finished: page=%s passed=%s generate_attempts=%d qa_attempts=%d html_chars=%d",
        page_slug,
        passed,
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
    builder.add_node("page_qa_node", page_qa_node)
    builder.add_node("page_result_node", page_result_node)

    builder.add_conditional_edges(
        START,
        route_page_start,
        {
            "page_generate_node": "page_generate_node",
            "page_qa_node": "page_qa_node",
        },
    )
    builder.add_edge("page_generate_node", "page_qa_node")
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
