from langgraph.graph import StateGraph, START, END
from prompts import SUPERVISOR_PROMPT 
from state import AgentState
from supervisor import supervisor_node, route_from_supervisor, SupervisorDecision
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage
load_dotenv()

graph_builder = StateGraph(AgentState)

graph_builder.add_node("supervisor", supervisor_node)
graph_builder.add_edge(START, "supervisor")

# Downstream agents (sql_question, data_followup) aren't
# wired up yet; each currently routes straight to END as a placeholder.
# "conversational" also ends here since supervisor_node already
# generates the reply inline for that route.
graph_builder.add_conditional_edges(
    "supervisor",
    route_from_supervisor,
    {
        "sql_question": END,
        "data_followup": END,
        "conversational": END,
    },
)

graph = graph_builder.compile()

if __name__ == "__main__":

    # One query per route, chosen to match the examples in SUPERVISOR_PROMPT.
    test_cases = {
        "sql_question": [
            HumanMessage(
                content="What's the average credit score of customers in New York?"
            )
        ],
        "data_followup": [
            # Seeded with a prior turn that already returned data, so
            # the follow-up has something to refer back to.
            HumanMessage(content="Show me the top 5 accounts by balance"),
            AIMessage(
                content="Here are the top 5 accounts by balance: "
                "[account_id, balance table omitted for brevity]"
            ),
            HumanMessage(content="Can you break that down by account type?"),
        ],
        "conversational": [HumanMessage(content="Hi, what can you help me with?")],
    }

    for expected_route, messages in test_cases.items():
        query = messages[-1].content
        result = graph.invoke({"messages": messages, "route": "unclassified"})
        actual_route = result["route"]
        status = "PASS" if actual_route == expected_route else "FAIL"
        print(f"[{status}] query={query!r}")
        print(f"       expected={expected_route!r} actual={actual_route!r}")
        if actual_route == "conversational":
            print(f"       reply: {result['messages'][-1].content}")
        print()
