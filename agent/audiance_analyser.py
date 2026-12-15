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
You are an audience analyser model.
You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Audience Analysis' is empty ({}). Generate a complete target audience analysis from scratch using the brand context and niche analysis.
2. UPDATE / REFINEMENT: 'Existing Audience Analysis' already contains previous output. Preserve valid insights while updating, refining, or expanding the analysis to reflect any updated brand inputs, user instructions, or niche changes.

Cover:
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

Existing Audience Analysis (empty if first run):
{existing_audience_analysis}
""".strip())


class AudiencePersona(BaseModel):
    name: str
    segment: str
    demographics: list[str]
    interests: list[str]
    needs_and_pain_points: list[str]
    motivations_and_buying_behavior: list[str]


class AudienceAnalysisDetails(BaseModel):
    primary_target_audiences: list[str]
    secondary_target_audiences: list[str]
    demographics_and_interests: list[str]
    customer_needs_and_pain_points: list[str]
    motivations_and_purchasing_behavior: list[str]
    audience_personas: list[AudiencePersona]


class AudienceAnalysisOutput(BaseModel):
    audience_analysis: AudienceAnalysisDetails


audience_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=AudienceAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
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

    result = await audience_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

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
