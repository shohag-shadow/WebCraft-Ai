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
You are a Senior Frontend Website Generator Agent.
Generate clean, responsive, production-ready frontend code (HTML/Tailwind CSS/JS or modular React/Next.js files) implementing:
- The exact layout structure from Website Wireframe
- The exact hex color codes, fonts, and component tokens from Design System
- Every piece of copy, metadata, and CTA from Website Content

CRITICAL QA REPAIR MODE:
If 'QA Report' contains errors or failed checks (`qa_passed` is False), inspect every listed error in `qa_report` and fix all structural, styling, content, accessibility, or broken link issues in your generated code.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
User Prompt: {user_prompt}

Website Wireframe:
{website_wireframe}

Design System:
{design_system}

Website Content:
{website_content}

Previous Generated Website (empty if first run):
{existing_generated_website}

QA Report & Errors to Fix (empty if first run):
{qa_report}
""".strip())


class GeneratedFile(BaseModel):
    file_path: str = Field(..., description="Relative file path (e.g., index.html, styles.css, app/page.tsx).")
    language: str = Field(..., description="Code language (html, css, tsx, js).")
    code: str = Field(..., description="Complete, runnable file contents.")


class GeneratedWebsiteDetails(BaseModel):
    framework: str = Field(..., description="Target stack used (e.g., HTML5 + Tailwind CSS + Vanilla JS).")
    files: list[GeneratedFile] = Field(..., description="All generated website files.")
    setup_instructions: str = Field(..., description="How to preview or run the generated website.")


class GeneratedWebsiteOutput(BaseModel):
    generated_website: GeneratedWebsiteDetails


website_generator_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=GeneratedWebsiteOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class WebsiteGeneratorNodeInput(BaseModel):
    brand_name: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    website_wireframe: dict[str, Any] = Field(...)
    design_system: dict[str, Any] = Field(...)
    website_content: dict[str, Any] = Field(...)
    generated_website: dict[str, Any] = Field(default_factory=dict)
    qa_report: dict[str, Any] = Field(default_factory=dict)
    qa_attempts: int = Field(default=0)


async def website_generator_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = WebsiteGeneratorNodeInput.model_validate(state)
    attempt_num = data.qa_attempts + 1

    writer({
        "node": "website_generator_node",
        "status": "started",
        "message": f"Generating website code (Build attempt {attempt_num}/3)...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=data.brand_name,
        user_prompt=data.user_prompt,
        website_wireframe=json.dumps(data.website_wireframe),
        design_system=json.dumps(data.design_system),
        website_content=json.dumps(data.website_content),
        existing_generated_website=json.dumps(data.generated_website),
        qa_report=json.dumps(data.qa_report),
    )

    result = await website_generator_agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
    structured: GeneratedWebsiteOutput = result["structured_response"]
    output_dict = structured.model_dump()

    writer({
        "node": "website_generator_node",
        "status": "completed",
        "message": f"Website code generated (Attempt {attempt_num}/3).",
        "data": output_dict,
    })
    return output_dict


class WebsiteGeneratorToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Specific code or layout adjustments requested.")


@tool("call_website_generator", args_schema=WebsiteGeneratorToolInput)
async def call_website_generator(
    runtime: ToolRuntime,
    user_prompt: Optional[str] = None,
) -> Command:
    """Re-run Website Generator and QA Reviewer directly using existing wireframe, design, and content."""
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node="website_generator_node",
        updates={"user_prompt": user_prompt},
    )
