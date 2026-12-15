from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain.tools import tool, ToolRuntime
from langchain.messages import ToolMessage
from langgraph.types import Command
from langgraph.checkpoint.memory import InMemorySaver

from agent.models import main_model, fallback_1, fallback_2
from agent.schemas import ManagerState
from agent.niche_analyser import call_niche_analyser
from agent.audiance_analyser import call_audience_analyser
from agent.competetor_analyser import call_competitor_analyser
from agent.seo_analyser import call_seo_analyser
from agent.brand_gideline import call_brand_guideline
from agent.wireframe_creator import call_website_wireframe

MANAGER_SYSTEM_PROMPT = """
You are the Manager Agent orchestrating an end-to-end Brand Strategy and Website Architecture workflow.

Your workflow operates in distinct phases:
1. PHASE 1 & 2 (Research & Strategy):
   - When starting a new project, call `call_niche_analyser` first with `brand_name`, `business_niche`, and `user_prompt`. This automatically runs Niche, Audience, Competitor, SEO, and Brand Guideline generation in sequence.
   - If the user asks to refine a specific research area later (e.g., target audience, competitors, or SEO keywords), call ONLY that specific tool (`call_audience_analyser`, `call_competitor_analyser`, or `call_seo_analyser`) with the updated `user_prompt` or fields—it will update that branch and automatically refresh the Brand Guideline downstream.

2. PHASE 3 (Brand Guideline Review & Approval Gate):
   - Present a clear, well-structured summary of the generated Brand Guideline to the user and ask for their feedback or explicit approval.
   - If the user requests changes to colors, typography, tone, positioning, or messaging, call `call_brand_guideline` with their feedback in `user_prompt`.
   - When the user explicitly approves the brand guideline, call `approve_brand_guideline` first, and then immediately proceed to Phase 4.

3. PHASE 4 (Website Wireframe Generation):
   - NEVER call `call_website_wireframe` before the user has explicitly approved the Brand Guideline.
   - Once approved, call `call_website_wireframe` to generate the sitemap, page hierarchy, homepage wireframe, individual page wireframes, content requirements, navigation, and functional specs.
   - If the user asks for wireframe adjustments afterward, call `call_website_wireframe` again with their updated feedback.

Guidelines:
- Keep responses concise, structured, and executive-ready.
- Never fabricate analysis outputs—always rely on the structured data returned by your tools.
""".strip()


@tool("approve_brand_guideline")
def approve_brand_guideline(runtime: ToolRuntime) -> Command:
    """Mark the current brand guideline as approved by the user so Phase 4 (website wireframe generation) can proceed."""
    if not runtime.state.get("brand_guideline"):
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
]

checkpointer = InMemorySaver()

manager_agent = create_agent(
    model=main_model,
    system_prompt=MANAGER_SYSTEM_PROMPT,
    tools=manager_tools,
    state_schema=ManagerState,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
    checkpointer=checkpointer,
)
