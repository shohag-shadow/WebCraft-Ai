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
Analyze the supplied business niche for the named brand. Return concise, useful entries
for industry characteristics, common challenges, typical offerings, and terminology.
Refine existing entries when supplied; do not invent facts specific to the business.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Existing Niche Analysis (empty lists if first run):
- Industry Characteristics: {existing_industry_characteristics}
- Business Challenges: {existing_business_challenges}
- Typical Services & Offerings: {existing_typical_services_and_offerings}
- Relevant Terminology: {existing_relevant_terminology}
""".strip())


class NicheAnalysisOutput(BaseModel):
    industry_characteristics: list[str] = Field(
        ..., min_length=1, max_length=4, description="1-4 concise industry characteristics."
    )
    business_challenges: list[str] = Field(
        ..., min_length=1, max_length=4, description="1-4 common niche challenges."
    )
    typical_services_and_offerings: list[str] = Field(
        ..., min_length=1, max_length=5, description="1-5 typical services or products."
    )
    relevant_terminology: list[str] = Field(
        ..., min_length=1, max_length=6, description="1-6 useful industry terms."
    )


niche_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=NicheAnalysisOutput,
    middleware=[
        ModelFallbackMiddleware(fallback_1, fallback_2),
        main_api_key_middleware,
        AgentLimitsMiddleware("niche_analyser_agent"),
    ],
)


class NicheAnalyserNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(default_factory=list)
    business_challenges: list[str] = Field(default_factory=list)
    typical_services_and_offerings: list[str] = Field(default_factory=list)
    relevant_terminology: list[str] = Field(default_factory=list)


@traced_node
async def niche_analyser_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = NicheAnalyserNodeInput.model_validate(state)

    writer({
        "node": "niche_analyser_node",
        "status": "started",
        "message": f"Analyzing business niche for '{data.brand_name}'...",
    })

    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        existing_industry_characteristics=json.dumps(data.industry_characteristics),
        existing_business_challenges=json.dumps(data.business_challenges),
        existing_typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        existing_relevant_terminology=json.dumps(data.relevant_terminology),
    )

    result = await run_agent_call(
        niche_analyser_agent,
        {"messages": [{"role": "user", "content": formatted_user_prompt}]},
        agent_name="niche_analyser_agent",
    )

    structured: NicheAnalysisOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "niche_analyser_node",
        "status": "completed",
        "message": "Niche analysis completed.",
        "data": output_dict,
    })

    return output_dict


class NicheAnalyserToolInput(BaseModel):
    brand_name: Optional[str] = Field(default=None, description="Updated brand name, if changed.")
    user_prompt: Optional[str] = Field(default=None, description="Updated user instructions or feedback.")
    business_niche: Optional[str] = Field(default=None, description="Updated business niche, if changed.")


@tool("call_niche_analyser", args_schema=NicheAnalyserToolInput)
async def call_niche_analyser(
    runtime: ToolRuntime,
    brand_name: Optional[str] = None,
    user_prompt: Optional[str] = None,
    business_niche: Optional[str] = None,
) -> Command:
    """Start or re-run the analysis pipeline from the Niche Analyser node and cascade updates downstream."""
    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="niche_analyser_node",
        updates={
            "brand_name": brand_name,
            "user_prompt": user_prompt,
            "business_niche": business_niche,
        },
    )
