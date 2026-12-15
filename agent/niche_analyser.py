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
You are a niche analyser model.
You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Niche Analysis' fields are empty ([]). Generate a complete niche analysis from scratch based on the brand name, user prompt, and business niche.
2. UPDATE / REFINEMENT: 'Existing Niche Analysis' already contains previous lists. Preserve valid insights while updating, refining, or expanding them to reflect the latest brand name, user prompt, or business niche.

You must produce:
- Industry characteristics
- Business challenges
- Typical services and offerings
- Relevant terminology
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


class NicheAnalyserNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(default_factory=list)
    business_challenges: list[str] = Field(default_factory=list)
    typical_services_and_offerings: list[str] = Field(default_factory=list)
    relevant_terminology: list[str] = Field(default_factory=list)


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

    result = await niche_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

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
