import json
from typing import Any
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
You are a Website QA & Compliance Reviewer Agent.
Audit the Generated Website code against:
1. Website Wireframe (all required pages, sections, navigation links, and interactive features present)
2. Design System (exact approved hex colors, font families, and component styles applied)
3. Website Content (all headlines, body copy, meta tags, and CTAs accurately included without placeholder lorem ipsum)
4. Technical Quality (valid syntax, responsive layout classes, semantic HTML, accessibility alt tags, no broken internal links)
5. All the things are aligned, properly positioned and not inerrupting another element or overlaying.

Set `passed=True` ONLY if there are zero critical or major issues. Otherwise set `passed=False` and list clear, actionable errors in `errors` so the Website Generator can fix them.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Website Wireframe:
{website_wireframe}

Design System:
{design_system}

Website Content:
{website_content}

Generated Website:
{generated_website}
""".strip())


class QaIssue(BaseModel):
    severity: str = Field(..., description="critical, major, or minor")
    file_path: str
    description: str
    fix_instruction: str


class QaReportDetails(BaseModel):
    passed: bool = Field(..., description="True if website meets all wireframe, design, content, and code standards.")
    score: int = Field(..., ge=0, le=100)
    errors: list[QaIssue] = Field(default_factory=list, description="Blocking issues that must be fixed.")
    summary: str


class QaReviewOutput(BaseModel):
    qa_report: QaReportDetails


qa_agent = create_agent(
    model=main_model,
    system_prompt=SYSTEM_PROMPT,
    response_format=QaReviewOutput,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)


class QaNodeInput(BaseModel):
    website_wireframe: dict[str, Any] = Field(...)
    design_system: dict[str, Any] = Field(...)
    website_content: dict[str, Any] = Field(...)
    generated_website: dict[str, Any] = Field(...)
    qa_attempts: int = Field(default=0)


async def qa_reviewer_node(state: Any) -> dict[str, Any]:
    writer = get_stream_writer()
    data = QaNodeInput.model_validate(state)
    current_attempt = data.qa_attempts + 1

    writer({
        "node": "qa_reviewer_node",
        "status": "started",
        "message": f"Running QA audit on generated website (Attempt {current_attempt}/3)...",
    })

    prompt = USER_PROMPT_TEMPLATE.format(
        website_wireframe=json.dumps(data.website_wireframe),
        design_system=json.dumps(data.design_system),
        website_content=json.dumps(data.website_content),
        generated_website=json.dumps(data.generated_website),
    )

    result = await qa_agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
    structured: QaReviewOutput = result["structured_response"]
    report_dict = structured.model_dump()
    passed = structured.qa_report.passed

    writer({
        "node": "qa_reviewer_node",
        "status": "completed",
        "message": f"QA {'PASSED' if passed else 'FAILED'} (Attempt {current_attempt}/3, Score: {structured.qa_report.score}/100).",
        "data": report_dict,
    })

    return {
        "qa_report": report_dict,
        "qa_passed": passed,
        "qa_attempts": current_attempt,
    }


@tool("call_qa_reviewer")
async def call_qa_reviewer(runtime: ToolRuntime) -> Command:
    """Run QA audit on the current generated website (and trigger auto-repair up to 3 attempts if it fails)."""
    return await invoke_execution_graph_from_node(
        runtime=runtime,
        start_node="qa_reviewer_node",
        updates={},
    )
