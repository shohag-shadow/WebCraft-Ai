import logging
from typing import Any
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send

from agent.pages import build_page_specs, content_globals
from agent.schemas import ExecutionNodeName, ExecutionState
from agent.wireframe_creator import website_wireframe_node
from agent.design_system import design_system_node
from agent.content_generator import content_generator_node
from agent.page_pipeline import page_pipeline_graph
from agent.shared_components import (
    MAX_SHARED_QA_ATTEMPTS,
    shared_components_node,
    shared_components_qa_node,
)

logger = logging.getLogger(__name__)

# A failed page is retried alone after its own page-pipeline attempts fail.
MAX_PAGE_RETRIES = 1


def _existing_page_html(state: ExecutionState) -> list[str]:
    website = state.get("generated_website") or {}
    if not isinstance(website, dict):
        return []
    pages = website.get("pages")
    if isinstance(pages, list):
        return [page for page in pages if isinstance(page, str)]
    html = website.get("html")
    return [html] if isinstance(html, str) and html else []


def _latest_page_results(results: list[Any]) -> dict[str, dict[str, Any]]:
    """Keep the newest result for each page slug."""
    latest: dict[str, dict[str, Any]] = {}
    for item in results:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "")
        if slug:
            latest[slug] = item
    return latest


def _dispatch_page_sends(
    state: ExecutionState,
    *,
    qa_first: bool = False,
    use_existing_html: bool = False,
    only_slugs: set[str] | None = None,
) -> list[Send]:
    """Create one Send task per page for the generator + QA pipeline."""
    specs = build_page_specs(
        state.get("website_wireframe", {}),
        state.get("website_content", {}),
    )
    if only_slugs is not None:
        specs = [spec for spec in specs if str(spec["slug"]) in only_slugs]
    if not specs:
        raise ValueError("Cannot generate pages: wireframe and website content contain no page specs.")
    if only_slugs is None and not qa_first and len(specs) < 2:
        raise ValueError("Website generation requires at least two page specs.")
    existing_pages = _existing_page_html(state) if use_existing_html or qa_first else []
    global_content = content_globals(state.get("website_content", {}))

    sends: list[Send] = []
    for spec in specs:
        order = int(spec["order"])
        existing_html = existing_pages[order] if order < len(existing_pages) else ""
        payload = {
            "brand_name": state.get("brand_name", ""),
            "user_prompt": state.get("user_prompt", ""),
            "brand_guideline": state.get("brand_guideline", {}),
            "design_system": state.get("design_system", {}),
            "shared_components": state.get("shared_components", {}),
            "global_content": global_content,
            "all_pages": spec["all_pages"],
            "page_name": spec["page_name"],
            "page_slug": spec["slug"],
            "page_file_name": spec["file_name"],
            "page_order": order,
            "page_wireframe": spec["blueprint"],
            "page_content": spec["copy"],
            "existing_html": existing_html,
            "qa_first": qa_first and bool(existing_html),
        }
        sends.append(Send("page_pipeline_node", payload))

    logger.info("Dispatching per-page pipeline: pages=%d qa_first=%s", len(sends), qa_first)
    return sends


def _failed_pages_to_retry(state: ExecutionState) -> list[str]:
    """Return slugs whose newest page result failed and still has retry budget."""
    results = state.get("page_results") or []
    failed_counts: dict[str, int] = {}
    for item in results:
        if isinstance(item, dict) and item.get("failed"):
            slug = str(item.get("slug") or "")
            if slug:
                failed_counts[slug] = failed_counts.get(slug, 0) + 1
    latest = _latest_page_results(results)
    return [
        slug
        for slug, item in latest.items()
        if item.get("failed") and failed_counts.get(slug, 0) <= MAX_PAGE_RETRIES
    ]


def route_after_pages(state: ExecutionState) -> str | list[Send]:
    """Retry only failed pages, then finalize with the pages that succeeded."""
    retry_slugs = _failed_pages_to_retry(state)
    if retry_slugs:
        logger.warning(
            "Retrying failed page(s) only: %s", ", ".join(retry_slugs)
        )
        return _dispatch_page_sends(state, only_slugs=set(retry_slugs))
    return "execution_finalize_node"


def route_after_shared_qa(state: ExecutionState) -> str | list[Send]:
    """Repair shared components until QA passes, then fan out page generation."""
    passed = bool(state.get("shared_qa_passed"))
    attempts = int(state.get("shared_qa_attempts", 0) or 0)
    if passed:
        logger.info("Shared layout QA passed after %d attempt(s)", attempts)
        return _dispatch_page_sends(state, qa_first=False)
    if attempts < MAX_SHARED_QA_ATTEMPTS:
        logger.warning(
            "Shared layout QA failed; repairing shared components (attempt %d/%d)",
            attempts,
            MAX_SHARED_QA_ATTEMPTS,
        )
        return "shared_components_node"
    logger.error(
        "Shared layout QA failed after %d attempts; continuing with last shared components",
        attempts,
    )
    return _dispatch_page_sends(state, qa_first=False)


def route_execution_start(state: ExecutionState) -> str | list[str] | list[Send]:
    start_node = state.get("start_node", "start_parallel")
    if start_node == "start_parallel":
        logger.info("Execution graph starting in parallel: website_wireframe_node + design_system_node")
        return ["website_wireframe_node", "design_system_node"]
    if start_node == "website_generator_node":
        logger.info("Execution graph starting per-page generation for all pages")
        return _dispatch_page_sends(state, qa_first=False, use_existing_html=True)
    if start_node == "qa_reviewer_node":
        logger.info("Execution graph starting per-page QA on existing pages")
        return _dispatch_page_sends(state, qa_first=True, use_existing_html=True)
    logger.info("Execution graph starting at node=%s", start_node)
    return start_node


async def execution_finalize_node(state: ExecutionState) -> dict[str, Any]:
    """Collect parallel page results, skip nothing, and finish the execution graph."""
    latest_by_slug = _latest_page_results(state.get("page_results") or [])
    results = sorted(
        latest_by_slug.values(),
        key=lambda item: int(item.get("order", 0)) if isinstance(item, dict) else 0,
    )
    pages_html = [
        str(item.get("html", ""))
        for item in results
        if isinstance(item, dict) and str(item.get("html", "")).strip()
    ]
    qa_pages: dict[str, Any] = {}
    errors: list[dict[str, Any]] = []
    attempts = 0
    for item in results:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "")
        report = item.get("qa_report") or {}
        if item.get("failed"):
            errors.append(
                {
                    "page": slug,
                    "severity": "critical",
                    "location": "page generation",
                    "description": str(
                        item.get("error") or "Page generation failed."
                    ),
                    "fix_instruction": "Regenerate this page after the error is resolved.",
                }
            )
            qa_pages[slug] = {
                "passed": False,
                "score": 0,
                "errors": list(report.get("errors") or []) if isinstance(report, dict) else [],
                "summary": f"Page generation failed: {item.get('error', '')}",
            }
            continue
        if isinstance(report, dict):
            qa_pages[slug] = report
            for error in report.get("errors") or []:
                if isinstance(error, dict):
                    errors.append({"page": slug, **error})
                else:
                    errors.append({"page": slug, "description": str(error)})
        attempts = max(attempts, int(item.get("qa_attempts", 0) or 0))

    shared_report = state.get("shared_qa_report") or {}
    shared_passed = bool(state.get("shared_qa_passed", True))
    shared_attempts = int(state.get("shared_qa_attempts", 0) or 0)
    if isinstance(shared_report, dict):
        for error in shared_report.get("errors") or []:
            if isinstance(error, dict):
                errors.insert(0, {"page": "shared", **error})
            else:
                errors.insert(0, {"page": "shared", "description": str(error)})
        attempts = max(attempts, shared_attempts)

    qa_passed = (
        bool(results)
        and all(bool(item.get("qa_passed")) for item in results)
        and shared_passed
    )
    page_list = [
        {
            "slug": str(item.get("slug") or ""),
            "page_name": str(item.get("page_name") or ""),
            "file_name": str(item.get("file_name") or ""),
        }
        for item in results
        if isinstance(item, dict)
        and not item.get("failed")
        and str(item.get("html", "")).strip()
    ]
    generated_website = {
        "pages": pages_html,
        "html": pages_html[0] if pages_html else "",
        "page_list": page_list,
    }
    qa_report = {
        "passed": qa_passed,
        "pages": qa_pages,
        "shared": shared_report if isinstance(shared_report, dict) else {},
        "errors": errors,
        "summary": (
            f"QA {'PASSED' if qa_passed else 'FAILED'} for {len(results)} page(s) "
            f"and shared layout."
        ),
    }
    logger.info(
        "Execution finalize: pages=%d html_chars=%d qa_passed=%s attempts=%d errors=%d",
        len(pages_html),
        sum(len(page) for page in pages_html),
        qa_passed,
        attempts,
        len(errors),
    )
    return {
        "generated_website": generated_website,
        "qa_report": qa_report,
        "qa_passed": qa_passed,
        "qa_attempts": attempts,
        "execution_completed": True,
    }


def build_execution_graph(
    checkpointer=None,
    start_node: ExecutionNodeName = "start_parallel",
):
    """Build the execution graph, optionally bound to a LangGraph checkpointer."""
    builder = StateGraph(ExecutionState)

    builder.add_node(website_wireframe_node)
    builder.add_node(design_system_node)
    builder.add_node(content_generator_node)
    builder.add_node(shared_components_node)
    builder.add_node(shared_components_qa_node)
    builder.add_node("page_pipeline_node", page_pipeline_graph)
    builder.add_node(execution_finalize_node)

    builder.add_conditional_edges(
        START,
        route_execution_start,
        {
            "website_wireframe_node": "website_wireframe_node",
            "design_system_node": "design_system_node",
            "content_generator_node": "content_generator_node",
            "page_pipeline_node": "page_pipeline_node",
        },
    )

    # Join both parallel inputs for a full run. A targeted rerun starts with only
    # one upstream node, so its graph must not wait for an upstream node that did
    # not run.
    if start_node == "start_parallel":
        builder.add_edge(
            ["website_wireframe_node", "design_system_node"],
            "content_generator_node",
        )
    elif start_node in {"website_wireframe_node", "design_system_node"}:
        builder.add_edge(start_node, "content_generator_node")

    # Content -> shared items -> special shared QA -> one dynamic Send task per page
    builder.add_edge("content_generator_node", "shared_components_node")
    builder.add_edge("shared_components_node", "shared_components_qa_node")
    builder.add_conditional_edges(
        "shared_components_qa_node",
        route_after_shared_qa,
    )

    # Fan-in: retry only failed pages, wait for all per-page pipelines, then collect results
    builder.add_conditional_edges("page_pipeline_node", route_after_pages)
    builder.add_edge("execution_finalize_node", END)

    return builder.compile(checkpointer=checkpointer)


execution_graph = build_execution_graph()
