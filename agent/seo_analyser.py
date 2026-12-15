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
You are an SEO analysis model.
You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing SEO Analysis' is empty ({}). Generate a complete SEO strategy and keyword plan from scratch using the brand context and niche analysis.
2. UPDATE / REFINEMENT: 'Existing SEO Analysis' already contains previous output. Preserve valid keywords and architecture while updating, refining, or expanding the analysis to reflect any updated brand inputs, user instructions, or niche changes.

Cover:
- Primary and secondary keywords
- Search intent breakdown
- Relevant long-tail keywords
- Recommended SEO-friendly website structure
- Important landing pages and content topics
- Initial SEO strategy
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

Existing SEO Analysis (empty if first run):
{existing_seo_analysis}
""".strip())


class KeywordIntentItem(BaseModel):
    keyword: str
    intent: str
    target_page_type: str


class LandingPageSuggestion(BaseModel):
    page_title: str
    suggested_slug: str
    target_keywords: list[str]
    purpose: str


class SeoAnalysisDetails(BaseModel):
    primary_keywords: list[str]
    secondary_keywords: list[str]
    long_tail_keywords: list[str]
    search_intent_analysis: list[KeywordIntentItem]
    recommended_website_structure: list[str]
    landing_pages_and_content_topics: list[LandingPageSuggestion]
    initial_seo_strategy: list[str]


class SeoAnalysisOutput(BaseModel):
    seo_analysis: SeoAnalysisDetails


seo_analyser_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=SeoAnalysisOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class SeoAnalyserNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    industry_characteristics: list[str] = Field(..., min_length=1)
    business_challenges: list[str] = Field(..., min_length=1)
    typical_services_and_offerings: list[str] = Field(..., min_length=1)
    relevant_terminology: list[str] = Field(..., min_length=1)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)


async def seo_analyser_node(state: Any) -> dict[str, Any]:
    """Pure LangGraph node supporting both initial generation and update mode with streaming."""
    writer = get_stream_writer()
    data = SeoAnalyserNodeInput.model_validate(state)

    writer({
        "node": "seo_analyser_node",
        "status": "started",
        "message": f"Analyzing SEO strategy for '{data.brand_name}'...",
    })

    formatted_user_prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        industry_characteristics=json.dumps(data.industry_characteristics),
        business_challenges=json.dumps(data.business_challenges),
        typical_services_and_offerings=json.dumps(data.typical_services_and_offerings),
        relevant_terminology=json.dumps(data.relevant_terminology),
        existing_seo_analysis=json.dumps(data.seo_analysis),
    )

    result = await seo_analyser_agent.ainvoke({
        "messages": [{"role": "user", "content": formatted_user_prompt}]
    })

    structured: SeoAnalysisOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "seo_analyser_node",
        "status": "completed",
        "message": "SEO analysis completed.",
        "data": output_dict,
    })

    return output_dict


class SeoAnalyserToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Updated user feedback for SEO analysis.")
    industry_characteristics: Optional[list[str]] = Field(default=None, description="Updated industry characteristics.")
    business_challenges: Optional[list[str]] = Field(default=None, description="Updated business challenges.")
    typical_services_and_offerings: Optional[list[str]] = Field(default=None, description="Updated services/offerings.")
    relevant_terminology: Optional[list[str]] = Field(default=None, description="Updated terminology.")


@tool("call_seo_analyser", args_schema=SeoAnalyserToolInput)
async def call_seo_analyser(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
    industry_characteristics: Optional[list[str]] = None,
    business_challenges: Optional[list[str]] = None,
    typical_services_and_offerings: Optional[list[str]] = None,
    relevant_terminology: Optional[list[str]] = None,
) -> Command:
    """Start or re-run the pipeline from the SEO Analyser node and update downstream Brand Guideline."""
    return await invoke_graph_from_node(
        runtime=runtime,
        start_node="seo_analyser_node",
        updates={
            "user_prompt": user_prompt,
            "industry_characteristics": industry_characteristics,
            "business_challenges": business_challenges,
            "typical_services_and_offerings": typical_services_and_offerings,
            "relevant_terminology": relevant_terminology,
        },
    )
