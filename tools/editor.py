import json
import logging
from typing import Any

from langchain.messages import ToolMessage
from langchain.tools import ToolRuntime, tool
from langgraph.types import Command

logger = logging.getLogger(__name__)


@tool("undo_website_edit")
def undo_website_edit(runtime: ToolRuntime) -> Command:
    """Revert the most recent saved website change or regeneration."""
    undo = runtime.state.get("website_edit_undo")
    website = runtime.state.get("generated_website")
    if not isinstance(undo, dict) or not isinstance(website, dict):
        return _undo_unavailable(runtime, "There is no saved website change to undo.")

    if undo.get("kind") == "website_snapshot":
        previous_website = undo.get("generated_website")
        previous_pages = (
            previous_website.get("pages")
            if isinstance(previous_website, dict)
            else None
        )
        previous_html = (
            previous_website.get("html")
            if isinstance(previous_website, dict)
            else None
        )
        has_previous_pages = (
            isinstance(previous_pages, list)
            and bool(previous_pages)
            and all(isinstance(page, str) for page in previous_pages)
        )
        has_previous_html = (
            isinstance(previous_html, str) and bool(previous_html.strip())
        )
        if not isinstance(previous_website, dict) or not (
            has_previous_pages or has_previous_html
        ):
            return _undo_unavailable(
                runtime,
                "The saved website snapshot is invalid and cannot be restored.",
            )

        summary = "Reverted the most recent website regeneration."
        logger.info(summary)
        return Command(
            update={
                "generated_website": dict(previous_website),
                "qa_report": dict(undo.get("qa_report") or {}),
                "qa_passed": bool(undo.get("qa_passed", False)),
                "website_edit_undo": None,
                "messages": [
                    ToolMessage(
                        content=json.dumps({"status": "undone", "summary": summary}),
                        tool_call_id=runtime.tool_call_id,
                    )
                ],
            }
        )

    pages = website.get("pages")
    undo_pages = undo.get("pages")
    if (
        not isinstance(pages, list)
        or not isinstance(undo_pages, list)
        or not undo_pages
    ):
        return _undo_unavailable(
            runtime,
            "The saved website edit cannot be matched to the current pages.",
        )

    restored_pages = list(pages)
    page_list = website.get("page_list")
    for previous in undo_pages:
        if not isinstance(previous, dict):
            return _undo_unavailable(
                runtime,
                "The saved website edit has invalid page history.",
            )
        page_index = previous.get("page_index")
        page_slug = previous.get("page_slug")
        html = previous.get("html")
        if (
            not isinstance(page_index, int)
            or isinstance(page_index, bool)
            or page_index < 0
            or page_index >= len(restored_pages)
            or not isinstance(page_slug, str)
            or not isinstance(html, str)
        ):
            return _undo_unavailable(
                runtime,
                "The saved website edit has invalid page history.",
            )
        if isinstance(page_list, list):
            if (
                page_index >= len(page_list)
                or not isinstance(page_list[page_index], dict)
                or page_list[page_index].get("slug") != page_slug
            ):
                return _undo_unavailable(
                    runtime,
                    "The saved website pages have changed since that edit.",
                )
        restored_pages[page_index] = html

    restored_website = dict(website)
    restored_website["pages"] = restored_pages
    restored_website["html"] = restored_pages[0] if restored_pages else ""
    summary = (
        "Reverted the most recent website edit on "
        + ", ".join(str(previous["page_slug"]) for previous in undo_pages)
        + "."
    )
    logger.info(
        "Reverted latest website edit: pages=%s",
        [previous["page_slug"] for previous in undo_pages],
    )
    return Command(
        update={
            "generated_website": restored_website,
            "qa_report": dict(undo.get("qa_report") or {}),
            "qa_passed": bool(undo.get("qa_passed", False)),
            "website_edit_undo": None,
            "messages": [
                ToolMessage(
                    content=json.dumps({"status": "undone", "summary": summary}),
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )


def _undo_unavailable(runtime: ToolRuntime, summary: str) -> Command:
    logger.warning("Website edit undo unavailable: %s", summary)
    result: dict[str, Any] = {"status": "unavailable", "summary": summary}
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content=json.dumps(result),
                    tool_call_id=runtime.tool_call_id,
                )
            ]
        }
    )