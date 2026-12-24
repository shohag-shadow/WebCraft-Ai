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
from agent.runtime import run_agent_call
from agent.schemas import invoke_graph_from_node

SYSTEM_PROMPT = """
Identify up to 3 relevant competitors or category patterns from the supplied inputs.
Summarize positioning, website strengths/weaknesses, and useful differentiation briefly.
Refine existing analysis; clearly avoid presenting guesses as verified facts.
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

Existing Competitor Analysis (empty if first run):
{existing_competitor_analysis}
""".strip())


class CompetitorProfile(BaseModel):
    name: str
    positioning: str
    website_strengths: list[str] = Field(max_length=3)
    website_weaknesses: list[str] = Field(max_length=3)


class CompetitorAnalysisDetails(BaseModel):
    relevant_competitors: list[CompetitorProfile] = Field(max_length=3)
    common_website_structures_and_features: list[str] = Field(max_length=4)
    content_and_messaging_patterns: list[str] = Field(max_length=4)
    differentiation_opportunities: list[str] = Field(max_length=4)


class CompetitorAnalysisOutput(BaseModel):
    competitor_analysis: CompetitorAnalysisDetails


competitor_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=CompetitorAnalysisOutput,
    middleware=[
        ModelFallbackMiddleware(fallback_1, fallback_2),
        main_api_key_middleware,
        AgentLimitsMiddleware("competitor_analyser_agent"),
    ],
)


class CompetitorAnalyserNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(..., min_length=1)
    business_challenges: list[str] = Field(..., min_length=1)
    typical_services_and_offerings: list[str] = Field(..., min_length=1)
    relevant_terminology: list[str] = Field(..., min_length=1)
    competitor_analysis: dict[str, Any] = Field(default_factory=dict)


@traced_node
async def competitor_analyser_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = CompetitorAnalyserNodeInput.model_validate(state)

    writer({
        "node": "competitor_analyser_node",
        "status": "started",
        "message": f"Analyzing competitors for '{data.brand_name}'...",
    })

    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
        existing_competitor_analysis=json.dumps(data.competitor_analysis),
    )

    result = await run_agent_call(
        competitor_analyser_agent,
        {"messages": [{"role": "user", "content": formatted_user_prompt}]},
        agent_name="competitor_analyser_agent",
    )

    structured: CompetitorAnalysisOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "competitor_analyser_node",
        "status": "completed",
        "message": "Competitor analysis completed.",
        "data": output_dict,
    })

    return output_dict


class CompetitorAnalyserToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Updated user feedback for competitor analysis.")
    industry_characteristics: Optional[list[str]] = Field(default=None, description="Updated industry characteristics.")
    business_challenges: Optional[list[str]] = Field(default=None, description="Updated business challenges.")
    typical_services_and_offerings: Optional[list[str]] = Field(default=None, description="Updated services/offerings.")
    relevant_terminology: Optional[list[str]] = Field(default=None, description="Updated terminology.")


@tool("call_competitor_analyser", args_schema=CompetitorAnalyserToolInput)
async def call_competitor_analyser(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    industry_characteristics: Optional[list[str]] = None,
    business_challenges: Optional[list[str]] = None,
    typical_services_and_offerings: Optional[list[str]] = None,
    relevant_terminology: Optional[list[str]] = None,
) -> Command:
    """Start or re-run the pipeline from the Competitor Analyser node and update downstream Brand Guideline."""
    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="competitor_analyser_node",
        updates={
            "user_prompt": user_prompt,
            "industry_characteristics": industry_characteristics,
            "business_challenges": business_challenges,
            "typical_services_and_offerings": typical_services_and_offerings,
            "relevant_terminology": relevant_terminology,
        },
    )
