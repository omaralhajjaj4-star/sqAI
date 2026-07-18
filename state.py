# Dependencies and necessary libraries 
from pydantic import BaseModel
from typing import TypedDict, Literal, Annotated, Any
from langgraph.graph.message import add_messages
import pandas as pd

# shared state class to be used in all LLM calls

class AgentState(TypedDict):
    # Full conversation history
    messages: Annotated[list, add_messages]

    # Supervisor's classification of the current turn.
    # "unclassified" is the required pre-run default.
    route: Literal["unclassified", "sql_question", "file_upload", "conversational", "data_followup"]

    # File upload route
    uploaded_file: pd.DataFrame | None
    selected_sheet: str | None
    upload_error: str | None

    # SQL route
    # Live database schema used for SQL agent route, pulled from postgres via MCP
    schema_metadata: dict[str, Any] | None
    sql_query: str | None
    sql_error: str | None
    retry_count: int
    sql_result: pd.DataFrame | None 

    # Exploratory data analysis for dashboarding route
    # Column types, cardinality, distributions. Written by EDA node, read by Dashboard node.
    eda_summary: dict[str, Any] | None

    # Dashboard route
    # Generated chart-rendering code, written by Dashboard node, read by sandboxed executor.
    chart_code: str | None

    # Dashboard error handling
    # Traceback if chart_code fails to execute. Feeds the Dashboard retry loop, same pattern as sql_error.
    chart_error: str | None
    # Separate from retry_count: SQL and chart retries are independent loops with independent caps.
    chart_retry_count: int
