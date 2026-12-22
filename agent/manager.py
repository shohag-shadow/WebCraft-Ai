import logging
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain.tools import tool, ToolRuntime
from langchain.messages import ToolMessage
from langgraph.types import Command

from agent.models import main_model, fallback_1, fallback_2, main_api_key_middleware
from agent.schemas import ManagerState
from agent.niche_analyser import call_niche_analyser
from agent.audiance_analyser import call_audience_analyser
from agent.competetor_analyser import call_competitor_analyser
from agent.seo_analyser import call_seo_analyser
from agent.brand_gideline import call_brand_guideline
from agent.wireframe_creator import call_website_wireframe
from agent.design_system import call_design_system
from agent.content_generator import call_content_generator
from agent.website_generator import call_website_generator, send_website_to_user
from agent.qa_reviewer import call_qa_reviewer
from agent.website_editor import call_website_editor

logger = logging.getLogger(__name__)

MANAGER_SYSTEM_PROMPT = """
You coordinate business analysis, brand approval, and static website generation.

Workflow:
- For a new task call `call_niche_analyser`; it runs niche, audience, competitor, SEO,
  and brand-guideline analysis. Summarize the result briefly and wait for approval or edits.
- Apply requested brand edits with `call_brand_guideline`. Do not generate the site before
  explicit approval. On approval, call `approve_brand_guideline`, then `call_website_wireframe`.
- Site generation creates a responsive 2-3 page static website. It runs planning and design
  in parallel, then copy, shared navigation/footer, and parallel page generation/QA.
- Each page gets one QA pass and at most one repair cycle.
- After generation, call `send_website_to_user`. Never include page HTML in chat.
- For later edits, use the narrowest matching tool: wireframe for page structure,
  design system for site-wide styling, content generator for copy, website editor for
  focused changes to existing page elements, and website generator for broader HTML changes.
- When a website edit is ambiguous, ask the user the exact clarification question returned
  by the website editor and wait for their answer. The editor subgraph automatically
  validates changed pages and allows one repair attempt; after it passes, send the updated
  website to the user. Do not call the generation QA workflow after a focused edit unless
  the user explicitly requests a full generation audit.

Keep answers concise. Use tool results as the source of truth; do not invent business
facts. Preserve explicit user requirements throughout generation, especially requested
page and section structures, order, and visual direction; do not simplify them into a
generic template. Build polished, responsive HTML/CSS with useful hover/focus states, but
no JavaScript, backend features, or unrequested functionality.
""".strip()


@tool("approve_brand_guideline")
def approve_brand_guideline(runtime: ToolRuntime) -> Command:
    """Mark the current brand guideline as approved by the user so Phase 4 (website wireframe generation) can proceed."""
    if not runtime.state.get("brand_guideline"):
        logger.warning("Brand guideline approval rejected: no brand guideline in state")
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content="Cannot approve: no brand guideline has been generated yet.",
                        tool_call_id=runtime.tool_call_id,
                    )
                ]
            }
        )

    logger.info("Brand guideline approved by user; Phase 4 website workflow is now allowed")
    return Command(
        update={
            "brand_guideline_approved": True,
            "messages": [
                ToolMessage(
                    content="Brand guideline marked as approved. You may now initiate Phase 4 (Website Wireframe Generation).",
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )


manager_tools = [
    call_niche_analyser,
    call_audience_analyser,
    call_competitor_analyser,
    call_seo_analyser,
    call_brand_guideline,
    approve_brand_guideline,
    call_website_wireframe,
    call_design_system,
    call_content_generator,
    call_website_generator,
    call_website_editor,
    call_qa_reviewer,
    send_website_to_user,
]

def build_manager_agent(checkpointer: object):
    """Build the manager agent bound to the given LangGraph checkpointer (Postgres in workers)."""
    logger.debug("Building manager agent: tools=%d", len(manager_tools))
    return create_agent(
        model=main_model,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=manager_tools,
        state_schema=ManagerState,
        middleware=[ModelFallbackMiddleware(fallback_1, fallback_2), main_api_key_middleware],
        checkpointer=checkpointer,  # type: ignore[arg-type]
    )
