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
You are a Website Copywriting & Content Agent.
You receive the structural Website Wireframe, the UI Design System, the approved Brand Guideline (tone of voice & messaging), and SEO keywords.
Write complete, conversion-focused, SEO-optimized website copy filling every single page and `section_id` defined in the Website Wireframe.

You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Website Content' is empty ({}). Write all copy from scratch.
2. UPDATE / REFINEMENT: 'Existing Website Content' already exists. Refine specific headlines, CTAs, or page copy based on user feedback while preserving approved sections.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Approved Brand Guideline:
{brand_guideline}

SEO Analysis:
{seo_analysis}

Audience Analysis:
{audience_analysis}

Website Wireframe (fill every page and section_id):
{website_wireframe}

Design System Context:
{design_system}

Existing Website Content (empty if first run):
{existing_website_content}
""".strip())


class SectionCopy(BaseModel):
    section_id: str = Field(..., description="Must match section_id from Website Wireframe.")
    eyebrow: str | None = None
    headline: str
    subheadline: str | None = None
    body_paragraphs: list[str] = Field(default_factory=list)
    bullet_items: list[str] = Field(default_factory=list)
    primary_cta_label: str | None = None
    secondary_cta_label: str | None = None
    image_alt_text: str | None = None


class PageCopy(BaseModel):
    slug: str
    meta_title: str
    meta_description: str
    sections: list[SectionCopy]


class WebsiteContentDetails(BaseModel):
    global_navbar_cta: str
    global_footer_tagline: str
    pages: list[PageCopy]


class WebsiteContentOutput(BaseModel):
    website_content: WebsiteContentDetails


content_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteContentOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class ContentNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(...)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)
    audience_analysis: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(...)
    design_system: dict[str, Any] = Field(...)
    website_content: dict[str, Any] = Field(default_factory=dict)


async def content_generator_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = ContentNodeInput.model_validate(state)

    writer({
        "node": "content_generator_node",
        "status": "started",
        "message": f"Writing SEO-aligned website copy for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        brand_guideline=json.dumps(data.brand_guideline),
        seo_analysis=json.dumps(data.seo_analysis),
        audience_analysis=json.dumps(data.audience_analysis),
        website_wireframe=json.dumps(data.website_wireframe),
        design_system=json.dumps(data.design_system),
        existing_website_content=json.dumps(data.website_content),
    )

    result = await content_agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
    structured: WebsiteContentOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "content_generator_node",
        "status": "completed",
        "message": "Website content completed.",
        "data": output_dict,
    })
    return output_dict


class ContentToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Feedback to refine copy, headlines, or CTAs.")


@tool("call_content_generator", args_schema=ContentToolInput)
async def call_content_generator(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
) -> Command:
    """Re-run the Content Agent with updated copywriting feedback and regenerate the website + QA."""
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node="content_generator_node",
        updates={"user_prompt": user_prompt},
    )
