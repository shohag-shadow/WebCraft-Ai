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
from agent.schemas import invoke_execution_graph_from_node

SYSTEM_PROMPT = """
Define a compact, modern design system from the approved brand: seven accessible hex color
tokens, system-font stacks only (google_fonts_url must be empty), and practical radius,
container-width, and spacing values. Refine existing values unless feedback requests change.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}

Approved Brand Guideline:
{brand_guideline}

Existing Design System (empty if first run):
{existing_design_system}
""".strip())


class ColorTokens(BaseModel):
    primary: str
    secondary: str
    accent: str
    background: str
    surface: str
    text: str
    border: str


class TypographyTokens(BaseModel):
    heading_font: str
    body_font: str
    google_fonts_url: str


class LayoutTokens(BaseModel):
    border_radius: str
    container_max_width: str
    section_padding: str


class DesignSystemDetails(BaseModel):
    colors: ColorTokens
    typography: TypographyTokens
    layout: LayoutTokens


class DesignSystemOutput(BaseModel):
    design_system: DesignSystemDetails


design_system_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=DesignSystemOutput,
    middleware=[
        ModelFallbackMiddleware(fallback_1, fallback_2),
        main_api_key_middleware,
        AgentLimitsMiddleware("design_system_agent"),
    ],
)


class DesignSystemNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(...)
    design_system: dict[str, Any] = Field(default_factory=dict)


@traced_node
async def design_system_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = DesignSystemNodeInput.model_validate(state)

    writer({
        "node": "design_system_node",
        "status": "started",
        "message": f"Defining colors, fonts, and layout tokens for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        brand_guideline=json.dumps(data.brand_guideline),
        existing_design_system=json.dumps(data.design_system),
    )

    result = await run_agent_call(
        design_system_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name="design_system_agent",
    )
    structured: DesignSystemOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "design_system_node",
        "status": "completed",
        "message": "Design system tokens completed.",
        "data": output_dict,
    })
    return output_dict


class DesignSystemToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Feedback to adjust colors, fonts, or layout.")


@tool("call_design_system", args_schema=DesignSystemToolInput)
async def call_design_system(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
) -> Command:
    """Re-run the Design System node with updated styling feedback and cascade downstream to Content, Generator, and QA."""
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node="design_system_node",
        updates={"user_prompt": user_prompt},
    )
