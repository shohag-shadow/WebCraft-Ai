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
from agent.schemas import invoke_execution_graph_from_node

SYSTEM_PROMPT = """
You are a UI/UX Design System Agent.
Based on the approved Brand Guideline, define the exact, production-ready visual design tokens for the website:
- Exact color hex codes for every surface and state (primary, primary_hover, secondary, accent, background_primary, background_secondary, surface_card, text_primary, text_secondary, border, success, warning, error)
- Exact Google Fonts / web font families, weights, line-heights, and responsive scale (H1–H6, body, caption)
- Spacing scale, border radii, elevation/shadows, and button/card component tokens

You can be invoked in two modes:
1. INITIAL GENERATION: 'Existing Design System' is empty ({}). Produce the complete token specification.
2. UPDATE / REFINEMENT: 'Existing Design System' has previous tokens. Refine colors, typography, or styling per user feedback.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}
Business niche: {business_niche}

Approved Brand Guideline:
{brand_guideline}

Existing Design System (empty if first run):
{existing_design_system}
""".strip())


class ColorTokens(BaseModel):
    primary: str
    primary_hover: str
    secondary: str
    accent: str
    background_primary: str
    background_secondary: str
    surface_card: str
    text_primary: str
    text_secondary: str
    border: str
    success: str
    warning: str
    error: str


class TypographyScale(BaseModel):
    heading_font_family: str
    body_font_family: str
    mono_font_family: str
    google_fonts_import_url: str
    h1_spec: str
    h2_spec: str
    h3_spec: str
    body_spec: str
    small_spec: str


class ComponentTokens(BaseModel):
    border_radius_card: str
    border_radius_button: str
    shadow_card: str
    container_max_width: str
    section_vertical_padding: str
    button_primary_style: str
    button_secondary_style: str


class DesignSystemDetails(BaseModel):
    colors: ColorTokens
    typography: TypographyScale
    components: ComponentTokens
    visual_effects_and_motion: list[str]


class DesignSystemOutput(BaseModel):
    design_system: DesignSystemDetails


design_system_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=DesignSystemOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class DesignSystemNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    business_niche: str = Field(..., min_length=1)
    brand_guideline: dict[str, Any] = Field(...)
    design_system: dict[str, Any] = Field(default_factory=dict)


async def design_system_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = DesignSystemNodeInput.model_validate(state)

    writer({
        "node": "design_system_node",
        "status": "started",
        "message": f"Defining exact color palette, typography, and UI design tokens for '{data.brand_name}'...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        business_niche=data.business_niche,
        brand_guideline=json.dumps(data.brand_guideline),
        existing_design_system=json.dumps(data.design_system),
    )

    result = await design_system_agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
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
    user_prompt: Optional[str] = Field(default=None, description="Feedback to adjust colors, fonts, or UI styling.")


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
