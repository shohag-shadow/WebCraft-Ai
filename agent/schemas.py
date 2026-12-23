from copy import deepcopy
import json
import logging
import operator
import uuid
from typing import Annotated, Any, Callable, Literal, cast
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langchain.tools import ToolRuntime
from langchain.messages import ToolMessage
from langgraph.config import get_stream_writer
from langgraph.types import Command
from langchain.agents import AgentState

from agent.context import get_active_checkpointer
from logging_config import elapsed_ms, timer

logger = logging.getLogger(__name__)

# ==========================================
# Approval Form Schemas (Brand Guideline Review)
# ==========================================
ApprovalQuestionType = Literal[
    "ask_user_question",
    "give_option_one",
    "give_option_multi_select",
]


class ApprovalOption(BaseModel):
    id: str = Field(..., description="Stable snake_case option id, unique within the question.")
    label: str = Field(..., max_length=60, description="Short human-readable option label.")
    description: str | None = Field(default=None, max_length=150, description="Optional explanation.")
    custom: str | None = Field(
        default=None,
        description=(
            "Leave null. This field is filled by the user in the form when they dislike "
            "the option and want to write what they prefer instead."
        ),
    )


class ApprovalQuestion(BaseModel):
    id: str = Field(..., description="Stable snake_case question id, unique in the list.")
    type: ApprovalQuestionType = Field(
        ...,
        description=(
            "ask_user_question = free-text answer; give_option_one = pick exactly one option; "
            "give_option_multi_select = pick one or more options."
        ),
    )
    question: str = Field(..., max_length=180, description="The question shown to the user.")
    description: str | None = Field(default=None, max_length=240, description="Optional helper text.")
    options: list[ApprovalOption] = Field(
        default_factory=list,
        max_length=3,
        description="Options for give_option_one / give_option_multi_select. Empty for ask_user_question.",
    )
    allow_custom: bool = Field(
        default=True,
        description="True when the user may write a custom answer or override an option.",
    )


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
    selected_element_id: str | None
    selected_page_slug: str | None
    website_edit_undo: dict[str, Any] | None

    # Analysis Graph Outputs
    industry_characteristics: list[str]
    business_challenges: list[str]
    typical_services_and_offerings: list[str]
    relevant_terminology: list[str]

    audience_analysis: dict[str, Any]
    competitor_analysis: dict[str, Any]
    seo_analysis: dict[str, Any]

    brand_guideline: dict[str, Any]
    brand_guideline_questions: list[dict[str, Any]]
    brand_guideline_approved: bool

    # Execution Graph Outputs
    website_wireframe: dict[str, Any]
    design_system: dict[str, Any]
    website_content: dict[str, Any]
    generated_website: dict[str, Any]
    shared_components: dict[str, Any]
    shared_qa_report: dict[str, Any]
    shared_qa_passed: bool
    shared_qa_attempts: int
    qa_report: dict[str, Any]
    qa_passed: bool
    qa_attempts: int


class ManagerReply(BaseModel):
    intent: Literal["answer", "website_updated", "pick_element"] = Field(
        ...,
        description=(
            "Use answer for questions/general replies, website_updated after a saved edit "
            "or undo, or pick_element when the user must select an element in the preview."
        ),
    )
    message: str = Field(..., min_length=1, description="Concise user-facing response.")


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
    brand_guideline_questions: list[dict[str, Any]]
    analysis_completed: bool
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
    brand_guideline_questions: list[dict[str, Any]] = Field(default_factory=list)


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
    shared_components: dict[str, Any]

    # Shared Layout QA Tracking
    shared_qa_report: dict[str, Any]
    shared_qa_passed: bool
    shared_qa_attempts: int

    # QA Loop Tracking
    qa_report: dict[str, Any]
    qa_passed: bool
    qa_attempts: int
    execution_completed: bool

    # Per-page results collected from parallel Send branches
    page_results: Annotated[list[dict[str, Any]], operator.add]

    start_node: ExecutionNodeName


class CompleteExecutionOutput(BaseModel):
    website_wireframe: dict[str, Any] = Field(default_factory=dict)
    design_system: dict[str, Any] = Field(default_factory=dict)
    website_content: dict[str, Any] = Field(default_factory=dict)
    generated_website: dict[str, Any] = Field(default_factory=dict)
    shared_components: dict[str, Any] = Field(default_factory=dict)
    shared_qa_report: dict[str, Any] = Field(default_factory=dict)
    shared_qa_passed: bool = False
    shared_qa_attempts: int = 0
    qa_report: dict[str, Any] = Field(default_factory=dict)
    qa_passed: bool = False
    qa_attempts: int = 0


def _subgraph_config(runtime: ToolRuntime) -> dict[str, Any] | None:
    """Build a checkpoint config keyed by the calling tool call.

    The same tool call keeps the same key across Celery retries, so an
    interrupted subgraph resumes from its last checkpoint. A new tool call gets
    a new key and starts clean.
    """
    checkpointer = get_active_checkpointer()
    if checkpointer is None:
        return None
    parent_config = getattr(runtime, "config", None) or {}
    parent_configurable = parent_config.get("configurable") or {}
    thread_id = parent_configurable.get("thread_id")
    if not thread_id:
        return None
    tool_call_id = runtime.tool_call_id or uuid.uuid4().hex
    # A top-level graph call ignores checkpoint_ns and always uses the root
    # namespace. Give each tool call its own thread so the subgraph checkpoint
    # cannot collide with the manager checkpoint on the same thread.
    return {
        "configurable": {
            "thread_id": f"{thread_id}:tool:{tool_call_id}",
        }
    }


def _get_parent_writer() -> Callable[[Any], None] | None:
    """Return the parent graph stream writer when running inside a tool."""
    try:
        return get_stream_writer()
    except Exception:
        return None


async def _stream_graph(
    graph: Any,
    graph_input: dict[str, Any] | None,
    config: dict[str, Any] | None,
    parent_writer: Callable[[Any], None] | None,
) -> dict[str, Any]:
    """Stream a subgraph and forward its custom events to the parent stream."""
    final_values: dict[str, Any] = {}
    stream = graph.astream(
        graph_input,
        config=config,
        stream_mode=["custom", "values"],
    )
    async for mode, chunk in stream:
        if mode == "custom":
            if parent_writer is not None:
                try:
                    parent_writer(chunk)
                except Exception:
                    logger.exception("Could not forward subgraph event to parent stream")
        elif mode == "values" and isinstance(chunk, dict):
            final_values = chunk
    return final_values


async def _invoke_resumable(
    graph: Any,
    graph_input: dict[str, Any],
    config: dict[str, Any] | None,
    *,
    label: str,
    is_complete: Callable[[dict[str, Any]], bool],
    parent_writer: Callable[[Any], None] | None = None,
) -> dict[str, Any]:
    """Run or resume a checkpointed subgraph and return its final state."""
    if config is None:
        return await _stream_graph(graph, graph_input, None, parent_writer)

    snapshot = await graph.aget_state(config)
    if snapshot is not None and snapshot.created_at:
        values = dict(snapshot.values)
        if snapshot.next:
            logger.warning(
                "Resuming %s from checkpoint: next_nodes=%s",
                label,
                list(snapshot.next),
            )
            return await _stream_graph(graph, None, config, parent_writer)
        if is_complete(values):
            logger.info("Reusing completed %s checkpoint", label)
            return values
        logger.warning(
            "Checkpoint for %s is incomplete with no pending nodes; restarting from input",
            label,
        )
        return await _stream_graph(graph, graph_input, config, parent_writer)

    return await _stream_graph(graph, graph_input, config, parent_writer)


async def invoke_graph_from_node(
    runtime: ToolRuntime,
    start_node: NodeName,
    updates: dict[str, Any],
) -> Command:
    """Merge current state with updated inputs, invoke analysis_graph from start_node, and return complete state."""
    from graph.analysis import build_analysis_graph

    current_state = dict(runtime.state)
    clean_updates = {k: v for k, v in updates.items() if v is not None}

    merged_input = {
        **current_state,
        **clean_updates,
        "start_node": start_node,
        "analysis_completed": False,
    }
    analysis_fields = set(AnalysisState.__annotations__)
    graph_input = cast(
        AnalysisState,
        {key: value for key, value in merged_input.items() if key in analysis_fields},
    )

    started = timer()
    logger.info(
        "Invoking analysis graph: start_node=%s updated_fields=%s",
        start_node,
        sorted(clean_updates.keys()),
    )
    try:
        config = _subgraph_config(runtime)
        graph = build_analysis_graph(
            get_active_checkpointer(),
            start_node=start_node,
        )
        final_state = await _invoke_resumable(
            graph,
            cast(dict[str, Any], graph_input),
            config,
            label="analysis graph",
            is_complete=lambda values: bool(values.get("analysis_completed")),
            parent_writer=_get_parent_writer(),
        )
        complete_output = CompleteAnalysisOutput.model_validate(final_state)
    except Exception:
        logger.exception("Analysis graph failed: start_node=%s", start_node)
        raise
    logger.info(
        "Analysis graph completed: start_node=%s duration_ms=%d brand=%r questions=%d",
        start_node,
        elapsed_ms(started),
        complete_output.brand_name,
        len(complete_output.brand_guideline_questions),
    )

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
    from graph.execution import build_execution_graph

    if not runtime.state.get("brand_guideline_approved"):
        logger.warning(
            "Execution graph blocked: start_node=%s requested before brand guideline approval",
            start_node,
        )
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

    reset_updates: dict[str, Any] = {
        "qa_attempts": 0,
        "qa_passed": False,
        "execution_completed": False,
        "page_results": [],
        "start_node": start_node,
    }
    if start_node in {
        "start_parallel",
        "website_wireframe_node",
        "design_system_node",
        "content_generator_node",
    }:
        reset_updates.update(
            {
                "shared_qa_report": {},
                "shared_qa_passed": False,
                "shared_qa_attempts": 0,
            }
        )
    merged_input = {
        **current_state,
        **clean_updates,
        **reset_updates,
    }
    execution_fields = set(ExecutionState.__annotations__)
    graph_input = cast(
        ExecutionState,
        {key: value for key, value in merged_input.items() if key in execution_fields},
    )

    started = timer()
    logger.info(
        "Invoking execution graph: start_node=%s updated_fields=%s",
        start_node,
        sorted(clean_updates.keys()),
    )
    try:
        config = _subgraph_config(runtime)
        graph = build_execution_graph(
            get_active_checkpointer(),
            start_node=start_node,
        )
        final_state = await _invoke_resumable(
            graph,
            cast(dict[str, Any], graph_input),
            config,
            label="execution graph",
            is_complete=lambda values: bool(values.get("execution_completed")),
            parent_writer=_get_parent_writer(),
        )
        complete_output = CompleteExecutionOutput.model_validate(final_state)
    except Exception:
        logger.exception("Execution graph failed: start_node=%s", start_node)
        raise
    website = complete_output.generated_website or {}
    pages = website.get("pages") if isinstance(website, dict) else None
    if not isinstance(pages, list):
        html = website.get("html", "") if isinstance(website, dict) else ""
        pages = [html] if isinstance(html, str) and html else []
    total_chars = sum(len(page) for page in pages if isinstance(page, str))
    logger.info(
        "Execution graph completed: start_node=%s duration_ms=%d qa_passed=%s "
        "qa_attempts=%d pages=%d website_html_chars=%d qa_issues=%d",
        start_node,
        elapsed_ms(started),
        complete_output.qa_passed,
        complete_output.qa_attempts,
        len(pages),
        total_chars,
        len((complete_output.qa_report or {}).get("errors", []) or []),
    )

    escalation_note = ""
    if not complete_output.qa_passed and complete_output.qa_attempts >= 2:
        logger.error(
            "QA escalation triggered: start_node=%s attempts=%d",
            start_node,
            complete_output.qa_attempts,
        )
        escalation_note = (
            "\n\n[QA ESCALATION]: Website generation failed QA after 2 attempts. "
            "Review `qa_errors` and either tune upstream agents or escalate to the user."
        )

    # Send only the QA review to the manager. Page HTML stays in state (saved below)
    # and the manager calls `send_website_to_user` to deliver it.
    summary_payload: dict[str, Any] = {
        "status": "completed",
        "website_saved_in_state": True,
        "website_page_count": len(pages),
        "shared_qa_passed": complete_output.shared_qa_passed,
        "shared_qa_attempts": complete_output.shared_qa_attempts,
        "qa_passed": complete_output.qa_passed,
        "qa_attempts": complete_output.qa_attempts,
        "qa_summary": (complete_output.qa_report or {}).get("summary", ""),
    }
    if not complete_output.qa_passed:
        summary_payload["qa_errors"] = (
            (complete_output.qa_report or {}).get("errors") or []
        )[:12]
    delivery_note = (
        "\n\nGenerated page HTML is saved in state and is NOT included in this message. "
        "Do not ask for the page HTML. Call `send_website_to_user` to send the saved pages "
        "to the user; the system handles the delivery."
    )
    previous_website = current_state.get("generated_website")
    undo_snapshot = None
    if isinstance(previous_website, dict) and previous_website:
        undo_snapshot = {
            "kind": "website_snapshot",
            "generated_website": deepcopy(previous_website),
            "qa_report": deepcopy(current_state.get("qa_report") or {}),
            "qa_passed": bool(current_state.get("qa_passed", False)),
        }

    return Command(
        update={
            **complete_output.model_dump(),
            "website_edit_undo": undo_snapshot,
            "messages": [
                ToolMessage(
                    content=json.dumps(summary_payload, default=str) + escalation_note + delivery_note,
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )
