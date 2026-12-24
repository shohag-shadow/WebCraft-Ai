import json
import re
from typing import Any, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.prompts import PromptTemplate
from langchain.tools import tool, ToolRuntime
from langchain.messages import ToolMessage
from langgraph.config import get_stream_writer
from langgraph.types import Command

from agent.limits import AgentLimitsMiddleware
from agent.models import (
    main_model,
    fallback_1,
    fallback_2,
    better_model,
    better_api_key_middleware,
)
from agent.runtime import run_agent_call
from agent.schemas import invoke_execution_graph_from_node
from agent.image_generation import fake_image_generation_tool

SYSTEM_PROMPT = """
You are a Website Page Generator Agent.
Create one complete static HTML page and return its document in `html_parts`. Meet the
user's explicit requirements first, using the supplied wireframe, page copy, approved brand
guideline, design tokens, and shared components as one consistent brief.
Keep all required content and functionality represented, but do not add decorative sections,
complex layouts, or interactions the request does not need.

Build a modern, polished, responsive layout with clear visual hierarchy, readable type,
balanced spacing, and cohesive use of the approved brand. Use the supplied design tokens
instead of inventing a new visual system. Add only a few restrained, useful effects (for
example, a subtle shadow, gradient, or hover/focus transition); avoid visual clutter and
respect `prefers-reduced-motion`. Keep the page self-contained with inline CSS and system
fonts; do not add external stylesheets or font requests.
Keep the generated source small and lean. Target the smallest HTML and CSS that still meets
the brief and looks polished; as a guide, aim for about 150-300 lines of markup and CSS per
page, and keep repairs from growing the file. Write one compact `<style>` block using shared
class selectors and CSS variables from the design tokens. Do not repeat declarations, add
redundant wrapper elements, use per-element inline `style` attributes (except tiny one-off
values), add decorative SVGs or icon sets, write long comments, or add keyframe animations
or multiple variations of the same effect. Prefer strong typography, spacing, and one or two
brand-specific accents over heavy decoration. Still make the page look designed for this
brand using the approved colors, type, spacing, and supplied wireframe sections; do not fall
back to a generic template. Do not omit required sections, copy, accessibility, SEO metadata,
or responsiveness to reduce code size. Reuse the supplied shared components and design tokens
rather than recreating them.

Preserve every required wireframe section and its order; do not replace a specified structure
with a generic layout. Include one top-level `<section>` inside `<main>` per wireframe
section, using its exact unique `section_id`. Include the shared header/footer unchanged,
link pages by their exact filenames, and set the exact page slug on `<body>`. Use semantic,
accessible HTML with a `<html lang>` matching the supplied copy, one `<h1>`, a logical
heading hierarchy, descriptive link text, and meaningful image alt text. Include a viewport
meta tag, plus a relevant `<title>` and meta description from the supplied page copy.

Treat `Content agent output` as the source of truth for page text and metadata; this agent
builds the interface and must not rewrite or generate replacement copy. Match each content
section to the wireframe section with the same `section_id`, and render its supplied headline,
body, items, and CTA label when present. Use the supplied `meta_title` and `meta_description`
verbatim for the document title and description. Do not omit supplied content, add keyword
text, or invent canonical URLs, claims, or business details. If a content field is absent,
do not make up a business fact to fill it.

Keep the page static: no JavaScript, forms, data-sending behavior, backend features,
unsupported facts, or extra pages. If imagery meaningfully helps, call
`fake_image_generation_agent` once for a small batch and use only its Picsum URLs in
lazy-loaded, sized `<img>` elements; otherwise omit images. Do not use other external assets
or external links; internal page links must use the exact filenames supplied above. Use the
shared header/footer unchanged and do not repeat their navbar CTA or footer tagline in the
page body. When repairing, fix reported blocking issues while keeping valid working content
and the user's required structure.
""".strip()

USER_PROMPT_TEMPLATE = PromptTemplate.from_template("""
Brand name: {brand_name}
Request: {user_prompt}
Approved brand guideline: {brand_guideline}
Design: {design_system}
Shared header/footer: {shared_components}
Pages and filenames: {all_pages}
Current page: {page_name} ({page_slug}, {page_file_name})
Wireframe: {page_wireframe}
Content agent output (page copy and SEO metadata): {page_content}
Global copy: {global_content}
Previous HTML: {existing_html}
QA fixes: {qa_report}
""".strip())


class GeneratedWebsiteOutput(BaseModel):
    html_parts: list[str] = Field(
        ...,
        description=(
            "Complete self-contained HTML document for this one page as an ordered list "
            "of text chunks. Joined in order they must form one valid HTML document. "
            "No file paths and no separate CSS or JS files."
        ),
    )


website_generator_agent = create_agent(
    model=better_model,
    system_prompt=SYSTEM_PROMPT,
    tools=[fake_image_generation_tool],
    response_format=GeneratedWebsiteOutput,
    middleware=[
        ModelFallbackMiddleware(main_model, fallback_1, fallback_2),
        better_api_key_middleware,
        AgentLimitsMiddleware("website_generator_agent"),
    ],
)


def ensure_page_slug(html: str, slug: str) -> str:
    """Make sure the <body> tag carries the exact page slug for the frontend."""
    body_match = re.search(r"<body\b[^>]*>", html, flags=re.IGNORECASE | re.DOTALL)
    if not body_match:
        return html
    tag = body_match.group(0)
    if re.search(r"data-page-slug\s*=", tag, flags=re.IGNORECASE):
        new_tag = re.sub(
            r"(data-page-slug\s*=\s*)[\"'][^\"']*[\"']",
            rf'\1"{slug}"',
            tag,
            flags=re.IGNORECASE,
        )
    else:
        new_tag = tag[:-1] + f' data-page-slug="{slug}">'
    return html[: body_match.start()] + new_tag + html[body_match.end() :]


async def generate_page_html(
    *,
    brand_name: str,
    user_prompt: str,
    brand_guideline: dict[str, Any],
    design_system: dict[str, Any],
    shared_components: dict[str, Any] | None,
    all_pages: list[dict[str, Any]],
    page_name: str,
    page_slug: str,
    page_file_name: str,
    page_wireframe: dict[str, Any],
    page_content: dict[str, Any],
    global_content: dict[str, Any],
    existing_html: str = "",
    qa_report: dict[str, Any] | None = None,
) -> str:
    """Generate the HTML for one page."""
    prompt = USER_PROMPT_TEMPLATE.format(
        brand_name=brand_name,
        user_prompt=user_prompt,
        brand_guideline=json.dumps(brand_guideline),
        design_system=json.dumps(design_system),
        shared_components=json.dumps(shared_components or {}),
        all_pages=json.dumps(all_pages),
        page_name=page_name,
        page_slug=page_slug,
        page_file_name=page_file_name,
        page_wireframe=json.dumps(page_wireframe),
        page_content=json.dumps(page_content),
        global_content=json.dumps(global_content),
        existing_html=existing_html or "",
        qa_report=json.dumps(qa_report or {}),
    )
    result = await run_agent_call(
        website_generator_agent,
        {"messages": [{"role": "user", "content": prompt}]},
        agent_name=f"website_generator_agent[{page_slug}]",
    )
    structured: GeneratedWebsiteOutput = result["structured_response"]
    html = "".join(structured.html_parts or [])
    if not html.strip():
        raise ValueError(f"website_generator_agent returned empty HTML for page '{page_slug}'")
    return ensure_page_slug(html, page_slug)


class WebsiteGeneratorToolInput(BaseModel):
    user_prompt: Optional[str] = Field(default=None, description="Specific code or layout adjustments requested.")


@tool("send_website_to_user")
async def send_website_to_user(runtime: ToolRuntime) -> Command:
    """Deliver pages after generation; focused editor changes update the preview automatically."""
    website = runtime.state.get("generated_website") or {}
    pages = website.get("pages") if isinstance(website, dict) else None
    if not isinstance(pages, list):
        pages = []
    pages = [page for page in pages if isinstance(page, str) and page.strip()]
    if not pages:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content="No generated website is saved in state. Generate the website first.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ]
            }
        )

    writer = get_stream_writer()
    writer(
        {
            "node": "website_delivery_node",
            "status": "completed",
            "message": f"Website sent to the user ({len(pages)} page(s)).",
            "data": {"generated_website": website},
        }
    )
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content=json.dumps(
                        {
                            "status": "sent",
                            "page_count": len(pages),
                            "note": "The system sent the saved website pages to the user.",
                        }
                    ),
                    tool_call_id=runtime.tool_call_id,
                )
            ]
        }
    )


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
