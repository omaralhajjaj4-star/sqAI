# importing dependencies 
from pydantic import BaseModel
from typing import TypedDict, Literal, Annotated, Any
from langgraph.graph.message import add_messages
import pandas as pd

# Shared state for agentic LangGraph model
class AgentState(TypedDict):
    """Shared state every node in the pipeline reads and writes."""

    # add_messages so nodes append to history.
    messages: Annotated[list, add_messages]

    # Set by the supervisor, fulfilled by respective node.
    route: Literal["unclassified", "sql_question", "conversational", "data_followup"]

    # SQL route: filled in as the query is scoped, written, and run.
    schema_metadata: dict[str, Any] | None
    sql_query: str | None
    sql_reasoning: str | None
    nl_query: str | None
    sql_error: str | None
    unanswerable: bool | None
    retry_count: int
    sql_result: pd.DataFrame | None

    # EDA route: summary stats that feed the dashboard step.
    eda_summary: dict[str, Any] | None

    # Dashboard route: chart code plus its own retry bookkeeping.
    chart_code: str | None
    chart_error: str | None
    chart_retry_count: int
