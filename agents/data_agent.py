import logging

from utils.llm_pick import pick_llm
from Models.schema import RouterSchema, DataAgentSchema
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from utils.etl_tools import ETL_DISABLED_REPLY, etl_available, saved_file_from_tool_message
from langgraph.checkpoint.memory import MemorySaver
from utils.history import format_history
from agents.etl_analyst import etl_analyst
from agents.sql_analyst import sql_analyst

logger = logging.getLogger(__name__)

llm = pick_llm("high")

llm_router = llm.with_structured_output(RouterSchema)

OTHER_REPLY = (
    "Hi! I can answer questions about the ride-sharing database (rides, users, vehicles, "
    "payments, ratings), or extract data from an API and transform it. What would you like to do?"
)
# Used when ETL is off (e.g. the live demo), so the reply doesn't offer something that won't work
OTHER_REPLY_SQL_ONLY = (
    "Hi! I can answer questions about the ride-sharing database (rides, users, vehicles, "
    "payments, ratings). What would you like to know?"
)


# ---------------------------- DATA AGENT GRAPH ---------------------------- #
# Every node returns only the fields it changed. LangGraph merges them into the state
# (and appends to `messages`), so nothing gets duplicated.


def router_node(state:DataAgentSchema):

    message = state.messages[-1].text

    prompt = f"""
    Classify the user's message into one of three routes:
    - sql: a question that is answered by querying the ride-sharing database (rides, users, vehicles, payments, ratings).
    - etl: a request to extract data from an API or file, or to transform and save data.
    - other: a greeting, small talk or anything that is neither of the above.

    User's message: {message}
    """

    # Without the conversation, a follow-up like "and how many were completed?" looks like small talk
    history = format_history(state.messages[:-1])
    if history:
        prompt += f"""
    Earlier conversation, to understand follow-up messages (classify only the user's message above):
    {history}
    """

    route_response = llm_router.invoke(prompt).answer

    logger.info("Routed to: %s", route_response)

    # The checkpointer keeps state between turns, so clear the previous turn's SQL results
    return {"route_response": route_response, "final_answer": "", "generated_sql": "", "rows": "", "saved_file": ""}


def etl_node(state:DataAgentSchema):

    # No sandbox (or switched off): run no tools at all
    if not etl_available():
        return {"final_answer": ETL_DISABLED_REPLY, "messages": [AIMessage(content=ETL_DISABLED_REPLY)]}

    message = state.messages[-1].text

    response = etl_analyst.invoke({"messages": [HumanMessage(content=message)]})

    last_message = response["messages"][-1]

    # The tools' own messages say where the file went, so the website can offer it for download
    saved_file = ""
    for msg in response["messages"]:
        if isinstance(msg, ToolMessage):
            saved_file = saved_file_from_tool_message(msg.text) or saved_file

    return {"final_answer": last_message.text, "messages": [last_message], "saved_file": saved_file}


def sql_node(state:DataAgentSchema):

    message = state.messages[-1].text

    input_schema = {
        "messages": [],
        "user_question": message,
        "history": state.messages[:-1],
        "curated_ques": "",
        "prompt_query_context": "",
        "generated_sql_query": "",
        "is_safe": "No",
        "comments": "",
        "sql_query_execution_result": "",
        "final_answer": ""
    }

    response = sql_analyst.invoke(input_schema)

    final_answer = response["final_answer"]

    return {
        "final_answer": final_answer,
        "generated_sql": response["generated_sql_query"],
        "rows": response["sql_query_execution_result"] or "",
        "messages": [AIMessage(content=final_answer)],
    }


def other_node(state:DataAgentSchema):

    reply = OTHER_REPLY if etl_available() else OTHER_REPLY_SQL_ONLY
    return {"final_answer": reply, "messages": [AIMessage(content=reply)]}


data_agent_graph = StateGraph(DataAgentSchema)

data_agent_graph.add_node("router_node", router_node)
data_agent_graph.add_node("etl_node", etl_node)
data_agent_graph.add_node("sql_node", sql_node)
data_agent_graph.add_node("other_node", other_node)

data_agent_graph.add_edge(START, "router_node")

def route_edge(state: DataAgentSchema) -> str:
    if state.route_response == "sql":
        return "sql_node"
    elif state.route_response == "etl":
        return "etl_node"
    else:
        return "other_node"


data_agent_graph.add_conditional_edges("router_node", route_edge,
                                      {
                                          "sql_node": "sql_node",
                                          "etl_node": "etl_node",
                                          "other_node": "other_node"
                                      })

data_agent_graph.add_edge("sql_node", END)
data_agent_graph.add_edge("etl_node", END)
data_agent_graph.add_edge("other_node", END)

# Short-term memory: each thread_id is one conversation, kept in RAM until the process exits
data_agent = data_agent_graph.compile(checkpointer=MemorySaver())
