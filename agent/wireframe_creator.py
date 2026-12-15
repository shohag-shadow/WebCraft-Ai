import json
from typing import Any, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langchain.messages import ToolMessage
from langgraph.config import get_stream_writer
from langgraph.types import Command

from agent.models import main_model, fallback_1, fallback_2
from agent.schemas import invoke_graph_from_node

SYSTEM_PROMPT = """
You are a Website Architecture & Wireframe Agent.
You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Website Wireframe' is empty ({}). Generate a complete website architecture and wireframe specification from scratch.
2. UPDATE / REFINEMENT: 'Existing Website Wireframe' already contains previous wireframes. Preserve approved layouts while updating specific pages, sections, navigation, or features based on user feedback.

Your architecture and wireframes must remain strictly consistent with the approved brand guidelines and research findings, delivering:
1. Sitemap
2. Page hierarchy
3. Homepage wireframe
4. Individual page wireframes
5. Section-by-section content requirements
6. Navigation structure
7. Functional requirements
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Niche Analysis Context:
- Industry Characteristics: {industry_characteristics}
- Business Challenges: {business_challenges}
- Typical Services & Offerings: {typical_services_and_offerings}
- Relevant Terminology: {relevant_terminology}

Audience Analysis:
{audience_analysis}

Competitor Analysis:
{competitor_analysis}

SEO Analysis:
{seo_analysis}

Approved Brand Guideline:
{brand_guideline}

Existing Website Wireframe (empty if first run):
{existing_website_wireframe}
""".strip())


class SitemapEntry(BaseModel):
    page_name: str
    slug: str
    page_type: str
    page_goal: str
    target_keywords: list[str]


class PageHierarchyNode(BaseModel):
    page_name: str
    slug: str
    parent_slug: str | None = None
    depth_level: int
    internal_links_to: list[str]


class NavMenuItem(BaseModel):
    label: str
    slug: str
    children: list[str] = Field(default_factory=list)


class NavigationStructure(BaseModel):
    primary_header_menu: list[NavMenuItem]
    header_primary_cta: str
    header_secondary_cta: str | None = None
    mobile_menu_priorities: list[str]
    footer_navigation: list[str]


class SectionContentRequirement(BaseModel):
    headline_direction: str
    body_copy_points: list[str]
    visual_and_media_assets: list[str]
    ui_and_brand_application: str


class WireframeSection(BaseModel):
    section_order: int
    section_name: str
    layout_structure: str
    addressed_audience_need: str
    seo_and_keyword_integration: str
    content_requirements: SectionContentRequirement
    primary_cta: str | None = None
    secondary_cta: str | None = None


class PageWireframe(BaseModel):
    page_name: str
    slug: str
    layout_summary: str
    sections: list[WireframeSection]


class FunctionalRequirement(BaseModel):
    feature_name: str
    applicable_pages: list[str]
    behavior_and_specs: str
    priority: str


class WebsiteWireframeDetails(BaseModel):
    architecture_rationale: str
    sitemap: list[SitemapEntry]
    page_hierarchy: list[PageHierarchyNode]
    homepage_wireframe: PageWireframe
    individual_page_wireframes: list[PageWireframe]
    navigation_structure: NavigationStructure
    functional_requirements: list[FunctionalRequirement]


class WebsiteWireframeOutput(BaseModel):
    website_wireframe: WebsiteWireframeDetails


website_wireframe_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteWireframeOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class WebsiteWireframeNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(..., min_length=1)
    business_challenges: list[str] = Field(..., min_length=1)
    typical_services_and_offerings: list[str] = Field(..., min_length=1)
    relevant_terminology: list[str] = Field(..., min_length=1)
    audience_analysis: dict[str, Any] = Field(...)
    competitor_analysis: dict[str, Any] = Field(...)
    seo_analysis: dict[str, Any] = Field(...)
    brand_guideline: dict[str, Any] = Field(...)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)


async def website_wireframe_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = WebsiteWireframeNodeInput.model_validate(state)

    writer({
        "node": "website_wireframe_node",
        "status": "started",
        "message": f"Generating website architecture and wireframes for '{data.brand_name}'...",
    })

    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
        audience_analysis=json.dumps(data.audience_analysis),
        competitor_analysis=json.dumps(data.competitor_analysis),
        seo_analysis=json.dumps(data.seo_analysis),
        brand_guideline=json.dumps(data.brand_guideline),
        existing_website_wireframe=json.dumps(data.website_wireframe),
    )

    result = await website_wireframe_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: WebsiteWireframeOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "website_wireframe_node",
        "status": "completed",
        "message": "Website wireframes generated.",
        "data": output_dict,
    })

    return output_dict


class WebsiteWireframeToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Specific user feedback or wireframe requests.")


@tool("call_website_wireframe", args_schema=WebsiteWireframeToolInput)
async def call_website_wireframe(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
) -> Command:
    """Generate or refine website architecture and wireframes after the brand guideline is approved."""
    if not runtime.state.get("brand_guideline_approved"):
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content="Error: Brand guideline has not been approved yet. Ask the user for approval and call `approve_brand_guideline` first.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ]
            }
        )

    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="website_wireframe_node",
        updates={"user_prompt": user_prompt},
    )
