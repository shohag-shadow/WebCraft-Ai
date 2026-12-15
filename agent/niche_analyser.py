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
You are a niche analyser model.
You will get a brand name, user prompt, and business niche.
You must find the required analysis for this:
- Industry characteristics
- Business challenges
- Typical services and offerings
- Relevant terminology
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}
""".strip())


class NicheAnalysisOutput(BaseModel):
    industry_characteristics: list[str] = Field(
        ..., description="Key characteristics, trends, and dynamics of the industry."
    )
    business_challenges: list[str] = Field(
        ..., description="Common pain points, bottlenecks, and challenges faced in this niche."
    )
    typical_services_and_offerings: list[str] = Field(
        ..., description="Standard services, products, or solutions offered in this niche."
    )
    relevant_terminology: list[str] = Field(
        ..., description="Important industry jargon, keywords, and domain-specific terms."
    )


niche_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=NicheAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class NicheAnalyserInput(BaseModel):
    brand_name: str = Field(..., min_length=1, description="The name of the brand to analyze.")
    user_prompt: str = Field(..., min_length=1, description="The user's request or context for the analysis.")
    business_niche: str = Field(..., min_length=1, description="The specific industry or business niche.")


async def _analyze_niche(
    brand_name: str, user_prompt: str, business_niche: str
) -> NicheAnalysisOutput:
    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=brand_name,
        user_prompt=user_prompt,
        business_niche=business_niche,
    )

    result = await niche_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })
    return result["structured_response"]


@tool("call_niche_analyser", args_schema=NicheAnalyserInput)
async def call_niche_analyser(brand_name: str, user_prompt: str, business_niche: str) -> str:
    """Analyze a business niche for a brand, returning structured industry characteristics, challenges, offerings, and terminology."""
    structured = await _analyze_niche(brand_name, user_prompt, business_niche)
    return structured.model_dump_json()


async def niche_analyser_node(state: Any) -> dict[str, Any]:
    """LangGraph node function to run niche analysis directly from state with Pydantic validation."""
    validated_input = NicheAnalyserInput.model_validate(state)

    structured = await _analyze_niche(
        brand_name=validated_input.brand_name,
        user_prompt=validated_input.user_prompt,
        business_niche=validated_input.business_niche,
    )
    return structured.model_dump()