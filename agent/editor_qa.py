import json
from typing import Any

from bs4 import BeautifulSoup, Tag
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from pydantic import BaseModel, Field

from agent.limits import AgentLimitsMiddleware
from agent.models import (
    better_api_key_middleware,
    better_model,
    fallback_1,
    fallback_2,
    main_model,
)
from agent.runtime import run_agent_call

EDITOR_QA_SYSTEM_PROMPT = """
Review only the provided element changes and their nearby ancestor/sibling layout context.
Confirm the requested change is present, the target remains correctly identified, and the
local structure is unlikely to break the surrounding layout. Do not review the whole page
or unrelated site content. Ignore unrelated pre-existing issues.

Reject scripts, forms, data-sending behavior, backend features, and external assets other
than allowed Picsum images when they appear in the changed markup. Report concrete defects
with actionable repair instructions. Pass when the requested local change is correct and
the changed element and its immediate layout context have no blocking issue.
""".strip()

EDITOR_QA_USER_PROMPT = """
User request:
{user_prompt}

Editor summary:
{editor_summary}

Changed elements, before/after markup, and nearby layout context:
{changed_elements}
""".strip()


class EditorQaIssue(BaseModel):
    severity: str = Field(..., description="critical, major, or minor.")
    page_slug: str | None = None
    element_id: str | None = None
    location: str
    description: str
    fix_instruction: str


class EditorQaReport(BaseModel):
    passed: bool
    score: int = Field(..., ge=0, le=100)
    errors: list[EditorQaIssue] = Field(default_factory=list)
    summary: str


class EditorQaOutput(BaseModel):
    qa_report: EditorQaReport


editor_qa_agent = create_agent(
    model=better_model,
    system_prompt=EDITOR_QA_SYSTEM_PROMPT,
    response_format=EditorQaOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("website_editor_qa_agent"),
    ],
)


def _limited_html(html: str, limit: int = 4000) -> str:
    if len(html) <= limit:
        return html
    half = limit // 2
    return f"{html[:half]}\n<!-- truncated -->\n{html[-half:]}"


def _parent_layout_context(
    parent: Tag,
    child: Tag,
    *,
    include_siblings: bool,
) -> dict[str, Any]:
    children = [child for child in parent.children if isinstance(child, Tag)]
    target_index = next(
        (index for index, candidate in enumerate(children) if candidate is child),
        None,
    )
    if not include_siblings:
        relevant_children: list[Tag] = []
    elif target_index is None:
        relevant_children = children[:5]
    else:
        relevant_children = children[max(0, target_index - 2) : target_index + 3]
    return {
        "parent": {
            "tag": parent.name,
            "id": parent.get("id"),
            "classes": parent.get("class", []),
            "style": str(parent.get("style", ""))[:300],
        },
        "target_position": (
            f"{target_index + 1} of {len(children)} direct children"
            if target_index is not None
            else None
        ),
        "nearby_children": [
            {
                "tag": sibling.name,
                "id": sibling.get("id"),
                "classes": sibling.get("class", []),
                "text": " ".join(sibling.stripped_strings)[:100],
            }
            for sibling in relevant_children
        ],
    }


def _layout_context(target: Tag) -> dict[str, Any]:
    contexts: list[dict[str, Any]] = []
    current = target
    for _ in range(3):
        parent = current.parent
        if not isinstance(parent, Tag):
            break
        contexts.append(
            _parent_layout_context(
                parent,
                current,
                include_siblings=not contexts,
            )
        )
        current = parent
    if contexts:
        return {**contexts[0], "higher_ancestors": contexts[1:]}
    return {"parent": {}, "higher_ancestors": []}


def build_changed_element_context(
    *,
    page_html_by_slug: dict[str, str],
    edits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build bounded before/after and local layout context for edited elements only."""
    consolidated: dict[tuple[str, str], dict[str, Any]] = {}
    for edit in edits:
        key = (str(edit["page_slug"]), str(edit["id"]))
        current = consolidated.get(key)
        if current is None:
            consolidated[key] = {
                "page_slug": key[0],
                "element_id": key[1],
                "before_html": str(edit.get("before_html", "")),
                "after_html": str(edit.get("after_html", "")),
            }
        else:
            current["after_html"] = str(edit.get("after_html", ""))

    contexts: list[dict[str, Any]] = []
    for (page_slug, element_id), edit in consolidated.items():
        html = page_html_by_slug.get(page_slug, "")
        soup = BeautifulSoup(html, "html.parser")
        target = soup.find(id=element_id)
        if not isinstance(target, Tag):
            target = soup.find(attrs={"data-wireframe-section-id": element_id})
        context = {
            **edit,
            "before_html": _limited_html(edit["before_html"]),
            "after_html": _limited_html(edit["after_html"]),
        }
        if isinstance(target, Tag) and isinstance(target.parent, Tag):
            context["after_html"] = _limited_html(str(target))
            context["layout_context"] = _layout_context(target)
        contexts.append(context)
    return contexts


async def review_edited_changes(
    *,
    user_prompt: str,
    editor_summary: str,
    changed_elements: list[dict[str, Any]],
) -> dict[str, Any]:
    prompt = EDITOR_QA_USER_PROMPT.format(
        user_prompt=user_prompt,
        editor_summary=editor_summary,
        changed_elements=json.dumps(changed_elements, ensure_ascii=False),
    )
    result = await run_agent_call(
        editor_qa_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name="website_editor_qa_agent",
    )
    return result["structured_response"].qa_report.model_dump()
