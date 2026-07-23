# Wires the multi-agent pipeline together and compiles it.
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import StateGraph, START, END
from sql_agents import (
    schema_selector_node,
    sql_writer_node,
    route_after_writer,
    executor_node,
    route_after_executor,
)
from state import AgentState
from supervisor import supervisor_node, route_from_supervisor
import pandas as pd

load_dotenv()

# Every node shares this one AgentState.
graph_builder = StateGraph(AgentState)

# The supervisor classifies every incoming message first.
graph_builder.add_node("supervisor", supervisor_node)
graph_builder.add_edge(START, "supervisor")

# SQL route: scope the schema, then hand it to the writer.
# data_followup and conversational both end here for now — the
# supervisor already answers conversational turns inline.
graph_builder.add_conditional_edges(
    "supervisor",
    route_from_supervisor,
    {
        "sql_question": "schema_selector",
        "data_followup": END,
        "conversational": END,
    },
)

graph_builder.add_node("schema_selector", schema_selector_node)
graph_builder.add_node("sql_writer", sql_writer_node)
graph_builder.add_edge("schema_selector", "sql_writer")



graph_builder.add_conditional_edges(
    "sql_writer",
    route_after_writer,
    {
        "executor": "executor",
        "end": END,
    },
)

# Executor: MCP-backed EXPLAIN ANALYZE + LLM validation, then execute.
graph_builder.add_node("executor", executor_node)

# NOTE: success and end both point to END for now — the downstream
# EDA/dashboard route isn't built, so a good result just ends here.
graph_builder.add_conditional_edges(
    "executor",
    route_after_executor,
    {
        "retry": "sql_writer",
        "success": END,
        "end": END,
    },
)

graph = graph_builder.compile()

# Graph compilation visualization 
graph.get_graph().draw_mermaid_png(output_file_path="graph.png")

def _print_result(label, state):
    """Print the executor fields we care about for a manual run.

    For a DataFrame result, show shape and head, not the whole frame.
    """
    print(f"=== {label} ===")
    print(f"       sql_query={state.get('sql_query')!r}")
    print(f"       sql_error={state.get('sql_error')!r}")
    print(f"       retry_count={state.get('retry_count')!r}")
    sql_result = state.get("sql_result")
    if isinstance(sql_result, pd.DataFrame):
        print(f"       sql_result shape={sql_result.shape}")
        print(f"       sql_result head=\n{sql_result.head()}")
    else:
        print(f"       sql_result={sql_result!r}")
    print()


if __name__ == "__main__":
    # The exact question that previously ended in "ERROR: not enough
    # information" — the selector dropped the accounts bridge table.
    question = (
        "I need data of all spending throughout 2023 for the customer with the biggest loans in the bank"
    )
    result = graph.invoke(
        {"messages": [HumanMessage(content=question)], "route": "unclassified"}
    )
    print(f"selected tables: {result.get('schema_metadata', {}).get('tables')}")
    _print_result("Joseph Diaz 2024 spending (full graph)", result)
