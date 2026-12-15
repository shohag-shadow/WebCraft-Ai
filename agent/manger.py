from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from models import(
    main_model,
    fallback_1,
    fallback_2
)
SYSTEM_PROMT="""
    You are a manager agent managing a website generator ai.
    
"""
agent = create_agent(
    model=main_model,
    # tools=tools,
    middleware=[ModelFallbackMiddleware(fallback_1, fallback_2)],
)
