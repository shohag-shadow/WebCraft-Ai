import json
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain.tools import tool
from langchain_core.prompts import PromptTemplate
from pydantic import BaseModel, Field

from agent.models import (
    fallback_1,
    fallback_2,
    main_model,
)

SYSTEM_PROMPT = """
You are a Website Architecture & Wireframe Agent.
You will receive brand context, completed strategic research outputs (Niche, Audience, Competitor, and SEO analyses), and the user-approved Brand Guideline.

Your architecture and wireframes must remain strictly consistent with the approved brand guidelines (tone of voice, color system, typography, visual identity, UI/UX direction) and research findings.

Produce a comprehensive website architecture and wireframe specification delivering:
1. Sitemap (all required pages based on the business niche, slugs, page goals, and SEO targets)
2. Page hierarchy (parent-child information architecture, depth levels, and internal linking flow)
3. Homepage wireframe (ordered top-to-bottom section hierarchy with layout, brand styling, audience mapping, SEO focus, and CTAs)
4. Individual page wireframes (section-by-section layouts for every other core page in the sitemap)
5. Section-by-section content requirements (exact copy blocks, media/visual assets, trust signals, and microcopy needed per section)
6. Navigation structure (primary header menu, dropdowns, mobile menu priorities, and footer link architecture)
7. Functional requirements (interactive components, forms, booking/e-commerce flows, CMS needs, and technical integrations)
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template(
    """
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
""".strip()
)


class SitemapEntry(BaseModel):
    page_name: str = Field(
        ...,
        description="Human-readable page name (e.g., Home, Services, About, Contact).",
    )
    slug: str = Field(
        ...,
        description="SEO-friendly URL path (e.g., /, /services, /services/consulting).",
    )
    page_type: str = Field(
        ...,
        description="Role of the page (e.g., Core Landing Page, Service Detail, Conversion Page, Resource Hub).",
    )
    page_goal: str = Field(
        ...,
        description="Primary business and user objective for this page.",
    )
    target_keywords: list[str] = Field(
        ...,
        description="Primary and long-tail SEO keywords assigned to this page.",
    )


class PageHierarchyNode(BaseModel):
    page_name: str = Field(..., description="Page title.")
    slug: str = Field(..., description="URL path.")
    parent_slug: str | None = Field(
        default=None,
        description="Parent page slug (None for root/top-level pages).",
    )
    depth_level: int = Field(
        ...,
        description="Hierarchy depth (0 for Home, 1 for top-level sections, 2 for subpages).",
    )
    internal_links_to: list[str] = Field(
        ...,
        description="Slugs of key pages this page should link to for UX and SEO flow.",
    )


class NavMenuItem(BaseModel):
    label: str = Field(..., description="Visible navigation link text.")
    slug: str = Field(..., description="Destination URL path.")
    children: list[str] = Field(
        default_factory=list,
        description="Submenu or dropdown item labels/slugs.",
    )


class NavigationStructure(BaseModel):
    primary_header_menu: list[NavMenuItem] = Field(
        ...,
        description="Main header navigation items ordered left-to-right.",
    )
    header_primary_cta: str = Field(
        ...,
        description="Primary CTA button in the header.",
    )
    header_secondary_cta: str | None = Field(
        default=None,
        description="Optional secondary action in the header (e.g., Login, Phone).",
    )
    mobile_menu_priorities: list[str] = Field(
        ...,
        description="Key navigation items and sticky actions prioritized on mobile.",
    )
    footer_navigation: list[str] = Field(
        ...,
        description="Footer column groupings, utility links, and legal pages.",
    )


class SectionContentRequirement(BaseModel):
    headline_direction: str = Field(
        ...,
        description="H1/H2 angle and messaging hook aligned with brand voice and SEO.",
    )
    body_copy_points: list[str] = Field(
        ...,
        description="Key value propositions, proof points, or bullets required in this block.",
    )
    visual_and_media_assets: list[str] = Field(
        ...,
        description="Required imagery, illustrations, icons, or UI mockups matching brand guidelines.",
    )
    ui_and_brand_application: str = Field(
        ...,
        description="Color tokens (primary/secondary/accent/background) and typography hierarchy applied here.",
    )


class WireframeSection(BaseModel):
    section_order: int = Field(
        ...,
        description="1-based vertical order on the page.",
    )
    section_name: str = Field(
        ...,
        description="Wireframe block name (e.g., Hero, Pain Point Agitation, Services Grid, Testimonials).",
    )
    layout_structure: str = Field(
        ...,
        description="Grid/column structure and component pattern (e.g., 2-column split, 3-card bento grid).",
    )
    addressed_audience_need: str = Field(
        ...,
        description="Specific audience pain point, expectation, or buying trigger resolved by this section.",
    )
    seo_and_keyword_integration: str = Field(
        ...,
        description="Heading tag (H1/H2/H3), target keywords, and internal link anchors.",
    )
    content_requirements: SectionContentRequirement = Field(
        ...,
        description="Detailed copy, visual, and brand styling requirements for this section.",
    )
    primary_cta: str | None = Field(
        default=None,
        description="Primary CTA in this section, if applicable.",
    )
    secondary_cta: str | None = Field(
        default=None,
        description="Secondary CTA in this section, if applicable.",
    )


class PageWireframe(BaseModel):
    page_name: str = Field(..., description="Page title matching the sitemap.")
    slug: str = Field(..., description="URL path matching the sitemap.")
    layout_summary: str = Field(
        ...,
        description="Overall layout approach and conversion flow for this page.",
    )
    sections: list[WireframeSection] = Field(
        ...,
        description="Ordered top-to-bottom wireframe sections and content requirements.",
    )


class FunctionalRequirement(BaseModel):
    feature_name: str = Field(
        ...,
        description="Name of the functional capability (e.g., Appointment Booking Widget, Lead Capture Form).",
    )
    applicable_pages: list[str] = Field(
        ...,
        description="Pages where this feature appears.",
    )
    behavior_and_specs: str = Field(
        ...,
        description="User flow, validation, states, or third-party integration details.",
    )
    priority: str = Field(
        ...,
        description="Implementation priority (e.g., Must-Have MVP, Phase 2 Enhancement).",
    )


class WebsiteWireframeDetails(BaseModel):
    architecture_rationale: str = Field(
        ...,
        description=(
            "Summary explaining how the site structure aligns with the niche, "
            "research outputs, and approved brand guideline."
        ),
    )
    sitemap: list[SitemapEntry] = Field(
        ...,
        description="Deliverable 1: Complete list of required pages, slugs, goals, and target keywords.",
    )
    page_hierarchy: list[PageHierarchyNode] = Field(
        ...,
        description="Deliverable 2: Parent-child page hierarchy and internal linking structure.",
    )
    homepage_wireframe: PageWireframe = Field(
        ...,
        description="Deliverable 3: Complete top-to-bottom wireframe and section hierarchy for the Homepage.",
    )
    individual_page_wireframes: list[PageWireframe] = Field(
        ...,
        description=(
            "Deliverable 4 & 5: Individual page layouts with section-by-section "
            "content requirements for all non-home pages."
        ),
    )
    navigation_structure: NavigationStructure = Field(
        ...,
        description="Deliverable 6: Header, dropdown, mobile, and footer navigation structure.",
    )
    functional_requirements: list[FunctionalRequirement] = Field(
        ...,
        description="Deliverable 7: Interactive features, forms, and technical functionality required across the site.",
    )


class WebsiteWireframeOutput(BaseModel):
    website_wireframe: WebsiteWireframeDetails = Field(
        ...,
        description=(
            "Complete Phase 4 website architecture and wireframe deliverables "
            "under 'website_wireframe'."
        ),
    )


website_wireframe_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteWireframeOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class WebsiteWireframeInput(BaseModel):
    brand_name: str = Field(
        ...,
        min_length=1,
        description="The name of the brand.",
    )
    user_prompt: str = Field(
        ...,
        min_length=1,
        description="The user's request or context.",
    )
    business_niche: str = Field(
        ...,
        min_length=1,
        description="The specific industry or business niche.",
    )
    industry_characteristics: list[str] = Field(
        ...,
        min_length=1,
        description="Key characteristics from the niche analysis.",
    )
    business_challenges: list[str] = Field(
        ...,
        min_length=1,
        description="Common pain points from the niche analysis.",
    )
    typical_services_and_offerings: list[str] = Field(
        ...,
        min_length=1,
        description="Standard services or products from the niche analysis.",
    )
    relevant_terminology: list[str] = Field(
        ...,
        min_length=1,
        description="Industry jargon and domain keywords from the niche analysis.",
    )
    audience_analysis: dict[str, Any] = Field(
        ...,
        description="Output dictionary from the Audience Analysis Agent.",
    )
    competitor_analysis: dict[str, Any] = Field(
        ...,
        description="Output dictionary from the Competitor Analysis Agent.",
    )
    seo_analysis: dict[str, Any] = Field(
        ...,
        description="Output dictionary from the SEO Analysis Agent.",
    )
    brand_guideline: dict[str, Any] = Field(
        ...,
        description="Approved output dictionary from the Brand Guideline Agent.",
    )


async def _generate_website_wireframe(
    data: WebsiteWireframeInput,
) -> dict[str, dict[str, Any]]:
    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(
            data.typical_services_and_offerings
        ),
        relevant_terminology=json.dumps(data.relevant_terminology),
        audience_analysis=json.dumps(data.audience_analysis),
        competitor_analysis=json.dumps(data.competitor_analysis),
        seo_analysis=json.dumps(data.seo_analysis),
        brand_guideline=json.dumps(data.brand_guideline),
    )
    result = await website_wireframe_agent.ainvoke(
        {"messages": [{"role": "user", "content": formatted_user_prompt}]}
    )
    structured: WebsiteWireframeOutput = result["structured_response"]
    return structured.model_dump()


@tool("call_website_wireframe", args_schema=WebsiteWireframeInput)
async def call_website_wireframe(
    brand_name: str,
    user_prompt: str,
    business_niche: str,
    industry_characteristics: list[str],
    business_challenges: list[str],
    typical_services_and_offerings: list[str],
    relevant_terminology: list[str],
    audience_analysis: dict[str, Any],
    competitor_analysis: dict[str, Any],
    seo_analysis: dict[str, Any],
    brand_guideline: dict[str, Any],
) -> str:
    """Generate the sitemap, page hierarchy, homepage & individual page wireframes,
    content requirements, navigation, and functional specs from the approved
    brand guideline."""
    validated_input = WebsiteWireframeInput(
        brand_name=brand_name,
        user_prompt=user_prompt,
        business_niche=business_niche,
        industry_characteristics=industry_characteristics,
        business_challenges=business_challenges,
        typical_services_and_offerings=typical_services_and_offerings,
        relevant_terminology=relevant_terminology,
        audience_analysis=audience_analysis,
        competitor_analysis=competitor_analysis,
        seo_analysis=seo_analysis,
        brand_guideline=brand_guideline,
    )
    output_dict = await _generate_website_wireframe(validated_input)
    return json.dumps(output_dict)


async def website_wireframe_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to generate website wireframes directly from
    state with Pydantic validation."""
    validated_input = WebsiteWireframeInput.model_validate(state)
    return await _generate_website_wireframe(validated_input)