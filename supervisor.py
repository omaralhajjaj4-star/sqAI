from pydantic import BaseModel, Field
from typing import Literal
from state import AgentState
from langchain_groq import ChatGroq
import re
from pathlib import Path
from llm import llm_1
from dotenv import load_dotenv
from prompts import *
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from utils import *

load_dotenv()

# Structured output class for supervisor node
class SupervisorDecision(BaseModel):
    """Structured schema that pins the router to one valid route.

    Structured output stops a hallucinated or malformed route from
    reaching the conditional edge and crashing the state machine.
    Keep these routes in sync with AgentState's route field, minus
    the "unclassified" pre-run sentinel.
    """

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

# Routing function to classify user intent
def route_from_supervisor(
    state: AgentState,
) -> Literal["sql_question", "conversational", "data_followup"]:
    """Return the stored route as the key LangGraph's edges map on."""
    return state["route"]


# Initialization of LLM model
structured_llm = llm_1.with_structured_output(
    SupervisorDecision, method="json_mode"
)

# Supervisor node function
def supervisor_node(state: AgentState) -> dict:
    """Classify the current turn and route the graph accordingly.

    History is windowed to the last 10 messages to keep token cost
    under Groq's free-tier limits. A conversational turn is answered
    here so the graph can end without waking another agent.
    """
    recent_history = state["messages"][-10:]

    try:
        decision = structured_llm.invoke(
            [SystemMessage(content=SUPERVISOR_PROMPT), *recent_history]
        )
    except Exception:
        # Exception handling for ambiguous queries
        return {
            "route": "conversational",
            "messages": [
                AIMessage(
                    content="Sorry, I had trouble understanding that "
                    "request. Could you rephrase it?"
                )
            ],
        }

    if decision.route == "conversational":
        reply = llm_1.invoke(
            [SystemMessage(content=CONVERSATIONAL_PROMPT), *recent_history]
        )
        return {"route": decision.route, "messages": [reply]}

    return {"route": decision.route}
