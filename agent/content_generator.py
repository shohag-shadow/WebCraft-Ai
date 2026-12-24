import json
from typing import Any, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langgraph.config import get_stream_writer
from langgraph.types import Command

from logging_config import traced_node
from agent.limits import AgentLimitsMiddleware
from agent.models import main_model, fallback_1, fallback_2, main_api_key_middleware
from agent.pages import unwrap_nested
from agent.runtime import run_agent_call
from agent.schemas import invoke_execution_graph_from_node

SYSTEM_PROMPT = """
Write the minimum useful copy needed to satisfy the supplied wireframe and user request.
Preserve every supplied page, slug, order, section_id, and section purpose; add no pages or
sections. Follow the approved brand guideline for voice, positioning, and messaging.
Use one concise headline and one short, clear sentence per section; add a second sentence only
when needed for clarity. Include list items only when the wireframe calls for a list, with at
most 3 brief items. Avoid filler, repetition, generic claims, and unnecessary explanations.
Cover the SEO agent's relevant primary, secondary, and long-tail keyword suggestions across
the most suitable pages, prioritizing primary keywords and using each phrase naturally.
Do not force keywords into unrelated copy or repeat them for density. Never invent business
facts, offers, locations, or guarantees; keep unknown details general. Keep meta titles and
descriptions concise and relevant. Preserve existing approved copy unless the user requests
a change.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Approved Brand Guideline:
{brand_guideline}

SEO keywords:
{seo_keywords}

Website Wireframe (fill every page and section_id):
{website_wireframe}

Existing Website Content (empty if first run):
{existing_website_content}
""".strip())


class SectionCopy(BaseModel):
    section_id: str = Field(..., description="Must match section_id from Website Wireframe.")
    headline: str = Field(..., max_length=100)
    body: str = Field(..., max_length=280, description="1-2 short sentences.")
    items: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="At most 3 short points when the section asks for a list.",
    )
    cta_label: str | None = Field(default=None, max_length=40)


class PageCopy(BaseModel):
    slug: str
    meta_title: str = Field(..., max_length=60)
    meta_description: str = Field(..., max_length=160)
    sections: list[SectionCopy] = Field(min_length=2, max_length=4)


class WebsiteContentDetails(BaseModel):
    global_navbar_cta: str = Field(..., max_length=40)
    global_footer_tagline: str = Field(..., max_length=120)
    pages: list[PageCopy] = Field(min_length=2, max_length=3)


class WebsiteContentOutput(BaseModel):
    website_content: WebsiteContentDetails


content_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=WebsiteContentOutput,
    middleware=[
        ModelFallbackMiddleware(fallback_1, fallback_2),
        main_api_key_middleware,
        AgentLimitsMiddleware("content_agent"),
    ],
)


class ContentNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(...)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(...)
    website_content: dict[str, Any] = Field(default_factory=dict)


def _seo_keywords(seo_analysis: Any) -> dict[str, Any]:
    seo = unwrap_nested(seo_analysis, "seo_analysis")
    return {
        "primary_keywords": seo.get("primary_keywords", []),
        "secondary_keywords": seo.get("secondary_keywords", []),
        "long_tail_keywords": seo.get("long_tail_keywords", []),
    }


@traced_node
async def content_generator_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = ContentNodeInput.model_validate(state)

    writer({
        "node": "content_generator_node",
        "status": "started",
        "message": f"Writing website copy for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        brand_guideline=json.dumps(data.brand_guideline),
        seo_keywords=json.dumps(_seo_keywords(data.seo_analysis)),
        website_wireframe=json.dumps(data.website_wireframe),
        existing_website_content=json.dumps(data.website_content),
    )

    result = await run_agent_call(
        content_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name="content_agent",
    )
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
