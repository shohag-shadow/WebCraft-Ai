import json
from typing import Any, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langgraph.config import get_stream_writer
from langgraph.types import Command

from agent.limits import AgentLimitsMiddleware
from logging_config import traced_node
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
Plan a useful, modern static site with 2-3 distinct pages. Put Home first unless the user
requests a different page order. Within the supported 2-3 page range, preserve requested
page names, order, and purposes. Prioritize the user's explicit requirements, audience,
and approved brand guideline when planning the page structure. Use SEO keywords and page
suggestions only as planning signals for relevant page goals, sections, and content slots;
do not write keyword copy, SEO metadata, or otherwise generate SEO content. The content
agent is responsible for writing the page copy and metadata. Keep the structure focused:
include the sections needed to meet the request, but do not add generic or redundant ones.

Treat the user's requested section structure as a requirement: preserve section names,
counts, order, types, hierarchy, and content slots instead of replacing them with a
generic template. The 2-4 section range (home 3-4) is a default only when the user has
not specified a structure; never truncate a requested structure to fit that default. When
choosing freely, prefer the lower end: about 2-3 sections on inner pages and 3-4 on home,
with no extra section that does not serve the page goal. Give every section a unique id,
order, type, and a brief content-slot list of about 2-4 slots, and use lowercase slugs. Do
not write final copy, invent business facts, or add backend-dependent features.
Preserve existing structure when editing unless the user asks to change it.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Approved Brand Guideline:
{brand_guideline}

SEO keywords:
{seo_keywords}

Existing Website Wireframe (empty if first run):
{existing_website_wireframe}
""".strip())


class WireframeSlot(BaseModel):
    section_id: str = Field(..., description="Unique identifier (e.g., home_hero, home_features).")
    order: int
    section_type: str = Field(..., description="Simple section type (e.g., Hero, Feature List, About, Contact).")
    content_slots_needed: list[str] = Field(
        ..., description="Short content slots for this section (e.g., headline, short_text, cta_label)."
    )


class PageBlueprint(BaseModel):
    page_name: str
    slug: str
    page_goal: str
    sections: list[WireframeSlot] = Field(min_length=1)


class WebsiteWireframeDetails(BaseModel):
    pages: list[PageBlueprint] = Field(
        ...,
        min_length=2,
        max_length=3,
        description="2 to 3 pages. Home first, inner pages fit the business.",
    )


class WebsiteWireframeOutput(BaseModel):
    website_wireframe: WebsiteWireframeDetails


wireframe_agent = create_agent(
    model=better_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteWireframeOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("wireframe_agent"),
    ],
)


class WireframeNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(default_factory=dict)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)


def _seo_keywords(seo_analysis: Any) -> dict[str, Any]:
    from agent.pages import unwrap_nested

    seo = unwrap_nested(seo_analysis, "seo_analysis")
    return {
        "primary_keywords": seo.get("primary_keywords", []),
        "secondary_keywords": seo.get("secondary_keywords", []),
    }


@traced_node
async def website_wireframe_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = WireframeNodeInput.model_validate(state)

    writer({
        "node": "website_wireframe_node",
        "status": "started",
        "message": f"Building simple website wireframe for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        brand_guideline=json.dumps(data.brand_guideline),
        seo_keywords=json.dumps(_seo_keywords(data.seo_analysis)),
        existing_website_wireframe=json.dumps(data.website_wireframe),
    )

    result = await run_agent_call(
        wireframe_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name="wireframe_agent",
    )
    structured: WebsiteWireframeOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "website_wireframe_node",
        "status": "completed",
        "message": "Website wireframe structure completed.",
        "data": output_dict,
    })
    return output_dict


class WireframeToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Feedback to refine wireframe structure.")
    start_full_execution: bool = Field(
        default=True,
        description="If True, runs Wireframe + Design in parallel -> Content -> shared header/footer -> per-page Generator + QA. If False, starts from Wireframe.",
    )


@tool("call_website_wireframe", args_schema=WireframeToolInput)
async def call_website_wireframe(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    start_full_execution: bool = True,
) -> Command:
    """Start website execution (Wireframe + Design -> Content -> shared header/footer -> per-page Website Generator + QA) or re-run from Wireframe."""
    entry = "start_parallel" if start_full_execution else "website_wireframe_node"
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node=entry,
        updates={"user_prompt": user_prompt},
    )
