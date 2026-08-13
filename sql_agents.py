# importing dependencies 
from langchain_community.utilities import SQLDatabase
from langchain_core.prompts import ChatPromptTemplate, PromptTemplate
from llm import llm_1, llm_2
from prompts import SCHEMA_SELECTOR_PROMPT, SQL_PROMPT, SQL_VALIDATION_PROMPT
from state import AgentState
from langchain_core.messages import AIMessage
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import Literal
import traceback
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import asyncio
import datetime
import decimal
import logging
import os
import re
import pandas as pd
from sqlalchemy import inspect as sqla_inspect
import litellm
litellm.drop_params = True
litellm.request_timeout = 60
# Database URL retrieval and .env processing
db = SQLDatabase.from_uri(os.getenv("DATABASE_URL"))
load_dotenv()


# Structured output so the writer's reply is checked, not freeform.
class SQLWriterOutput(BaseModel):
    sql_code: str = Field(description="SQL code output with no explaination")
    reason: str = Field(min_length=1,
                        description="Explaination of SQL code generated")
    unanswerable: bool = Field(default=False,
                               description="""True only if the schema genuinely lacks the tables
    or relationships needed to answer this question, not for ambiguous or difficult questions""")


# Structured output so the selector hands back a clean table list.
class SchemaSelection(BaseModel):
    relevant_tables: list[str] = Field(
        description="Table names needed to answer the user's question, "
                    "selected from the full list of available tables.")


# Structured verdict the executor feeds back to the writer on retry.
class ExecutorValidation(BaseModel):
    is_valid: bool = Field(description="Is the written SQL query valid")
    failure_type: Literal["syntax", "speed", "semantic"] = Field(description="the type of failure in the SQL query")
    reason: str = Field(description="Specific explanation of why validation failed, or brief confirmation if passed. This is fed back to sql_writer as correction context on retry, so it must be concrete and actionable, not just a repeat of the failure_type label.")


# Built once at import: only the inputs change between calls.
schema_selector_prompt = ChatPromptTemplate.from_template(SCHEMA_SELECTOR_PROMPT)
schema_selector_llm = llm_1.with_structured_output(SchemaSelection)
schema_selector_chain = schema_selector_prompt | schema_selector_llm

def _add_bridge_tables(selected: list[str], available: list[str]) -> list[str]:
    """Add any table that joins two selected tables via foreign keys.

    The selector LLM often picks the tables a question names but misses
    the junction between them (e.g. customers + transactions without
    accounts), which leaves the writer with no join path.
    """
    inspector = sqla_inspect(db._engine)
    # Undirected FK adjacency across all tables.
    neighbors = {t: set() for t in available}
    for table in available:
        for fk in inspector.get_foreign_keys(table):
            referred = fk.get("referred_table")
            if referred in neighbors:
                neighbors[table].add(referred)
                neighbors[referred].add(table)

    chosen = set(selected) & set(available)
    for table in available:
        if table not in chosen and len(neighbors[table] & chosen) >= 2:
            chosen.add(table)
    return [t for t in available if t in chosen]


# Defining schema selector agent to extract relevant tables
# According to query
def schema_selector_node(state: AgentState) -> AgentState:
    """Scope the schema to the tables this question needs.

    A smaller schema keeps the writer focused; on any failure we
    fall back to the full schema so the pipeline keeps running.
    """
    # Use the resolved query when a clarification preceded this run.
    user_query = state.get("nl_query") or state["messages"][-1].content

    # Retrieval of table names from database
    available_tables = db.get_usable_table_names()

    try:
        result = schema_selector_chain.invoke({
            "available_tables": ", ".join(available_tables),
            "query": user_query,
        })
        # Pull in junction tables the selector missed before scoping.
        selected_tables = _add_bridge_tables(
            result.relevant_tables, available_tables)
        # get_table_info raises on invented names; caught below.
        scoped_schema = db.get_table_info(table_names=selected_tables)
    except Exception as e:
        # On any selector failure, fall back to the full schema.
        logging.warning(
            "Schema selector failed, falling back to full schema: %s", e)
        scoped_schema = db.get_table_info()
        selected_tables = available_tables

    state["schema_metadata"] = {
        "scoped_schema": scoped_schema,
        "tables": selected_tables,
    }
    return state

# Safety check function to prevent forbidden SQL
# Commands that could alter database
def check_sql_safety(sql_code: str):
    """Block write operations before any SQL reaches the database.

    Raises ValueError on a forbidden keyword; returns the SQL
    unchanged when it is read-only.
    """
    # Any of these keywords means the query would write to the DB.
    forbidden_keywords = [
        "DROP",
        "DELETE",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "INSERT",
        "UPDATE",
    ]

    # Match whole words only — a plain substring check rejects any
    # query touching columns like created_at ("CREATE") or updated_at
    # ("UPDATE"), an error the writer can never correct.
    for word in forbidden_keywords:
        if re.search(rf"\b{word}\b", sql_code.upper()):
            raise ValueError(f"{word} operation is not allowed")
    return sql_code


def sql_writer_node(state: AgentState) -> AgentState:
    """Turn the user's question into one SQL query, self-correcting
    from the previous error on a retry."""
    # Use the resolved query when a clarification preceded this run.
    user_query = state.get("nl_query") or state["messages"][-1].content

    # Reuse the scoped schema the selector already chose.
    schema = state["schema_metadata"]["scoped_schema"]

    # System prompt carries the schema; the human turn is the question.
    prompt = ChatPromptTemplate.from_messages([
        ("system", SQL_PROMPT),
        ("human", "{user_query}"),
    ])

    # Constrain the reply to our schema so it's safe to parse.
    structured_llm = llm_2.with_structured_output(SQLWriterOutput, method="function_calling")
    sql_chain = prompt | structured_llm

    try:
        # Pass the failed SQL alongside its error so the model can
        # actually apply the correction instead of regenerating the
        # same query from scratch.
        print(f"SCHEMA LENGTH (chars): {len(schema)}")
        result = sql_chain.invoke({
            "schema": schema,
            "user_query": user_query,
            "previous_sql": state.get("sql_query") or "",
            "previous_error": state.get("sql_error") or "",
        })
        # Success: stash the query + reasoning and clear any old error.
        state["sql_query"] = result.sql_code or ""
        state["sql_reasoning"] = result.reason
        # The prompt asks for a literal "ERROR: ..." reply when the
        # question can't be answered; treat that as unanswerable too so
        # the sentinel text is never sent to the executor as SQL.
        state["unanswerable"] = (
            result.unanswerable
            or result.sql_code.strip().upper().startswith("ERROR")
        )
        state["nl_query"] = user_query
        state["sql_error"] = None
    except Exception as e:
        # Record the failure so the retry loop knows what happened.
        traceback.print_exc()
        state["sql_query"] = None
        state["sql_error"] = str(e)
        state["retry_count"] = state.get("retry_count", 0) + 1

    return state


# The mcp<2 pin is required: postgres-mcp 0.3.0 asks for mcp[cli]>=1.5.0
# with no upper bound, but SDK 2.0.0 renamed mcp.server.fastmcp to
# mcp.server.mcpserver, so an unpinned uvx resolve installs mcp 2.x and
# the server dies on import with ModuleNotFoundError. Drop the pin once
# postgres-mcp ships a 2.x-compatible release.
MCP_SERVER_PARAMS = StdioServerParameters(
    command=os.getenv("MCP_SERVER_COMMAND", "uvx"),
    args=(
        os.getenv("MCP_SERVER_ARGS")
        or "--with mcp[cli]<2 postgres-mcp --access-mode=restricted"
    ).split(),
    env={**os.environ, "DATABASE_URI": os.getenv("DATABASE_URL", "")},
)


async def _call_mcp_tool_async(tool_name: str, arguments: dict) -> str:
    """Call one MCP tool over a fresh stdio session and return its
    text. A session per call keeps this usable from the graph's
    synchronous nodes with no long-lived connection to manage.
    """
    async with stdio_client(MCP_SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments)

    # A tool result is a list of blocks; join their text for parsing.
    return "\n".join(
        block.text for block in result.content if getattr(block, "text", None)
    )


def call_mcp_tool(tool_name: str, arguments: dict) -> str:
    """Sync wrapper so graph nodes can call MCP tools directly."""
    return asyncio.run(_call_mcp_tool_async(tool_name, arguments))


def executor_node(state: AgentState) -> AgentState:
    """Validate the writer's SQL, then run it.

    Safety runs before any MCP call as defense in depth. Valid
    queries get a plain EXPLAIN (restricted mode rejects ANALYZE),
    an LLM verdict on plan and semantics, and only then execute_sql.
    Every failure is recorded as a retryable sql_error so the graph
    never crashes.
    """

    # Loop check to make sure question is answerable through schema
    if state.get("unanswerable"):
        state["messages"] = [AIMessage(
        content="I don't think this dataset can answer that question. "
                "the schema doesn't have the tables or relationships needed."
    )]
        return state

    # Whole-body guard so any failure becomes a retry, not a crash.
    try:
        # Reject writes before explain_query(analyze=True) runs them.
        try:
            check_sql_safety(state["sql_query"])
        except ValueError as e:
            state["sql_error"] = str(e)
            state["retry_count"] = state.get("retry_count", 0) + 1
            return state

        # Plain EXPLAIN only: the MCP server's restricted mode rejects
        # analyze=True (it would execute the query), so the validator
        # judges planner estimates, never actual timings.
        explain_output = call_mcp_tool(
            "explain_query", {"sql": state["sql_query"], "analyze": False}
        )
        # Judge syntax, plan efficiency, and semantic match in one call.
        validation_prompt = ChatPromptTemplate.from_template(SQL_VALIDATION_PROMPT)
        validation_chain = validation_prompt | llm_2.with_structured_output(
            ExecutorValidation, method="function_calling")
        result = validation_chain.invoke({
            "sql": state["sql_query"],
            "nl_query": state["nl_query"],
            "explain_output": explain_output,
        })

        if not result.is_valid:
            # Feed back the concrete reason so the writer can fix it.
            state["sql_error"] = result.reason
            state["retry_count"] = state.get("retry_count", 0) + 1
            if state["retry_count"] >= 2:
                state["messages"] = [AIMessage(
                content=f"I couldn't write a working query for that after a few attempts. "
                    f"Last issue: {result.reason}"
        )]
            return state

        # Verdict is valid — run the query for real against the DB.
        raw_result = call_mcp_tool("execute_sql", {"sql": state["sql_query"]})

        # execute_sql returns a Python-repr string with embedded
        # datetime.datetime(...) and Decimal(...) calls, not JSON, so
        # json.loads() fails — the tool has no JSON mode, hence eval().
        # The scope is safe: input is from our trusted local MCP server,
        # __builtins__ is stripped, and only the types Postgres values
        # repr as are exposed so those calls resolve.
        rows = eval(
            raw_result,
            {"__builtins__": {}},
            {"datetime": datetime, "Decimal": decimal.Decimal},
        )

        state["sql_result"] = pd.DataFrame(rows)
        state["sql_error"] = None
        return state
    except Exception as e:
        # Treat any failure as retryable; bumping retry_count stops an
        # endless writer/executor loop when it keeps failing.
        if hasattr(e, "exceptions"):
            detail = "; ".join(
                f"{type(sub).__name__}: {sub}" for sub in e.exceptions
            )
        else:
            detail = str(e)
        state["sql_error"] = detail
        state["retry_count"] = state.get("retry_count", 0) + 1
        if state["retry_count"] >= 2:
            state["messages"] = [AIMessage(
            content=f"I couldn't write a working query for that after a few attempts. "
                f"Last issue: {detail}"
    )]
    return state


def route_after_executor(state: AgentState) -> str:
    """Route the executor's outcome, mirroring route_after_writer:
    the run succeeded, the retry cap is spent, or try the writer
    again."""
    if state.get("unanswerable"):
        return "end"
    if state.get("sql_result") is not None:
        return "success"
    if state.get("retry_count", 0) >= 2:
        return "end"
    return "retry"
