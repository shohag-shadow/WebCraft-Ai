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
Summarize the likely target audience from the brand and niche inputs. Return concise primary
and secondary audiences, needs, motivations, and at most 2 distinct personas. Refine valid
existing insights; do not invent facts about this specific business.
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

Existing Audience Analysis (empty if first run):
{existing_audience_analysis}
""".strip())


class AudiencePersona(BaseModel):
    name: str
    segment: str
    demographics: list[str] = Field(max_length=3)
    interests: list[str] = Field(max_length=3)
    needs_and_pain_points: list[str] = Field(max_length=3)
    motivations_and_buying_behavior: list[str] = Field(max_length=3)


class AudienceAnalysisDetails(BaseModel):
    primary_target_audiences: list[str] = Field(max_length=4)
    secondary_target_audiences: list[str] = Field(max_length=3)
    demographics_and_interests: list[str] = Field(max_length=4)
    customer_needs_and_pain_points: list[str] = Field(max_length=4)
    motivations_and_purchasing_behavior: list[str] = Field(max_length=4)
    audience_personas: list[AudiencePersona] = Field(max_length=2)


class AudienceAnalysisOutput(BaseModel):
    audience_analysis: AudienceAnalysisDetails


audience_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=AudienceAnalysisOutput,
    middleware=[
        ModelFallbackMiddleware(fallback_1, fallback_2),
        main_api_key_middleware,
        AgentLimitsMiddleware("audience_analyser_agent"),
    ],
)


class AudienceAnalyserNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(..., min_length=1)
    business_challenges: list[str] = Field(..., min_length=1)
    typical_services_and_offerings: list[str] = Field(..., min_length=1)
    relevant_terminology: list[str] = Field(..., min_length=1)
    audience_analysis: dict[str, Any] = Field(default_factory=dict)


@traced_node
async def audience_analyser_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = AudienceAnalyserNodeInput.model_validate(state)

    writer({
        "node": "audience_analyser_node",
        "status": "started",
        "message": f"Analyzing target audience for '{data.brand_name}'...",
    })

    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
        existing_audience_analysis=json.dumps(data.audience_analysis),
    )

    result = await run_agent_call(
        audience_analyser_agent,
        {"messages": [{"role": "user", "content": formatted_user_prompt}]},
        agent_name="audience_analyser_agent",
    )

    structured: AudienceAnalysisOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "audience_analyser_node",
        "status": "completed",
        "message": "Audience analysis completed.",
        "data": output_dict,
    })

    return output_dict


class AudienceAnalyserToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Updated user feedback for audience analysis.")
    industry_characteristics: Optional[list[str]] = Field(default=None, description="Updated industry characteristics.")
    business_challenges: Optional[list[str]] = Field(default=None, description="Updated business challenges.")
    typical_services_and_offerings: Optional[list[str]] = Field(default=None, description="Updated services/offerings.")
    relevant_terminology: Optional[list[str]] = Field(default=None, description="Updated terminology.")


@tool("call_audience_analyser", args_schema=AudienceAnalyserToolInput)
async def call_audience_analyser(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    industry_characteristics: Optional[list[str]] = None,
    business_challenges: Optional[list[str]] = None,
    typical_services_and_offerings: Optional[list[str]] = None,
    relevant_terminology: Optional[list[str]] = None,
) -> Command:
    """Start or re-run the pipeline from the Audience Analyser node and update downstream Brand Guideline."""
    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="audience_analyser_node",
        updates={
            "user_prompt": user_prompt,
            "industry_characteristics": industry_characteristics,
            "business_challenges": business_challenges,
            "typical_services_and_offerings": typical_services_and_offerings,
            "relevant_terminology": relevant_terminology,
        },
    )
