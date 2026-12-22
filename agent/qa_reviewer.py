import json
from typing import Any
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langgraph.types import Command

from agent.models import (
    main_model,
    fallback_1,
    fallback_2,
    better_model,
    better_api_key_middleware,
)
from agent.runtime import run_agent_call
from agent.schemas import invoke_execution_graph_from_node

SYSTEM_PROMPT = """
Thoroughly audit this page against the user's request, wireframe, copy, design system,
shared components, and implementation requirements. Check every required section and its
content/order, responsive styling, exact filenames, body slug, semantic accessibility, and
whether the page delivers the requested structure and visual intent; do not treat explicit
user requirements as optional style preferences.

Specifically inspect layout CSS and markup for collisions: buttons or controls covering
text or other controls, overlapping sections, clipped content, nav items colliding with
the CTA, and elements made unusable by fixed dimensions, absolute/fixed positioning,
negative margins, or stacking contexts. Consider both narrow and wide layouts using the
provided responsive CSS. Report an overlap when the code provides concrete evidence or a
clear risk; do not assume a defect just because positioning is used. Include the element
and relevant layout cause in the repair instruction.

Permit only Picsum image URLs from the image tool. Reject other external assets, scripts,
forms, data-sending behavior, more than 3 pages, or backend features. Report concrete
usability and visual defects as actionable issues, prioritizing those that obstruct content
or interaction. Pass only when there are no blocking correctness, usability, or layout
defects. Review this page only.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
All Pages (expected file names):
{all_pages}

Current Page:
- Page name: {page_name}
- Slug: {page_slug}
- File name: {page_file_name}

Page Wireframe:
{page_wireframe}

Design System:
{design_system}

Shared Components (must be included unchanged):
{shared_components}

Page Content:
{page_content}

Generated Page HTML:
{page_html}
""".strip())


class QaIssue(BaseModel):
    severity: str = Field(..., description="critical, major, or minor")
    location: str = Field(..., description="Section id or element description where the issue is.")
    description: str
    fix_instruction: str


class QaReportDetails(BaseModel):
    passed: bool = Field(..., description="True if the page meets all wireframe, design, content, and code standards.")
    score: int = Field(..., ge=0, le=100)
    errors: list[QaIssue] = Field(default_factory=list, description="Blocking issues that must be fixed.")
    summary: str


class QaReviewOutput(BaseModel):
    qa_report: QaReportDetails


qa_agent = create_agent(
    model=better_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=QaReviewOutput,
    middleware=[ModelFallbackMiddleware(main_model, fallback_1, fallback_2), better_api_key_middleware],
)


async def review_page(
    *,
    all_pages: list[dict[str, Any]],
    page_name: str,
    page_slug: str,
    page_file_name: str,
    page_wireframe: dict[str, Any],
    design_system: dict[str, Any],
    shared_components: dict[str, Any] | None = None,
    page_content: dict[str, Any],
    page_html: str,
) -> dict[str, Any]:
    """Run QA on one page and return the report details."""
    prompt = USER_PROMPT_TEMPLATE.format(
        all_pages=json.dumps(all_pages),
        page_name=page_name,
        page_slug=page_slug,
        page_file_name=page_file_name,
        page_wireframe=json.dumps(page_wireframe),
        design_system=json.dumps(design_system),
        shared_components=json.dumps(shared_components or {}),
        page_content=json.dumps(page_content),
        page_html=page_html,
    )
    result = await run_agent_call(
        qa_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name=f"qa_agent[{page_slug}]",
    )
    structured: QaReviewOutput = result["structured_response"]
    return structured.qa_report.model_dump()


@tool("call_qa_reviewer")
async def call_qa_reviewer(runtime: ToolRuntime) -> Command:
    """Audit the current generated website and repair major issues within the configured retry limit."""
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node="qa_reviewer_node",
        updates={},
    )
