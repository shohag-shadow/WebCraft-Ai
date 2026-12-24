import json
from typing import Any, Literal
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langgraph.types import Command

from agent.limits import AgentLimitsMiddleware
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
Review this page against the user's request, wireframe, copy, design system, shared
components, and implementation requirements. Check required sections and their order,
page links and slug, core accessibility, responsive usability, and whether the design
delivers the requested visual direction. Review this page only.

Fail only when there is a critical or major problem: a required section or core behavior is
missing or broken, content is unreadable, navigation or controls do not work, a serious
responsive collision/clipping blocks use, an important accessibility requirement is broken,
or prohibited scripts, forms, data-sending behavior, non-Picsum external assets, or backend
features are present. Check narrow and wide layouts. Report layout defects only when the
markup/CSS shows concrete evidence or clear risk; positioning alone is not a defect.

Minor polish—small spacing or alignment differences, subtle visual inconsistencies, or
optional refinements—must not fail QA. Do not enforce personal design preferences or demand
extra complexity. A compact, focused page is valid; do not fail it for being small or simple
when it is polished, on-brand, and meets the requirements. Set `passed` true and leave `errors` empty when no critical or major
problem exists. Set it false only when at least one such problem exists, and list only those
blocking issues with concise, actionable fixes. The score is informational and must not
override this pass/fail rule. Use only Picsum image URLs returned by the image tool.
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
    severity: Literal["critical", "major"] = Field(
        ..., description="Only critical or major blocking issues belong in errors."
    )
    location: str = Field(..., description="Section id or element description where the issue is.")
    description: str
    fix_instruction: str


class QaReportDetails(BaseModel):
    passed: bool = Field(
        ...,
        description="True unless a critical or major requirement, usability, or responsive defect exists.",
    )
    score: int = Field(..., ge=0, le=100)
    errors: list[QaIssue] = Field(
        default_factory=list,
        description="Only critical or major blocking issues; minor polish does not belong here.",
    )
    summary: str


class QaReviewOutput(BaseModel):
    qa_report: QaReportDetails


qa_agent = create_agent(
    model=better_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=QaReviewOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("qa_agent"),
    ],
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
