"""Shared layout agents: one generator and one QA agent.

The shared layout is only the header/navbar and footer reused by every page.
The generator is paired with its QA agent until the shared items pass or 3 QA
attempts are used.
"""

import json
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langgraph.config import get_stream_writer
from pydantic import BaseModel, Field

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
Return only shared header/footer HTML fragments. Link every page using its exact filename;
use the supplied CTA/tagline and design tokens. Keep semantic classes `site-header`,
`site-nav`, `nav-link`, `nav-cta`, `site-footer`, and `footer-link`. No page content,
scripts, forms, external assets, or backend features. On repair, fix listed issues only.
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
Audit the header and footer fragments for correctness, responsiveness, and usability.
Fragments must omit document wrappers, link all supplied pages correctly, include the
CTA/tagline and required classes, use the design tokens, and contain no external assets,
scripts, forms, or backend behavior. Inspect the markup and CSS for nav links or CTA buttons
overlapping each other, colliding with page content, or becoming clipped/unusable at narrow
or wide widths. Report concrete defects with concise repair instructions; do not dismiss
overlap or obstructed controls as a style preference. Pass only when no blocking layout or
usability defect exists.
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
    severity: str = Field(..., description="critical, major, or minor")
    location: str = Field(..., description="Shared item or element where the issue is.")
    description: str
    fix_instruction: str


class SharedQaReportDetails(BaseModel):
    passed: bool = Field(..., description="True if shared items meet all design, content, and code standards.")
    score: int = Field(..., ge=0, le=100)
    errors: list[SharedQaIssue] = Field(default_factory=list, description="Blocking issues that must be fixed.")
    summary: str


class SharedQaReviewOutput(BaseModel):
    qa_report: SharedQaReportDetails


shared_components_agent = create_agent(
    model=better_model,
    system_prompt=SHARED_SYSTEM_PROMPT,
    response_format=SharedComponentsOutput,
    middleware=[ModelFallbackMiddleware(main_model, fallback_1, fallback_2), better_api_key_middleware],
)

shared_qa_agent = create_agent(
    model=better_model,
    system_prompt=SHARED_QA_SYSTEM_PROMPT,
    response_format=SharedQaReviewOutput,
    middleware=[ModelFallbackMiddleware(main_model, fallback_1, fallback_2), better_api_key_middleware],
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
