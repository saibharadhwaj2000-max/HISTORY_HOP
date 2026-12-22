"""AgentScout conversational assistant for Google ADK."""
import os
from google.adk.agents import LlmAgent
from .agent_chat import INSTRUCTIONS

root_agent = LlmAgent(
    name="agent_scout",
    model=os.getenv("AGENTSCOUT_MODEL", "gemini-3-flash-preview"),
    description="Answer general questions and explain historical events.",
    instruction=INSTRUCTIONS,
)
