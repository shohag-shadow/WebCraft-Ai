from typing import Literal
from langgraph.graph import StateGraph, START, END

from agent.schemas import ExecutionState
from agent.wireframe_creator import website_wireframe_node
from agent.design_system import design_system_node
from agent.content_generator import content_generator_node
from agent.website_generator import website_generator_node
from agent.qa_reviewer import qa_reviewer_node

MAX_QA_ATTEMPTS = 3


def route_execution_start(state: ExecutionState) -> str | list[str]:
    start_node = state.get("start_node", "start_parallel")
    if start_node == "start_parallel":
        return ["website_wireframe_node", "design_system_node"]
    return start_node


def route_after_qa(state: ExecutionState) -> Literal["website_generator_node", "__end__"]:
    if state.get("qa_passed", False):
        return END

    if state.get("qa_attempts", 0) < MAX_QA_ATTEMPTS:
        return "website_generator_node"

    # Max 3 attempts reached -> exit to Manager Agent for escalation/handling
    return END


builder = StateGraph(ExecutionState)

builder.add_node(website_wireframe_node)
builder.add_node(design_system_node)
builder.add_node(content_generator_node)
builder.add_node(website_generator_node)
builder.add_node(qa_reviewer_node)

# Dynamic entry: runs [wireframe, design] in parallel by default, or starts at any single node
builder.add_conditional_edges(
    START,
    route_execution_start,
    {
        "website_wireframe_node": "website_wireframe_node",
        "design_system_node": "design_system_node",
        "content_generator_node": "content_generator_node",
        "website_generator_node": "website_generator_node",
        "qa_reviewer_node": "qa_reviewer_node",
    },
)

# Fan-in: waits for both wireframe and design to complete before writing content
builder.add_edge(["website_wireframe_node", "design_system_node"], "content_generator_node")

# Content -> Website Generator -> QA Reviewer
builder.add_edge("content_generator_node", "website_generator_node")
builder.add_edge("website_generator_node", "qa_reviewer_node")

# QA Loop: retry website_generator_node up to 3 times on failure, otherwise END
builder.add_conditional_edges(
    "qa_reviewer_node",
    route_after_qa,
    {
        "website_generator_node": "website_generator_node",
        END: END,
    },
)

execution_graph = builder.compile()
