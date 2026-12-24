"""Shared layout agents: one generator and one QA agent.

The shared layout is only the header/navbar and footer reused by every page.
The generator is paired with its QA agent until the shared items pass or 3 QA
attempts are used.
"""

import json
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langgraph.config import get_stream_writer
from pydantic import BaseModel, Field

from agent.limits import AgentLimitsMiddleware
from agent.models import (
    main_model,
    fallback_1,
    fallback_2,
    better_model,
    better_api_key_middleware,
)
from agent.pages import build_page_specs, content_globals
from agent.runtime import run_agent_call
from logging_config import traced_node

MAX_SHARED_QA_ATTEMPTS = 2

SHARED_SYSTEM_PROMPT = """
Create only the reusable header/navigation and footer HTML fragments. Keep them simple,
clear, responsive, and consistent with the brand and supplied design tokens. Provide working
navigation to every supplied page using its exact filename, and include the supplied CTA and
footer tagline. Preserve semantic classes `site-header`, `site-nav`, `nav-link`, `nav-cta`,
`site-footer`, and `footer-link`.
Keep both fragments compact: one short `<style>` block (or a few shared classes), no repeated
declarations, no unnecessary wrapper elements, no decorative SVGs or icon sets beyond a
simple brand mark, and no verbose comments. Aim for roughly 40-80 lines per fragment. Still
use the brand colors, type, and spacing so the header/footer look designed for this brand,
not like a bare generic bar.

Use restrained modern styling such as balanced spacing, subtle shadows or gradients, and
clear hover/focus transitions; avoid unnecessary decoration or complex navigation. Keep
controls readable, keyboard accessible, and usable on narrow screens. Return fragments only:
no document wrappers, page content, scripts, forms, external assets, or backend features.
When repairing, fix reported blocking issues and preserve working parts.
""".strip()

SHARED_USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}

Design System:
{design_system}

All Pages (use these exact file names for links):
{all_pages}

Global Content:
{global_content}

Existing Shared Components (empty if first run):
{existing_shared_components}

Shared QA Report & Errors to Fix (empty if first run):
{shared_qa_report}
""".strip())

SHARED_QA_SYSTEM_PROMPT = """
Check the shared header and footer against the supplied pages, brand, design tokens, and
requirements. Confirm each page link uses its exact filename, the CTA and tagline are
present, required semantic classes are used, fragments are responsive and accessible, and
there are no prohibited wrappers, scripts, forms, external assets, or backend behavior.

Fail only for a critical or major defect that breaks a requirement or materially harms
navigation, readability, accessibility, or responsive use—for example, a missing or wrong
page link, an unusable CTA, or controls that overlap or become clipped. Base findings on
concrete evidence in the markup and CSS; do not infer a defect from a style choice alone.
Small spacing, alignment, or aesthetic imperfections are minor and must not fail QA. Set
`passed` true and leave `errors` empty when only minor issues exist. Set it false and list
only critical or major issues in `errors`, each with a concise, actionable fix. A score is
informational and must not override this pass/fail rule.
""".strip()

SHARED_QA_USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Design System:
{design_system}

All Pages (expected file names):
{all_pages}

Global Content:
{global_content}

Shared Components to Audit:
{shared_components}
""".strip())


class SharedComponentsDetails(BaseModel):
    header_html: str = Field(
        ...,
        description="Shared header/navbar HTML fragment. No document wrapper tags.",
    )
    footer_html: str = Field(
        ...,
        description="Shared footer HTML fragment. No document wrapper tags.",
    )


class SharedComponentsOutput(BaseModel):
    shared_components: SharedComponentsDetails


class SharedQaIssue(BaseModel):
    severity: Literal["critical", "major"] = Field(
        ..., description="Only critical or major blocking issues belong in errors."
    )
    location: str = Field(..., description="Shared item or element where the issue is.")
    description: str
    fix_instruction: str


class SharedQaReportDetails(BaseModel):
    passed: bool = Field(
        ...,
        description="True unless a critical or major requirement, usability, or responsive defect exists.",
    )
    score: int = Field(..., ge=0, le=100)
    errors: list[SharedQaIssue] = Field(
        default_factory=list,
        description="Only critical or major blocking issues; minor polish does not belong here.",
    )
    summary: str


class SharedQaReviewOutput(BaseModel):
    qa_report: SharedQaReportDetails


shared_components_agent = create_agent(
    model=better_model,
    system_prompt=SHARED_SYSTEM_PROMPT,
    response_format=SharedComponentsOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("shared_components_agent"),
    ],
)

shared_qa_agent = create_agent(
    model=better_model,
    system_prompt=SHARED_QA_SYSTEM_PROMPT,
    response_format=SharedQaReviewOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("shared_qa_agent"),
    ],
)


class SharedComponentsNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    design_system: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)
    website_content: dict[str, Any] = Field(default_factory=dict)
    shared_components: dict[str, Any] = Field(default_factory=dict)
    shared_qa_report: dict[str, Any] = Field(default_factory=dict)


def _all_pages_for_state(website_wireframe: dict[str, Any], website_content: dict[str, Any]) -> list[dict[str, Any]]:
    specs = build_page_specs(website_wireframe, website_content)
    if specs:
        return specs[0]["all_pages"]
    return [{"page_name": "Home", "slug": "home", "file_name": "index.html"}]


@traced_node
async def shared_components_node(state: Any) -> dict[str, Any]:
    """Generate the shared header and footer fragments."""
    writer = get_stream_writer()
    data = SharedComponentsNodeInput.model_validate(state)
    attempt = int(state.get("shared_qa_attempts", 0) or 0) + 1

    writer(
        {
            "node": "shared_components_node",
            "status": "started",
            "message": (
                f"Generating shared header and footer for '{data.brand_name}' "
                f"(attempt {attempt}/{MAX_SHARED_QA_ATTEMPTS})..."
            ),
        }
    )

    prompt = SHARED_USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        design_system=json.dumps(data.design_system),
        all_pages=json.dumps(
            _all_pages_for_state(data.website_wireframe, data.website_content)
        ),
        global_content=json.dumps(content_globals(data.website_content)),
        existing_shared_components=json.dumps(data.shared_components or {}),
        shared_qa_report=json.dumps(data.shared_qa_report or {}),
    )

    try:
        result = await run_agent_call(
            shared_components_agent,
            {"messages": [{"role": "user", "content": prompt}]},
            agent_name="shared_components_agent",
        )
        structured: SharedComponentsOutput = result["structured_response"]
        output_dict = structured.shared_components.model_dump()
    except Exception as exc:
        writer(
            {
                "node": "shared_components_node",
                "status": "failed",
                "message": f"Shared components generation failed: {exc}",
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
        raise

    writer(
        {
            "node": "shared_components_node",
            "status": "completed",
            "message": (
                f"Shared components generated (attempt {attempt}/{MAX_SHARED_QA_ATTEMPTS})."
            ),
            "data": {"shared_components": output_dict},
        }
    )
    return {"shared_components": output_dict}


class SharedQaNodeInput(BaseModel):
    design_system: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)
    website_content: dict[str, Any] = Field(default_factory=dict)
    shared_components: dict[str, Any] = Field(default_factory=dict)
    shared_qa_attempts: int = 0


@traced_node
async def shared_components_qa_node(state: Any) -> dict[str, Any]:
    """Run the QA agent on the shared components."""
    writer = get_stream_writer()
    data = SharedQaNodeInput.model_validate(state)
    attempt = data.shared_qa_attempts + 1

    writer(
        {
            "node": "shared_components_qa_node",
            "status": "started",
            "message": (
                f"Running shared layout QA (attempt {attempt}/{MAX_SHARED_QA_ATTEMPTS})..."
            ),
        }
    )

    prompt = SHARED_QA_USER_PROMPT_TEMPLATE.format(
        design_system=json.dumps(data.design_system),
        all_pages=json.dumps(
            _all_pages_for_state(data.website_wireframe, data.website_content)
        ),
        global_content=json.dumps(content_globals(data.website_content)),
        shared_components=json.dumps(data.shared_components or {}),
    )

    try:
        result = await run_agent_call(
            shared_qa_agent,
            {"messages": [{"role": "user", "content": prompt}]},
            agent_name="shared_qa_agent",
        )
        structured: SharedQaReviewOutput = result["structured_response"]
        report = structured.qa_report.model_dump()
    except Exception as exc:
        writer(
            {
                "node": "shared_components_qa_node",
                "status": "failed",
                "message": f"Shared layout QA failed: {exc}",
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
        raise

    passed = bool(report.get("passed"))
    writer(
        {
            "node": "shared_components_qa_node",
            "status": "completed",
            "message": (
                f"Shared layout QA {'PASSED' if passed else 'FAILED'} "
                f"(attempt {attempt}/{MAX_SHARED_QA_ATTEMPTS}, "
                f"score {report.get('score', 0)}/100)."
            ),
            "data": {"qa_report": report},
        }
    )
    return {
        "shared_qa_report": report,
        "shared_qa_passed": passed,
        "shared_qa_attempts": attempt,
    }
