from typing import Any, Literal, cast
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langchain.tools import ToolRuntime
from langchain.messages import ToolMessage
from langgraph.types import Command
from langchain.agents import AgentState

NodeName = Literal[
    "niche_analyser_node",
    "audience_analyser_node",
    "competitor_analyser_node",
    "seo_analyser_node",
    "brand_guideline_node",
    "website_wireframe_node",
]


class ManagerState(AgentState):
    brand_name: str
    user_prompt: str
    business_niche: str

    industry_characteristics: list[str]
    business_challenges: list[str]
    typical_services_and_offerings: list[str]
    relevant_terminology: list[str]

    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]

    brand_guideline: dict[str, Any]
    brand_guideline_approved: bool

    website_wireframe: dict[str, Any]


class AnalysisState(TypedDict):
    brand_name: str
    user_prompt: str
    business_niche: str

    industry_characteristics: list[str]
    business_challenges: list[str]
    typical_services_and_offerings: list[str]
    relevant_terminology: list[str]

    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]

    brand_guideline: dict[str, Any]
    website_wireframe: dict[str, Any]
    start_node: NodeName


class CompleteAnalysisOutput(BaseModel):
    brand_name: str
    user_prompt: str
    business_niche: str
    industry_characteristics: list[str] = Field(default_factory=list)
    business_challenges: list[str] = Field(default_factory=list)
    typical_services_and_offerings: list[str] = Field(default_factory=list)
    relevant_terminology: list[str] = Field(default_factory=list)
    audience_analysis: dict[str, Any] = Field(default_factory=dict)
    competitor_analysis: dict[str, Any] = Field(default_factory=dict)
    seo_analysis: dict[str, Any] = Field(default_factory=dict)
    brand_guideline: dict[str, Any] = Field(default_factory=dict)
    website_wireframe: dict[str, Any] = Field(default_factory=dict)


async def invoke_graph_from_node(
    runtime: ToolRuntime,
    start_node: NodeName,
    updates: dict[str, Any],
) -> Command:
    """Merge current state with updated inputs, invoke analysis_graph from start_node, and return complete state."""
    from graph.analysis import analysis_graph

    current_state = dict(runtime.state)
    clean_updates = {k: v for k, v in updates.items() if v is not None}

    graph_input = cast(
        AnalysisState,
        {
            **current_state,
            **clean_updates,
            "start_node": start_node,
        },
    )

    final_state = await analysis_graph.ainvoke(graph_input)
    complete_output = CompleteAnalysisOutput.model_validate(final_state)

    return Command(
        update={
            **complete_output.model_dump(),
            "messages": [
                ToolMessage(
                    content=complete_output.model_dump_json(),
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )
