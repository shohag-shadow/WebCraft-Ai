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
from agent.schemas import invoke_graph_from_node

SYSTEM_PROMPT = """
You are a Brand Guideline Agent.
You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Brand Guideline' is empty ({}). Synthesize all strategic inputs (Niche, Audience, Competitor, and SEO analyses) to generate a complete brand guideline from scratch.
2. UPDATE / REFINEMENT: 'Existing Brand Guideline' already contains a previous guideline. Preserve approved brand elements while updating, refining, or adjusting specific sections (such as colors, typography, tone, positioning, or UI/UX direction) based on updated inputs or user feedback.

Include:
- Brand positioning
- Brand personality and tone of voice
- Brand messaging
- Brand color palette (primary, secondary, accent, background)
- Typography recommendations (heading and body fonts)
- Logo direction and visual identity
- Image and illustration guidelines
- UI/UX design direction
- Design inspiration and visual references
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

Existing Brand Guideline (empty if first run):
{existing_brand_guideline}
""".strip())


class ColorSwatch(BaseModel):
    name: str
    hex_code: str
    usage: str


class BrandColorPalette(BaseModel):
    primary: ColorSwatch
    secondary: ColorSwatch
    accent: ColorSwatch
    background: ColorSwatch


class TypographyRecommendations(BaseModel):
    heading_font: str
    body_font: str
    pairing_rationale: str
    hierarchy_guidelines: list[str]


class BrandMessaging(BaseModel):
    tagline: str
    elevator_pitch: str
    key_messaging_pillars: list[str]


class BrandGuidelineDetails(BaseModel):
    brand_positioning: str
    brand_personality_and_tone_of_voice: list[str]
    brand_messaging: BrandMessaging
    color_palette: BrandColorPalette
    typography: TypographyRecommendations
    logo_direction_and_visual_identity: list[str]
    image_and_illustration_guidelines: list[str]
    ui_ux_design_direction: list[str]
    design_inspiration_and_visual_references: list[str]


class BrandGuidelineOutput(BaseModel):
    brand_guideline: BrandGuidelineDetails


brand_guideline_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=BrandGuidelineOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class BrandGuidelineNodeInput(BaseModel):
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
    brand_guideline: dict[str, Any] = Field(default_factory=dict)


async def brand_guideline_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = BrandGuidelineNodeInput.model_validate(state)

    writer({
        "node": "brand_guideline_node",
        "status": "started",
        "message": f"Synthesizing brand guidelines for '{data.brand_name}'...",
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
        existing_brand_guideline=json.dumps(data.brand_guideline),
    )

    result = await brand_guideline_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: BrandGuidelineOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "brand_guideline_node",
        "status": "completed",
        "message": "Brand guidelines generated.",
        "data": output_dict,
    })

    return output_dict


class BrandGuidelineToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Specific user feedback or edits for the brand guideline.")
    audience_analysis: Optional[dict[str, Any]] = Field(default=None, description="Updated audience analysis, if changed.")
    competitor_analysis: Optional[dict[str, Any]] = Field(default=None, description="Updated competitor analysis, if changed.")
    seo_analysis: Optional[dict[str, Any]] = Field(default=None, description="Updated SEO analysis, if changed.")


@tool("call_brand_guideline", args_schema=BrandGuidelineToolInput)
async def call_brand_guideline(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    audience_analysis: Optional[dict[str, Any]] = None,
    competitor_analysis: Optional[dict[str, Any]] = None,
    seo_analysis: Optional[dict[str, Any]] = None,
) -> Command:
    """Start or re-run the pipeline directly from the Brand Guideline node with user feedback or updated inputs."""
    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="brand_guideline_node",
        updates={
            "user_prompt": user_prompt,
            "audience_analysis": audience_analysis,
            "competitor_analysis": competitor_analysis,
            "seo_analysis": seo_analysis,
        },
    )
