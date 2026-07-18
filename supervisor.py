# importing dependencies

from pydantic import BaseModel, Field 
from typing import Literal
from state import AgentState
from langchain_groq import ChatGroq
import re
from pathlib import Path
from llm import llm 
from dotenv import load_dotenv
from prompts import *
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from utils import *

load_dotenv()

# supervisor node decision class 
class SupervisorDecision(BaseModel):
    """Structured output schema for the Supervisor routing node.

    Constrains the LLM's response to a valid route via Pydantic structured
    output, preventing hallucinated or malformed route values from reaching
    the conditional edge and crashing the LangGraph state machine. Updates
    the 'route' field in AgentState; must stay in sync with the routes
    listed there (excluding the "unclassified" pre-run sentinel)."""

    reasoning: str = Field(
        min_length=1,
        max_length=300,
        description=(
            "One-sentence justification for the classification, written "
            "before the route is chosen. Logged for evaluating Supervisor "
            "misclassification rate."
        ),
    )

    route: Literal[
        "sql_question", "data_followup", "conversational"
    ] = Field(description="Classification of the user's latest message")

# Route decision from supervisor LLM
def route_from_supervisor(
    state: AgentState,
) -> Literal["sql_question", "conversational", "data_followup"]:
    """Conditional edge function: reads the Supervisor's classification
    from state and returns it as the key for LangGraph's edge mapping.
    """
    return state["route"]


structured_llm = llm.with_structured_output(SupervisorDecision)

# Supervisor function node for routing
def supervisor_node(state: AgentState) -> dict:
    """Classify the current turn and route the graph accordingly.

    Windows conversation history to the last 10 messages before
    classification, to control token cost against Groq's free-tier
    rate limits. If the message is conversational, generates the
    reply directly in this node so the graph can terminate here
    without visiting another agent.
    """
    recent_history = state["messages"][-10:]

    decision = structured_llm.invoke(
        [SystemMessage(content=SUPERVISOR_PROMPT), *recent_history]
    )

    if decision.route == "conversational":
        reply = llm.invoke(
            [SystemMessage(content=CONVERSATIONAL_PROMPT), *recent_history]
        )
        return {"route": decision.route, "messages": [reply]}

    return {"route": decision.route}



