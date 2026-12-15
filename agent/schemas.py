from typing import Any, Literal, cast
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langchain.tools import ToolRuntime
from langchain.messages import ToolMessage
from langgraph.types import Command
from langchain.agents import AgentState

# ==========================================
# Analysis Graph Types (Phases 1–3)
# ==========================================
NodeName = Literal[
    "niche_analyser_node",
    "audience_analyser_node",
    "competitor_analyser_node",
    "seo_analyser_node",
    "brand_guideline_node",
]

# ==========================================
# Execution Graph Types (Phase 4)
# ==========================================
ExecutionNodeName = Literal[
    "start_parallel",
    "website_wireframe_node",
    "design_system_node",
    "content_generator_node",
    "website_generator_node",
    "qa_reviewer_node",
]


class ManagerState(AgentState):
    # Shared Project Inputs
    brand_name: str
    user_prompt: str
    business_niche: str

    # Analysis Graph Outputs
    industry_characteristics: list[str]
    business_challenges: list[str]
    typical_services_and_offerings: list[str]
    relevant_terminology: list[str]

    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]

    brand_guideline: dict[str, Any]
    brand_guideline_approved: bool

    # Execution Graph Outputs
    website_wireframe: dict[str, Any]
    design_system: dict[str, Any]
    website_content: dict[str, Any]
    generated_website: dict[str, Any]
    qa_report: dict[str, Any]
    qa_passed: bool
    qa_attempts: int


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


class ExecutionState(TypedDict):
    # Context carried over from Analysis Phase
    brand_name: str
    user_prompt: str
    business_niche: str
    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]
    brand_guideline: dict[str, Any]

    # Execution Graph Outputs
    website_wireframe: dict[str, Any]
    design_system: dict[str, Any]
    website_content: dict[str, Any]
    generated_website: dict[str, Any]

    # QA Loop Tracking
    qa_report: dict[str, Any]
    qa_passed: bool
    qa_attempts: int

    start_node: ExecutionNodeName


class CompleteExecutionOutput(BaseModel):
    website_wireframe: dict[str, Any] = Field(default_factory=dict)
    design_system: dict[str, Any] = Field(default_factory=dict)
    website_content: dict[str, Any] = Field(default_factory=dict)
    generated_website: dict[str, Any] = Field(default_factory=dict)
    qa_report: dict[str, Any] = Field(default_factory=dict)
    qa_passed: bool = False
    qa_attempts: int = 0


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


async def invoke_execution_graph_from_node(
    runtime: ToolRuntime,
    start_node: ExecutionNodeName,
    updates: dict[str, Any],
) -> Command:
    """Verify brand guideline approval, invoke execution_graph from start_node, and sync ManagerState."""
    from graph.execution import execution_graph

    if not runtime.state.get("brand_guideline_approved"):
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content="Error: Brand guideline has not been approved yet. Ask the user for approval and call `approve_brand_guideline` first.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ]
            }
        )

    current_state = dict(runtime.state)
    clean_updates = {k: v for k, v in updates.items() if v is not None}

    graph_input = cast(
        ExecutionState,
        {
            **current_state,
            **clean_updates,
            "qa_attempts": 0,
            "qa_passed": False,
            "start_node": start_node,
        },
    )

    final_state = await execution_graph.ainvoke(graph_input)
    complete_output = CompleteExecutionOutput.model_validate(final_state)

    escalation_note = ""
    if not complete_output.qa_passed and complete_output.qa_attempts >= 3:
        escalation_note = (
            "\n\n[QA ESCALATION]: Website generation failed QA after 3 attempts. "
            "Review `qa_report` errors and either tune upstream agents or escalate to the user."
        )

    return Command(
        update={
            **complete_output.model_dump(),
            "messages": [
                ToolMessage(
                    content=complete_output.model_dump_json() + escalation_note,
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )
