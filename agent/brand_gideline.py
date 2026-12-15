import json
from typing import Any
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool

from agent.models import (
    main_model,
    fallback_1,
    fallback_2,
)

SYSTEM_PROMPT = """
You are a Brand Guideline Agent.
You will receive brand context along with completed Niche Analysis, Audience Analysis, Competitor Analysis, and SEO Analysis outputs.
Synthesize all strategic insights to generate a cohesive, actionable brand guideline covering:
- Brand positioning (differentiated value proposition and market stance)
- Brand personality and tone of voice
- Brand messaging (tagline, core pillars, and elevator pitch)
- Brand color palette (primary, secondary, accent, and background colors with hex codes and usage rationale)
- Typography recommendations (heading and body font pairings, hierarchy, and styling rationale)
- Logo direction and visual identity
- Image and illustration guidelines
- UI/UX design direction (layout style, component feel, interaction patterns, accessibility)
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
""".strip())


class ColorSwatch(BaseModel):
    name: str = Field(..., description="Descriptive color name (e.g., Deep Midnight Navy).")
    hex_code: str = Field(..., description="Hex color code (e.g., #0F172A).")
    usage: str = Field(..., description="Where and how this color should be applied.")


class BrandColorPalette(BaseModel):
    primary: ColorSwatch = Field(..., description="Primary brand color representing core identity.")
    secondary: ColorSwatch = Field(..., description="Secondary supporting color for contrast and balance.")
    accent: ColorSwatch = Field(..., description="Accent color for CTAs, highlights, and interactive states.")
    background: ColorSwatch = Field(..., description="Primary canvas/background color for readability.")


class TypographyRecommendations(BaseModel):
    heading_font: str = Field(..., description="Recommended font family and weight range for headings.")
    body_font: str = Field(..., description="Recommended font family and weight range for body copy.")
    pairing_rationale: str = Field(..., description="Why this font pairing fits the brand personality and audience.")
    hierarchy_guidelines: list[str] = Field(
        ..., description="Rules for font sizing, line height, letter spacing, and emphasis."
    )


class BrandMessaging(BaseModel):
    tagline: str = Field(..., description="Memorable, concise brand tagline.")
    elevator_pitch: str = Field(..., description="2-3 sentence summary of what the brand does and why it matters.")
    key_messaging_pillars: list[str] = Field(
        ..., description="Core value themes that anchor website headlines and copy."
    )


class BrandGuidelineDetails(BaseModel):
    brand_positioning: str = Field(
        ..., description="Clear positioning statement differentiating the brand from competitors."
    )
    brand_personality_and_tone_of_voice: list[str] = Field(
        ..., description="Core personality traits and practical copywriting tone rules (do's and don'ts)."
    )
    brand_messaging: BrandMessaging = Field(
        ..., description="Tagline, elevator pitch, and core messaging pillars."
    )
    color_palette: BrandColorPalette = Field(
        ..., description="Structured color palette covering primary, secondary, accent, and background."
    )
    typography: TypographyRecommendations = Field(
        ..., description="Heading and body typography recommendations and usage rules."
    )
    logo_direction_and_visual_identity: list[str] = Field(
        ..., description="Logo style direction (wordmark, icon, geometric, etc.), grid feel, and visual motifs."
    )
    image_and_illustration_guidelines: list[str] = Field(
        ..., description="Art direction for photography, custom illustrations, iconography, and visual mood."
    )
    ui_ux_design_direction: list[str] = Field(
        ..., description="Interface style (e.g., clean editorial, modern SaaS), spacing, motion, and UX priorities."
    )
    design_inspiration_and_visual_references: list[str] = Field(
        ..., description="Curated aesthetic references, design movements, or benchmark visual directions."
    )


class BrandGuidelineOutput(BaseModel):
    brand_guideline: BrandGuidelineDetails = Field(
        ..., description="Complete brand guideline structured under the 'brand_guideline' key."
    )


brand_guideline_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=BrandGuidelineOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class BrandGuidelineInput(BaseModel):
    brand_name: str = Field(..., min_length=1, description="The name of the brand.")
    user_prompt: str = Field(..., min_length=1, description="The user's request or context.")
    business_niche: str = Field(..., min_length=1, description="The specific industry or business niche.")
    industry_characteristics: list[str] = Field(
        ..., min_length=1, description="Key characteristics from the niche analysis."
    )
    business_challenges: list[str] = Field(
        ..., min_length=1, description="Common pain points from the niche analysis."
    )
    typical_services_and_offerings: list[str] = Field(
        ..., min_length=1, description="Standard services or products from the niche analysis."
    )
    relevant_terminology: list[str] = Field(
        ..., min_length=1, description="Industry jargon and domain keywords from the niche analysis."
    )
    audience_analysis: dict[str, Any] = Field(
        ..., description="Output dictionary from the Audience Analysis Agent."
    )
    competitor_analysis: dict[str, Any] = Field(
        ..., description="Output dictionary from the Competitor Analysis Agent."
    )
    seo_analysis: dict[str, Any] = Field(
        ..., description="Output dictionary from the SEO Analysis Agent."
    )


async def _generate_brand_guideline(data: BrandGuidelineInput) -> dict[str, dict[str, Any]]:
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
    )

    result = await brand_guideline_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: BrandGuidelineOutput = result["structured_response"]
    return structured.model_dump()


@tool("call_brand_guideline", args_schema=BrandGuidelineInput)
async def call_brand_guideline(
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
) -> str:
    """Generate a comprehensive brand guideline (positioning, voice, messaging, palette, typography, logo, imagery, UI/UX) from prior analyses."""
    validated_input = BrandGuidelineInput(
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
    )
    output_dict = await _generate_brand_guideline(validated_input)
    return json.dumps(output_dict)


async def brand_guideline_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to generate brand guidelines directly from state with Pydantic validation."""
    validated_input = BrandGuidelineInput.model_validate(state)
    return await _generate_brand_guideline(validated_input)
