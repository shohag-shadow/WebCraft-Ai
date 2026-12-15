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
You are an SEO analysis model.
You will receive brand context along with a completed niche analysis (industry characteristics, business challenges, typical services and offerings, and relevant terminology).
Based on this information, prepare a comprehensive SEO analysis covering:
- Primary and secondary keywords
- Search intent breakdown (informational, commercial, transactional, navigational)
- Relevant long-tail keywords
- Recommended SEO-friendly website structure and URL hierarchy
- Important landing pages and content topics
- An actionable initial SEO strategy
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


class KeywordIntentItem(BaseModel):
    keyword: str = Field(..., description="Target keyword or search phrase.")
    intent: str = Field(..., description="Search intent (e.g., Informational, Commercial, Transactional, Navigational).")
    target_page_type: str = Field(..., description="Best page type to target this keyword (e.g., Homepage, Service Page, Blog).")


class LandingPageSuggestion(BaseModel):
    page_title: str = Field(..., description="Proposed landing page or content topic title.")
    suggested_slug: str = Field(..., description="Clean, SEO-friendly URL slug (e.g., /services/cloud-migration).")
    target_keywords: list[str] = Field(..., description="Primary and long-tail keywords this page should target.")
    purpose: str = Field(..., description="Conversion or traffic goal for this page.")


class SeoAnalysisDetails(BaseModel):
    primary_keywords: list[str] = Field(
        ..., description="High-priority core keywords representing main offerings."
    )
    secondary_keywords: list[str] = Field(
        ..., description="Supporting topical keywords and service variations."
    )
    long_tail_keywords: list[str] = Field(
        ..., description="Specific, lower-competition search queries with clear user intent."
    )
    search_intent_analysis: list[KeywordIntentItem] = Field(
        ..., description="Mapping of key search terms to user intent and target page types."
    )
    recommended_website_structure: list[str] = Field(
        ..., description="SEO-friendly site hierarchy, navigation siloing, and internal linking guidelines."
    )
    landing_pages_and_content_topics: list[LandingPageSuggestion] = Field(
        ..., description="High-impact landing pages and content ideas to build first."
    )
    initial_seo_strategy: list[str] = Field(
        ..., description="Step-by-step tactical priorities for on-page, technical, and content SEO."
    )


class SeoAnalysisOutput(BaseModel):
    seo_analysis: SeoAnalysisDetails = Field(
        ..., description="Complete SEO analysis structured under the 'seo_analysis' key."
    )


seo_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=SeoAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class SeoAnalyserInput(BaseModel):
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


async def _analyze_seo(data: SeoAnalyserInput) -> dict[str, dict[str, Any]]:
    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
    )

    result = await seo_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: SeoAnalysisOutput = result["structured_response"]
    return structured.model_dump()


@tool("call_seo_analyser", args_schema=SeoAnalyserInput)
async def call_seo_analyser(
    brand_name: str,
    user_prompt: str,
    business_niche: str,
    industry_characteristics: list[str],
    business_challenges: list[str],
    typical_services_and_offerings: list[str],
    relevant_terminology: list[str],
) -> str:
    """Analyze keywords, search intent, site architecture, landing pages, and initial SEO strategy using niche analysis data."""
    validated_input = SeoAnalyserInput(
        brand_name=brand_name,
        user_prompt=user_prompt,
        business_niche=business_niche,
        industry_characteristics=industry_characteristics,
        business_challenges=business_challenges,
        typical_services_and_offerings=typical_services_and_offerings,
        relevant_terminology=relevant_terminology,
    )
    output_dict = await _analyze_seo(validated_input)
    return json.dumps(output_dict)


async def seo_analyser_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to run SEO analysis directly from state with Pydantic validation."""
    validated_input = SeoAnalyserInput.model_validate(state)
    return await _analyze_seo(validated_input)
