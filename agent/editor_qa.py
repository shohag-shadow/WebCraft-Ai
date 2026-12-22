import json
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from pydantic import BaseModel, Field

from agent.models import (
    better_api_key_middleware,
    better_model,
    fallback_1,
    fallback_2,
    main_model,
)
from agent.runtime import run_agent_call

EDITOR_QA_SYSTEM_PROMPT = """
Review only the requested edit to this existing static website page. Confirm that the
requested change is present, the correct wireframe section was edited, unrelated structure
and content were preserved, and the result remains consistent with the wireframe and design
system. Check responsive layout, semantic accessibility, and valid section IDs.

Reject scripts, forms, data-sending behavior, backend features, and external assets other
than allowed Picsum images. Report concrete defects with actionable repair instructions.
Pass only when the requested edit is correctly applied and introduces no blocking issue.
""".strip()

EDITOR_QA_USER_PROMPT = """
User request:
{user_prompt}

Editor summary:
{editor_summary}

Page:
- Name: {page_name}
- Slug: {page_slug}
- File: {page_file_name}

All pages:
{all_pages}

Wireframe:
{page_wireframe}

Design system:
{design_system}

Shared components:
{shared_components}

Page content:
{page_content}

Edited HTML:
{page_html}
""".strip()


class EditorQaIssue(BaseModel):
    severity: str = Field(..., description="critical, major, or minor.")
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
    ],
)


async def review_edited_page(
    *,
    user_prompt: str,
    editor_summary: str,
    all_pages: list[dict[str, Any]],
    page_name: str,
    page_slug: str,
    page_file_name: str,
    page_wireframe: dict[str, Any],
    design_system: dict[str, Any],
    shared_components: dict[str, Any],
    page_content: dict[str, Any],
    page_html: str,
) -> dict[str, Any]:
    prompt = EDITOR_QA_USER_PROMPT.format(
        user_prompt=user_prompt,
        editor_summary=editor_summary,
        all_pages=json.dumps(all_pages),
        page_name=page_name,
        page_slug=page_slug,
        page_file_name=page_file_name,
        page_wireframe=json.dumps(page_wireframe),
        design_system=json.dumps(design_system),
        shared_components=json.dumps(shared_components),
        page_content=json.dumps(page_content),
        page_html=page_html,
    )
    result = await run_agent_call(
        editor_qa_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name=f"website_editor_qa_agent[{page_slug}]",
    )
    return result["structured_response"].qa_report.model_dump()
