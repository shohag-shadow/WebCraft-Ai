import logging
from typing import Any, Literal, Mapping

from langchain.tools import ToolRuntime, tool
from langchain.messages import ToolMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent.pages import build_page_specs
from tools.beautiful_soup import (
    ensure_wireframe_section_ids,
    get_element_by_id as get_element_by_id_tool,
    get_element_by_text as get_element_by_text_tool,
    get_parent_element_by_id as get_parent_element_by_id_tool,
    update_element as update_element_tool,
)

logger = logging.getLogger(__name__)

EDITOR_SYSTEM_PROMPT = """
You are a careful website editor. Make only the changes requested by the user, using
the supplied wireframe and design system as the source of truth. Use the supplied selected
element HTML when available; otherwise inspect the HTML before editing. Use
get_parent_element_by_id when parent context is needed, and update_element to replace a
complete targeted element. Never invent business facts or change unrelated sections.

If an element_id or section_id was supplied, use that exact ID as the target. If a
page_slug was supplied, only edit that page. Otherwise search by the distinctive text or
description in the request. Use page_slug from the page context when selecting a page;
never use positional page numbers. If the search finds multiple plausible elements, the
target cannot be located, or you are unsure which element the user means, do not make any
changes. Return status "needs_clarification" and ask one concise question requesting the
element ID and page slug when needed.

Use the wireframe section_id when replacing an entire section; keep its single outer
<section> element and preserve useful existing classes, content, and structure that are
not part of the requested change. For non-section elements, target an existing HTML id.
Do not add or remove wireframe sections, pages, scripts, forms, or backend behavior.
Keep the output responsive and consistent with the supplied design tokens. Only report
an update when you actually called update_element and changed the saved page content.
""".strip()


EDITOR_USER_PROMPT = """
Brand: {brand_name}
User request: {user_prompt}
Optional target element_id: {element_id}
Optional target page_slug: {page_slug}

Design system:
{design_system}

Available page slugs and wireframe section IDs:
{page_context}

Selected element HTML (if supplied, use this rather than making an extra lookup):
{selected_target_html}

Previous editor QA feedback (empty on first attempt):
{qa_feedback}

Use supplied target markup when available and inspect only what is needed to locate or
edit the target. Apply the smallest complete replacement; do not return full pages.
""".strip()


class WebsiteEditorDecision(BaseModel):
    status: Literal["updated", "needs_clarification", "no_change"]
    summary: str = Field(..., min_length=1)
    clarification_question: str | None = Field(
        default=None,
        description="Ask for a section or element ID when the intended target is ambiguous.",
    )


class WebsiteEditorInput(BaseModel):
    user_prompt: str = Field(..., min_length=1, max_length=8000)
    element_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Optional exact HTML element ID selected by the user.",
    )
    page_slug: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Optional stable page slug of the selected element.",
    )
    section_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Optional wireframe section_id identifying the target section.",
    )


class WebsiteEditorResult(BaseModel):
    status: Literal["updated", "needs_clarification", "no_change", "qa_failed"]
    summary: str = Field(..., min_length=1)
    clarification_question: str | None = None
    changed_page_numbers: list[int] = Field(default_factory=list)
    qa_report: dict[str, Any] = Field(default_factory=dict)


class ElementLookupInput(BaseModel):
    id: str = Field(..., min_length=1, description="HTML id or wireframe section_id.")
    page_slug: str | None = Field(
        default=None,
        min_length=1,
        description="Stable page slug. Omit to search all pages.",
    )


class ElementTextSearchInput(BaseModel):
    text: str = Field(..., min_length=1, description="Distinctive text to locate.")


class ElementUpdateInput(BaseModel):
    page_slug: str = Field(
        ..., min_length=1, description="Stable slug of the page to edit."
    )
    id: str = Field(..., min_length=1, description="HTML id or wireframe section_id.")
    new_element: str = Field(..., min_length=1, description="Complete replacement element HTML.")


def _build_editor_tools(
    state: Mapping[str, Any],
    edit_log: list[dict[str, Any]] | None = None,
):
    working_pages = list(state.get("pages") or [])
    page_specs = state.get("page_specs") or []
    if len(page_specs) != len(working_pages):
        raise ValueError("Editor page specs must align with the pages in graph state.")

    page_slugs = [str(spec.get("slug") or "") for spec in page_specs]
    if any(not slug for slug in page_slugs) or len(set(page_slugs)) != len(page_slugs):
        raise ValueError("Editor page specs must contain unique, non-empty page slugs.")
    page_names = [
        str(spec.get("page_name") or slug)
        for spec, slug in zip(page_specs, page_slugs)
    ]
    page_indices_by_slug = {slug: index for index, slug in enumerate(page_slugs)}

    def page_indices(page_slug: str | None) -> list[int]:
        if page_slug is None:
            return list(range(len(working_pages)))
        page_index = page_indices_by_slug.get(page_slug)
        return [] if page_index is None else [page_index]

    def identify_page(result: dict[str, Any], page_index: int) -> dict[str, Any]:
        result.pop("page_no", None)
        result["page_slug"] = page_slugs[page_index]
        result["page_name"] = page_names[page_index]
        return result

    @tool("get_element_by_id", args_schema=ElementLookupInput)
    def inspect_element_by_id(
        id: str,
        page_slug: str | None = None,
    ) -> dict[str, Any]:
        """Find an element by HTML id or section ID, scoped by slug or across all pages."""
        matches: list[dict[str, Any]] = []
        for page_index in page_indices(page_slug):
            try:
                match = get_element_by_id_tool.invoke(
                    {"pages": working_pages, "page_no": page_index + 1, "id": id}
                )
            except ValueError as exc:
                if str(exc).startswith("No element with id"):
                    continue
                raise
            matches.append(identify_page(match, page_index))
        if page_slug is not None:
            if not matches:
                return {
                    "matches": [],
                    "message": (
                        f"No element with id '{id}' was found on page '{page_slug}'."
                    ),
                }
            return matches[0]
        return {
            "matches": matches,
            "message": (
                f"Found {len(matches)} match(es) for id '{id}'."
                if matches
                else f"No element with id '{id}' was found on any page."
            ),
        }

    @tool("get_element_by_text", args_schema=ElementTextSearchInput)
    def inspect_elements_by_text(text: str) -> dict[str, Any]:
        """Find elements containing text and report their page slug and section IDs."""
        try:
            result = get_element_by_text_tool.invoke(
                {"pages": working_pages, "text": text}
            )
        except ValueError as exc:
            if str(exc).startswith("No elements containing"):
                return {"matches": [], "message": str(exc)}
            raise
        result["matches"] = [
            identify_page(match, int(match["page_no"]) - 1)
            for match in result["matches"]
        ]
        return result

    @tool("update_element", args_schema=ElementUpdateInput)
    def replace_element(
        page_slug: str,
        id: str,
        new_element: str,
    ) -> dict[str, Any]:
        """Replace one element on a page slug while preserving a section's stable ID."""
        page_index = page_indices_by_slug.get(page_slug)
        if page_index is None:
            raise ValueError(f"No page with slug '{page_slug}' exists in the editor state.")
        previous = get_element_by_id_tool.invoke(
            {"pages": working_pages, "page_no": page_index + 1, "id": id}
        )
        result = update_element_tool.invoke(
            {
                "pages": working_pages,
                "page_no": page_index + 1,
                "id": id,
                "new_element": new_element,
            }
        )
        working_pages[:] = result["pages"]
        if edit_log is not None:
            edit_log.append(
                {
                    "page_slug": page_slug,
                    "id": id,
                    "before_html": previous["element"],
                    "after_html": result["updated_element"],
                }
            )
        return {
            "page_slug": page_slug,
            "id": id,
            "updated_element": result["updated_element"],
            "message": "Element updated in the working website.",
        }

    @tool("get_parent_element_by_id", args_schema=ElementLookupInput)
    def inspect_parent_element_by_id(
        id: str,
        page_slug: str | None = None,
    ) -> dict[str, Any]:
        """Find an element's direct parent, scoped by page slug or across all pages."""
        matches: list[dict[str, Any]] = []
        for page_index in page_indices(page_slug):
            try:
                match = get_parent_element_by_id_tool.invoke(
                    {"pages": working_pages, "page_no": page_index + 1, "id": id}
                )
                matches.append(identify_page(match, page_index))
            except ValueError as exc:
                if str(exc).startswith("No element with id"):
                    continue
                raise
        if page_slug is not None:
            if not matches:
                return {
                    "matches": [],
                    "message": (
                        f"No element with id '{id}' was found on page '{page_slug}'."
                    ),
                }
            return matches[0]
        return {
            "matches": matches,
            "message": (
                f"Found {len(matches)} parent match(es) for id '{id}'."
                if matches
                else f"No element with id '{id}' was found on any page."
            ),
        }

    return [
        inspect_element_by_id,
        inspect_elements_by_text,
        replace_element,
        inspect_parent_element_by_id,
    ], working_pages


def _tool_message(runtime: ToolRuntime, result: BaseModel) -> Command:
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content=result.model_dump_json(),
                    tool_call_id=runtime.tool_call_id,
                )
            ]
        }
    )


@tool("call_website_editor", args_schema=WebsiteEditorInput)
async def call_website_editor(
    runtime: ToolRuntime,
    user_prompt: str,
    element_id: str | None = None,
    page_slug: str | None = None,
    section_id: str | None = None,
) -> Command:
    """Apply a focused edit with local QA; a passing edit is saved directly to task state."""
    request = WebsiteEditorInput.model_validate(
        {
            "user_prompt": user_prompt,
            "element_id": element_id,
            "page_slug": page_slug,
            "section_id": section_id,
        }
    )
    selected_element_id = (
        runtime.state.get("selected_element_id")
        or request.element_id
        or request.section_id
    )
    selected_page_slug = (
        runtime.state.get("selected_page_slug") or request.page_slug
    )
    website = runtime.state.get("generated_website")
    if not isinstance(website, dict):
        return _tool_message(
            runtime,
            WebsiteEditorResult(
                status="no_change",
                summary="There is no generated website to edit yet.",
            ),
        )

    raw_pages = website.get("pages")
    if not isinstance(raw_pages, list):
        raw_html = website.get("html")
        raw_pages = [raw_html] if isinstance(raw_html, str) and raw_html.strip() else []
    if not raw_pages or not all(isinstance(page, str) and page.strip() for page in raw_pages):
        return _tool_message(
            runtime,
            WebsiteEditorResult(
                status="no_change",
                summary="The saved website has no valid HTML pages to edit.",
            ),
        )

    wireframe = runtime.state.get("website_wireframe") or {}
    website_content = runtime.state.get("website_content") or {}
    page_specs = build_page_specs(wireframe, website_content)
    if len(page_specs) != len(raw_pages):
        return _tool_message(
            runtime,
            WebsiteEditorResult(
                status="no_change",
                summary=(
                    "The saved pages do not line up with the current wireframe. "
                    "Regenerate or review the website before editing."
                ),
            ),
        )

    working_pages: list[str] = []
    page_context: list[dict[str, Any]] = []
    for html, spec in zip(raw_pages, page_specs):
        blueprint = spec["blueprint"]
        normalized_html, structure_report = ensure_wireframe_section_ids(html, blueprint)
        if not structure_report["passed"]:
            logger.warning(
                "Website editor blocked by section structure: page=%s errors=%s",
                spec["slug"],
                structure_report["errors"],
            )
            return _tool_message(
                runtime,
                WebsiteEditorResult(
                    status="qa_failed",
                    summary=(
                        f"Page '{spec['page_name']}' does not match its wireframe structure. "
                        "No changes were made. Regenerate the page before editing."
                    ),
                    qa_report=structure_report,
                ),
            )
        working_pages.append(normalized_html)
        page_context.append(
            {
                "page_name": spec["page_name"],
                "page_slug": spec["slug"],
                "file_name": spec["file_name"],
                "sections": [
                    {
                        "section_id": section.get("section_id"),
                        "order": section.get("order"),
                        "section_type": section.get("section_type"),
                    }
                    for section in blueprint.get("sections", [])
                    if isinstance(section, dict)
                ],
            }
        )

    selected_target_html = ""
    if selected_element_id and selected_page_slug:
        selected_page_index = next(
            (
                index
                for index, spec in enumerate(page_specs)
                if spec["slug"] == selected_page_slug
            ),
            None,
        )
        if selected_page_index is not None:
            try:
                target = get_element_by_id_tool.invoke(
                    {
                        "pages": working_pages,
                        "page_no": selected_page_index + 1,
                        "id": selected_element_id,
                    }
                )
                selected_target_html = str(target["element"])
                if len(selected_target_html) > 6000:
                    selected_target_html = (
                        selected_target_html[:3000]
                        + "\n<!-- truncated -->\n"
                        + selected_target_html[-3000:]
                    )
            except ValueError as exc:
                if not str(exc).startswith("No element with id"):
                    raise
                logger.info(
                    "Selected editor target is missing from saved page: page=%s id=%s",
                    selected_page_slug,
                    selected_element_id,
                )

    from graph.website_editor import build_website_editor_graph

    editor_result = await build_website_editor_graph().ainvoke(
        {
            "user_prompt": request.user_prompt,
            "element_id": selected_element_id,
            "page_slug": selected_page_slug,
            "brand_name": runtime.state.get("brand_name", ""),
            "website_wireframe": wireframe,
            "design_system": runtime.state.get("design_system") or {},
            "shared_components": runtime.state.get("shared_components") or {},
            "website_content": website_content,
            "page_specs": page_specs,
            "page_context": page_context,
            "selected_target_html": selected_target_html,
            "pages": working_pages,
            "edit_attempts": 0,
            "touched_page_indices": [],
            "qa_attempts": 0,
            "qa_passed": False,
            "qa_report": {},
        }
    )
    result = WebsiteEditorResult.model_validate(editor_result["result"])
    if result.status != "updated":
        logger.info(
            "Website editor finished without saving: status=%s summary=%s",
            result.status,
            result.summary,
        )
        return _tool_message(runtime, result)

    edited_pages = list(raw_pages)
    changed_page_numbers = [
        page_no
        for page_no in result.changed_page_numbers
        if editor_result["pages"][page_no - 1] != raw_pages[page_no - 1]
    ]
    if not changed_page_numbers:
        return _tool_message(
            runtime,
            WebsiteEditorResult(
                status="no_change",
                summary="The editor did not leave any page changes to save.",
            ),
        )
    for page_no in changed_page_numbers:
        edited_pages[page_no - 1] = editor_result["pages"][page_no - 1]

    updated_website = dict(website)
    updated_website["pages"] = edited_pages
    updated_website["html"] = edited_pages[0]

    updated_qa_report = dict(runtime.state.get("qa_report") or {})
    existing_page_reports = dict(updated_qa_report.get("pages") or {})
    editor_qa_pages = result.qa_report.get("pages") or {}
    for page_no in changed_page_numbers:
        page_slug = page_specs[page_no - 1]["slug"]
        if page_slug in editor_qa_pages:
            existing_page_reports[page_slug] = editor_qa_pages[page_slug]
    updated_qa_report["pages"] = existing_page_reports
    updated_qa_report["editor"] = result.qa_report
    all_pages_passed = all(
        bool((existing_page_reports.get(spec["slug"]) or {}).get("passed"))
        for spec in page_specs
    )
    shared_qa_passed = bool(
        runtime.state.get("shared_qa_passed", (updated_qa_report.get("shared") or {}).get("passed", False))
    )
    qa_passed = all_pages_passed and shared_qa_passed
    updated_qa_report.update(
        {
            "passed": qa_passed,
            "stale": not qa_passed,
            "summary": (
                "Editor-specific QA passed for the changed pages."
                if qa_passed
                else "Changed pages passed editor QA; some site-wide QA results remain incomplete."
            ),
        }
    )
    result.qa_report = updated_qa_report
    result.changed_page_numbers = changed_page_numbers
    result.summary = (
        f"{result.summary} Changed page(s): "
        + ", ".join(str(page_no) for page_no in result.changed_page_numbers)
        + ". Editor-specific QA passed."
    )
    logger.info(
        "Website editor updated pages and passed editor QA: pages=%s",
        result.changed_page_numbers,
    )
    return Command(
        update={
            "generated_website": updated_website,
            "website_edit_undo": {
                "pages": [
                    {
                        "page_index": page_no - 1,
                        "page_slug": page_specs[page_no - 1]["slug"],
                        "html": raw_pages[page_no - 1],
                    }
                    for page_no in changed_page_numbers
                ],
                "qa_report": dict(runtime.state.get("qa_report") or {}),
                "qa_passed": bool(runtime.state.get("qa_passed", False)),
            },
            "qa_report": updated_qa_report,
            "qa_passed": qa_passed,
            "messages": [
                ToolMessage(
                    content=result.model_dump_json(),
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )
