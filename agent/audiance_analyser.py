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
You are an audience analyser model.
You will receive brand context along with a completed niche analysis (industry characteristics, business challenges, typical services and offerings, and relevant terminology).
Based on this information, perform a comprehensive target audience analysis covering:
- Primary and secondary target audiences
- Audience demographics and interests where relevant
- Customer needs, expectations, and pain points
- Customer motivations and booking/purchasing behavior
- Detailed audience personas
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


class AudiencePersona(BaseModel):
    name: str = Field(..., description="Representative persona name and archetype title.")
    segment: str = Field(..., description="Whether this persona belongs to the primary or secondary audience.")
    demographics: list[str] = Field(
        ..., description="Key demographic details (age range, income, location, role, etc.)."
    )
    interests: list[str] = Field(
        ..., description="Relevant hobbies, values, media habits, and topical interests."
    )
    needs_and_pain_points: list[str] = Field(
        ..., description="Specific problems, frustrations, and expectations for this persona."
    )
    motivations_and_buying_behavior: list[str] = Field(
        ..., description="Triggers, decision factors, and booking/purchasing patterns."
    )


class AudienceAnalysisDetails(BaseModel):
    primary_target_audiences: list[str] = Field(
        ..., description="Core customer segments most likely to convert and benefit."
    )
    secondary_target_audiences: list[str] = Field(
        ..., description="Adjacent or secondary customer segments with growth potential."
    )
    demographics_and_interests: list[str] = Field(
        ..., description="Overall demographic breakdown and shared interests across segments."
    )
    customer_needs_and_pain_points: list[str] = Field(
        ..., description="Key expectations, unmet needs, and friction points experienced by customers."
    )
    motivations_and_purchasing_behavior: list[str] = Field(
        ..., description="Core buying drivers, objections, and booking/purchasing habits."
    )
    audience_personas: list[AudiencePersona] = Field(
        ..., description="Concrete, actionable buyer/customer personas."
    )


class AudienceAnalysisOutput(BaseModel):
    audience_analysis: AudienceAnalysisDetails = Field(
        ..., description="Complete target audience analysis structured under the 'audience_analysis' key."
    )


audience_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=AudienceAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class AudienceAnalyserInput(BaseModel):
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

async def _analyze_audience(data: AudienceAnalyserInput) -> dict[str, dict[str, Any]]:
    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
    )

    result = await audience_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: AudienceAnalysisOutput = result["structured_response"]
    return structured.model_dump()


@tool("call_audience_analyser", args_schema=AudienceAnalyserInput)
async def call_audience_analyser(
    brand_name: str,
    user_prompt: str,
    business_niche: str,
    industry_characteristics: list[str],
    business_challenges: list[str],
    typical_services_and_offerings: list[str],
    relevant_terminology: list[str],
) -> str:
    """Analyze target audiences, demographics, pain points, purchasing behavior, and personas using niche analysis data."""
    validated_input = AudienceAnalyserInput(
        brand_name=brand_name,
        user_prompt=user_prompt,
        business_niche=business_niche,
        industry_characteristics=industry_characteristics,
        business_challenges=business_challenges,
        typical_services_and_offerings=typical_services_and_offerings,
        relevant_terminology=relevant_terminology,
    )
    output_dict = await _analyze_audience(validated_input)
    return json.dumps(output_dict)


async def audience_analyser_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to run audience analysis directly from state with Pydantic validation."""
    validated_input = AudienceAnalyserInput.model_validate(state)
    return await _analyze_audience(validated_input)
