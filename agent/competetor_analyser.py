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
You are a competitor analysis model.
You will receive brand context along with a completed niche analysis (industry characteristics, business challenges, typical services and offerings, and relevant terminology).
Based on this information, perform a comprehensive competitor analysis covering:
- Relevant competitors in the space
- Competitor websites and market positioning
- Common website structures and UX/functional features
- Competitor content strategies and core messaging
- Clear opportunities to differentiate the website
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
""".strip())


class CompetitorProfile(BaseModel):
    name: str = Field(..., description="Competitor name or archetype.")
    positioning: str = Field(..., description="How this competitor positions its value proposition in the market.")
    website_strengths: list[str] = Field(..., description="Notable UX, design, or conversion strengths.")
    website_weaknesses: list[str] = Field(..., description="Gaps, friction points, or missing features.")


class CompetitorAnalysisDetails(BaseModel):
    relevant_competitors: list[CompetitorProfile] = Field(
        ..., description="Key direct and indirect competitors with their positioning and website breakdown."
    )
    common_website_structures_and_features: list[str] = Field(
        ..., description="Standard navigation patterns, page layouts, interactive tools, and conversion features."
    )
    content_and_messaging_patterns: list[str] = Field(
        ..., description="Recurring tone of voice, headlines, trust signals, and content themes used by competitors."
    )
    differentiation_opportunities: list[str] = Field(
        ..., description="Actionable angles, features, and messaging gaps to make this website stand out."
    )


class CompetitorAnalysisOutput(BaseModel):
    competitor_analysis: CompetitorAnalysisDetails = Field(
        ..., description="Complete competitor analysis structured under the 'competitor_analysis' key."
    )


competitor_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=CompetitorAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class CompetitorAnalyserInput(BaseModel):
    brand_name: str = Field(..., min_length=1, description="The name of the brand to analyze.")
    user_prompt: str = Field(..., min_length=1, description="The user's request or context for the analysis.")
    business_niche: str = Field(..., min_length=1, description="The specific industry or business niche.")
    industry_characteristics: list[str] = Field(
        ..., min_length=1, description="Key characteristics and dynamics from the niche analysis."
    )
    business_challenges: list[str] = Field(
        ..., min_length=1, description="Common pain points and challenges from the niche analysis."
    )
    typical_services_and_offerings: list[str] = Field(
        ..., min_length=1, description="Standard services or products from the niche analysis."
    )
    relevant_terminology: list[str] = Field(
        ..., min_length=1, description="Industry jargon and domain keywords from the niche analysis."
    )


async def _analyze_competitors(data: CompetitorAnalyserInput) -> dict[str, dict[str, Any]]:
    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
    )

    result = await competitor_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: CompetitorAnalysisOutput = result["structured_response"]
    return structured.model_dump()


@tool("call_competitor_analyser", args_schema=CompetitorAnalyserInput)
async def call_competitor_analyser(
    brand_name: str,
    user_prompt: str,
    business_niche: str,
    industry_characteristics: list[str],
    business_challenges: list[str],
    typical_services_and_offerings: list[str],
    relevant_terminology: list[str],
) -> str:
    """Analyze competitors, their websites, structures, messaging, and differentiation opportunities using niche analysis data."""
    validated_input = CompetitorAnalyserInput(
        brand_name=brand_name,
        user_prompt=user_prompt,
        business_niche=business_niche,
        industry_characteristics=industry_characteristics,
        business_challenges=business_challenges,
        typical_services_and_offerings=typical_services_and_offerings,
        relevant_terminology=relevant_terminology,
    )
    output_dict = await _analyze_competitors(validated_input)
    return json.dumps(output_dict)


async def competitor_analyser_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to run competitor analysis directly from state with Pydantic validation."""
    validated_input = CompetitorAnalyserInput.model_validate(state)
    return await _analyze_competitors(validated_input)
