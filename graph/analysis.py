from typing import Any, TypedDict
from langgraph.graph import StateGraph, START, END

from agent.audiance_analyser import audience_analyser_node
from agent.niche_analyser import niche_analyser_node
from agent.competetor_analyser import competitor_analyser_node
from agent.seo_analyser import seo_analyser_node
from agent.brand_gideline import brand_guideline_node


class AnalysisState(TypedDict):
    # Initial inputs
    brand_name: str
    user_prompt: str
    business_niche: str

    # Flattened outputs from niche_analyser_node
    industry_characteristics: list[str]
    business_challenges: list[str]
    typical_services_and_offerings: list[str]
    relevant_terminology: list[str]

    # Parallel outputs
    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]

    # Final synthesis output
    brand_guideline: dict[str, Any]


builder = StateGraph(AnalysisState)

# Register nodes (LangGraph automatically uses the function names as node names)
builder.add_node(niche_analyser_node)
builder.add_node(audience_analyser_node)
builder.add_node(competitor_analyser_node)
builder.add_node(seo_analyser_node)
builder.add_node(brand_guideline_node)

# Phase 1: Niche analysis runs first
builder.add_edge(START, "niche_analyser_node")

# Phase 2: Fan-out to run Audience, Competitor, and SEO analysis in parallel
builder.add_edge("niche_analyser_node", "audience_analyser_node")
builder.add_edge("niche_analyser_node", "competitor_analyser_node")
builder.add_edge("niche_analyser_node", "seo_analyser_node")

# Phase 3: Fan-in waits for all 3 parallel nodes to complete before generating Brand Guideline
builder.add_edge(
    ["audience_analyser_node", "competitor_analyser_node", "seo_analyser_node"],
    "brand_guideline_node",
)
builder.add_edge("brand_guideline_node", END)

analysis_graph = builder.compile()
