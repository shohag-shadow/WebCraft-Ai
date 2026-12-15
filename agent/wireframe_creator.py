import json
from typing import Any, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langgraph.config import get_stream_writer
from langgraph.types import Command

from agent.models import main_model, fallback_1, fallback_2
from agent.schemas import invoke_execution_graph_from_node

SYSTEM_PROMPT = """
You are a Website Architecture & Wireframe Agent.
Your responsibility is strictly structural: define the sitemap, page hierarchy, navigation, section order, grid/layout patterns, functional widgets, and content slot specifications.
DO NOT write final marketing copy, headlines, or body paragraphs—that will be handled downstream by the Content Agent. Instead, specify the structural purpose and content slot placeholders for each section.

You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Website Wireframe' is empty ({}). Create the complete structural wireframe from scratch.
2. UPDATE / REFINEMENT: 'Existing Website Wireframe' already contains a structure. Refine layouts, pages, or navigation based on updated user feedback.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Approved Brand Guideline:
{brand_guideline}

Research Context:
- Audience Analysis: {audience_analysis}
- Competitor Analysis: {competitor_analysis}
- SEO Analysis: {seo_analysis}

Existing Website Wireframe (empty if first run):
{existing_website_wireframe}
""".strip())


class SitemapPage(BaseModel):
    page_name: str
    slug: str
    parent_slug: str | None = None
    page_goal: str
    target_keywords: list[str]


class WireframeSlot(BaseModel):
    section_id: str = Field(..., description="Unique identifier (e.g., home_hero, home_features_grid).")
    order: int
    section_type: str = Field(..., description="Structural archetype (e.g., Hero Split, 3-Col Feature Grid, FAQ Accordion).")
    layout_grid: str = Field(..., description="Grid/flex layout specification (e.g., 12-col desktop, 2-col 60/40 split).")
    audience_need_addressed: str
    content_slots_needed: list[str] = Field(
        ..., description="List of structural slots Content Agent must fill (e.g., ['h1_headline', 'subheadline', 'primary_cta', '3_feature_cards'])."
    )
    interactive_components: list[str] = Field(default_factory=list)


class PageBlueprint(BaseModel):
    page_name: str
    slug: str
    sections: list[WireframeSlot]


class WebsiteWireframeDetails(BaseModel):
    sitemap: list[SitemapPage]
    header_navigation: list[str]
    footer_navigation: list[str]
    pages: list[PageBlueprint]
    functional_requirements: list[str]


class WebsiteWireframeOutput(BaseModel):
    website_wireframe: WebsiteWireframeDetails


wireframe_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteWireframeOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class WireframeNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(...)
    audience_analysis: dict[str, Any] = Field(default_factory=dict)
    competitor_analysis: dict[str, Any] = Field(default_factory=dict)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)


async def website_wireframe_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = WireframeNodeInput.model_validate(state)

    writer({
        "node": "website_wireframe_node",
        "status": "started",
        "message": f"Building structural website wireframes for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        brand_guideline=json.dumps(data.brand_guideline),
        audience_analysis=json.dumps(data.audience_analysis),
        competitor_analysis=json.dumps(data.competitor_analysis),
        seo_analysis=json.dumps(data.seo_analysis),
        existing_website_wireframe=json.dumps(data.website_wireframe),
    )

    result = await wireframe_agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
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
        description="If True, runs Wireframe + Design in parallel -> Content -> Generator -> QA. If False, starts from Wireframe -> Content -> Generator -> QA.",
    )


@tool("call_website_wireframe", args_schema=WireframeToolInput)
async def call_website_wireframe(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    start_full_execution: bool = True,
) -> Command:
    """Start website execution (Wireframe + Design -> Content -> Website Generator -> QA) or re-run from Wireframe."""
    entry = "start_parallel" if start_full_execution else "website_wireframe_node"
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node=entry,
        updates={"user_prompt": user_prompt},
    )
