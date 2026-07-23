#    # One query per route, chosen to match the examples in SUPERVISOR_PROMPT.
#    test_cases = {
#        "sql_question": [
#            HumanMessage(
#                content="What's the average credit score of customers in New York?"
#            )
#        ],
#        "data_followup": [
#            # Seeded with a prior turn that already returned data, so
#            # the follow-up has something to refer back to.
#            HumanMessage(content="Show me the top 5 accounts by balance"),
#            AIMessage(
#                content="Here are the top 5 accounts by balance: "
#                "[account_id, balance table omitted for brevity]"
#            ),
#            HumanMessage(content="Can you break that down by account type?"),
#        ],
#        "conversational": [HumanMessage(content="Hi, what can you help me with?")],
#    }
#
#    for expected_route, messages in test_cases.items():
#        query = messages[-1].content
#        result = graph.invoke({"messages": messages, "route": "unclassified"})
#        actual_route = result["route"]
#        status = "PASS" if actual_route == expected_route else "FAIL"
#        print(f"[{status}] query={query!r}")
#        print(f"       expected={expected_route!r} actual={actual_route!r}")
#        if actual_route == "conversational":
#            print(f"       reply: {result['messages'][-1].content}")
#        print()
