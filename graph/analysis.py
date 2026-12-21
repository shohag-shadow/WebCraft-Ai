import logging
from langgraph.graph import StateGraph, START, END

from agent.schemas import AnalysisState, NodeName
from agent.niche_analyser import niche_analyser_node
from agent.audiance_analyser import audience_analyser_node
from agent.competetor_analyser import competitor_analyser_node
from agent.seo_analyser import seo_analyser_node
from agent.brand_gideline import brand_guideline_node
from agent.wireframe_creator import website_wireframe_node


logger = logging.getLogger(__name__)


def route_start(state: AnalysisState) -> NodeName:
    start_node = state.get("start_node", "niche_analyser_node")
    logger.info("Analysis graph starting at node=%s", start_node)
    return start_node


def build_analysis_graph(checkpointer=None, start_node: NodeName = "niche_analyser_node"):
    """Build the analysis graph, optionally bound to a LangGraph checkpointer."""
    builder = StateGraph(AnalysisState)

    builder.add_node(niche_analyser_node)
    builder.add_node(audience_analyser_node)
    builder.add_node(competitor_analyser_node)
    builder.add_node(seo_analyser_node)
    builder.add_node(brand_guideline_node)

    builder.add_conditional_edges(
        START,
        route_start,
        {
            "niche_analyser_node": "niche_analyser_node",
            "audience_analyser_node": "audience_analyser_node",
            "competitor_analyser_node": "competitor_analyser_node",
            "seo_analyser_node": "seo_analyser_node",
            "brand_guideline_node": "brand_guideline_node",
        },
    )

    if start_node == "niche_analyser_node":
        builder.add_edge("niche_analyser_node", "audience_analyser_node")
        builder.add_edge("niche_analyser_node", "competitor_analyser_node")
        builder.add_edge("niche_analyser_node", "seo_analyser_node")
        builder.add_edge(
            ["audience_analyser_node", "competitor_analyser_node", "seo_analyser_node"],
            "brand_guideline_node",
        )
    elif start_node != "brand_guideline_node":
        builder.add_edge(start_node, "brand_guideline_node")

    builder.add_edge("brand_guideline_node", END)

    return builder.compile(checkpointer=checkpointer)


analysis_graph = build_analysis_graph()
