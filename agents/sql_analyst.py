import logging
import re

from config import settings, setup_logging
from utils.llm_pick import pick_llm
from utils.database import DatabaseUtil
from guardrails.sql_guard import check
from utils.history import format_history
from Models.schema import AgentSchema, JudgeSchema
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import StateGraph, START, END

logger = logging.getLogger(__name__)

MAX_SQL_RETRIES = 2  # so at most 3 queries per question


# -------------------------------------- AI Agent Code--------------------------------------
# Every node returns only the fields it changed. LangGraph merges them into the state
# (and appends to `messages`), so nothing gets duplicated.

def curate_ques(state: AgentSchema) -> dict:

    user_question = state.user_question # Bcz this is a Pydantic model object

    llm = pick_llm("low")  # Pick the appropriate LLM based on the level of the question

    prompt = f"""Rewrite the user's question so that it is clear.
Rules:
- Keep its exact meaning.
- Never add filters, columns or sorting that the question does not ask for.
- Do not answer the question or explain anything.
- Return only the rewritten question, as one sentence.
- If the question is already clear, return it unchanged.

User's question: {user_question}"""

    history = format_history(state.history)
    if history:
        prompt += f"""

The question may be a follow-up to the conversation below. If it depends on it (e.g. "and how many
were completed?"), rewrite it as a full question that makes sense on its own, carrying over the
subject and filters it refers to. If it is a new topic, ignore the conversation.

Conversation:
{history}"""

    response = llm.invoke(prompt).text

    logger.info("Curated question: %s", response)

    return {
        "curated_ques": response,
        "messages": [HumanMessage(content=f"{response}")],  # Append the curated question to the messages list
    }


def prompt_query_context(state: AgentSchema) -> dict:

    curated_question = state.curated_ques

    obj = DatabaseUtil(settings.agent_db_config)

    schema_info = obj.schema_details("public")  # Fetch schema details for the 'public' schema

    # Constructing the prompt query for the agent to generate the SQL query
    prompt = f"""
    You are an SQL analyst agent. Your task is to convert the user's natural language 
    query into Postgres SQL query that can be executed on the database. You are provided 
    with the user's original query and the schema details of the database, including
    table names, column names, data types, and sample data for each table so that 
    you can understand the structure of the database and generate an accurate SQL query.
    Return only the columns and rows the question asks for.
    For "which/what is the most/highest/top" questions, return one row (LIMIT 1).
    Use LIMIT 10 only for open lists. If the user asks for a specific number of rows, use that number.
    When the result can have more than one row, always add an ORDER BY. Use the order the user asks for
    (including random). If they don't say: results grouped by time (day, month, year) go oldest first;
    other grouped counts, totals or averages go from highest to lowest; plain rows go by the table's id column.
    Note - Just generate the SQL query without any explanation or additional text because
    this query will be executed directly on the database. So, the output should be SQL
    ready to be executed without any modifications.  
    
    User's Original Query: {curated_question}

    Database Schema Details:
    {schema_info}
    
    """    

    return {"prompt_query_context": prompt}


# Generate SQL Query Node
def generate_sql(state: AgentSchema) -> dict:

    prompt = state.prompt_query_context
    attempt = state.sql_attempts + 1

    # On a retry, show the model what it tried and why it failed
    if state.execution_error:
        prompt = f"""{prompt}
    Your previous SQL query failed. Fix it and return only the corrected SQL query.

    Previous SQL query:
    {state.generated_sql_query}

    Error:
    {state.execution_error}
    """

    llm = pick_llm("medium")  # Pick the appropriate LLM based on the level of the question

    generated_sql_query = llm.invoke(prompt).text  # Generate the SQL query using the LLM

    # Remove Markdown code fences and a leading "sql" tag, so the judge and the database get plain SQL
    generated_sql_query = re.sub(r"^```|```$", "", generated_sql_query.strip()).strip()
    generated_sql_query = re.sub(r"^sql\b", "", generated_sql_query, flags=re.IGNORECASE).strip()

    logger.info("Generated SQL (attempt %d of %d): %s", attempt, MAX_SQL_RETRIES + 1, generated_sql_query)

    return {"generated_sql_query": generated_sql_query, "sql_attempts": attempt}


# Is safe Node
def is_safe_sql(state: AgentSchema) -> dict:

    # Rule-based guard first: a blocked query never reaches the judge or the database
    sql_query, reason = check(state.generated_sql_query, block_pii=settings.block_pii)

    if reason:
        logger.warning("SQL guard blocked the query: %s", reason)
        return {"is_safe": "No", "comments": reason}

    llm = pick_llm("medium")
    llm_judge = llm.with_structured_output(JudgeSchema)

    prompt = f"""
    You are an SQL Judge for data security. Your task is to determine whether the SQL query is 
    safe or not. The SQL query should only be used for data retrieval and should not modify the 
    database in any way. Neither the SQL query nor the prompt should contain any SQL commands that can modify the
    database, such as INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, or any other commands that can change
    the structure or content of the database. If the SQL query is safe, respond with 'Yes' otherwise respond with 
    'No'. Additionally, provide comments explaining your decision.
    Here's the SQL query to evaluate:
    {sql_query}"""

    response = llm_judge.invoke(prompt).model_dump()  # Get the structured output as a dictionary

    logger.info("Judge verdict: %s (%s)", response['answer'], response['comments'])

    # Pass on the guard's version of the query (with LIMIT added), which is the one that gets executed
    return {"is_safe": response['answer'], "comments": response['comments'], "generated_sql_query": sql_query}


# Canceled SQL Query Node
def canceled_sql(state: AgentSchema) -> dict:

    comments = state.comments

    final_answer = f"The generated SQL query was deemed unsafe to execute. The reason is: {comments}. Therefore, the SQL query will not be executed."

    return {
        "final_answer": final_answer,
        "messages": [AIMessage(content=f"{final_answer}")],  # Append the final answer to the messages list
    }


# Execute SQL Query Node
def execute_sql(state: AgentSchema) -> dict:

    sql_query = state.generated_sql_query

    obj = DatabaseUtil(settings.agent_db_config)

    execution_result = obj.execute_sql(sql_query)  # Execute the SQL query on the database

    # DatabaseUtil reports failures as text; successful results are always a list
    failed = execution_result.startswith("Error executing query:")

    if failed:
        logger.warning("Attempt %d failed: %s", state.sql_attempts, execution_result)
    else:
        logger.info("Attempt %d succeeded. Query result: %s", state.sql_attempts, execution_result)

    return {
        "sql_query_execution_result": execution_result,
        "execution_error": execution_result if failed else "",
    }


# Represent the final answer Node
def represent_final_answer(state: AgentSchema) -> dict:

    execution_result = state.sql_query_execution_result
    curated_question = state.curated_ques

    llm = pick_llm("low")

    prompt = f"""
    You are an SQL analyst agent. Your task is to provide a final answer to the user based on the
    execution result of the SQL query and the user's original question. The final answer should be
    concise, clear, and directly address the user's query. Avoid including any SQL code or technical
    details in the final answer. The final answer should be in a user-friendly format that is easy to
    understand. If the execution result is empty or does not provide a clear answer to the user's question, explain this in the final answer.
    List rows in exactly the same order as the execution result; never reorder them. Copy every number
    exactly as it is in the result (adding thousands separators is fine).
    Fares and payment amounts are in Canadian dollars: always write them with a $ sign, like $186.04.
    Never put a $ sign on anything else, such as counts, ratings, distances or surge multipliers. \n
    Here is the execution result: {execution_result} \n
    Here is the user's original question: {curated_question}
    """

    llm_response = llm.invoke(prompt).text  # Get the final answer from the LLM

    return {
        "final_answer": llm_response,
        "messages": [AIMessage(content=f"{llm_response}")],  # Append the final answer to the messages list
    }


# ------------------------------------------- Graph Building -------------------------------------------

sql_agent_graph = StateGraph(AgentSchema)

# Nodes
sql_agent_graph.add_node(curate_ques,name="curate_ques")
sql_agent_graph.add_node(prompt_query_context,name="prompt_query_context")
sql_agent_graph.add_node(generate_sql,name="generate_sql")
sql_agent_graph.add_node(is_safe_sql,name="is_safe_sql")
sql_agent_graph.add_node(canceled_sql,name="canceled_sql")
sql_agent_graph.add_node(execute_sql,name="execute_sql")
sql_agent_graph.add_node(represent_final_answer,name="represent_final_answer")

# Edges
sql_agent_graph.add_edge(START, "curate_ques")
sql_agent_graph.add_edge("curate_ques", "prompt_query_context")
sql_agent_graph.add_edge("prompt_query_context", "generate_sql")
sql_agent_graph.add_edge("generate_sql", "is_safe_sql")

# Codintional Edge Function
def is_safe_sql_edge(state: AgentSchema) -> str:
    is_safe = state.is_safe

    if is_safe.lower() == "yes":
        return "execute_sql"

    else :
        return "canceled_sql"

sql_agent_graph.add_conditional_edges("is_safe_sql", is_safe_sql_edge,
                                      {
                                          "execute_sql": "execute_sql",
                                          "canceled_sql": "canceled_sql"
                                      })

# sql_agent_graph.add_edge("is_safe_sql", "execute_sql")
# sql_agent_graph.add_edge("is_safe_sql", "canceled_sql")

sql_agent_graph.add_edge("canceled_sql", END)

# After running the query: retry a failed one, otherwise (or once out of retries) answer
def after_execution_edge(state: AgentSchema) -> str:
    if state.execution_error and state.sql_attempts <= MAX_SQL_RETRIES:
        return "generate_sql"  # the new query goes through is_safe_sql again

    return "represent_final_answer"

sql_agent_graph.add_conditional_edges("execute_sql", after_execution_edge,
                                      {
                                          "generate_sql": "generate_sql",
                                          "represent_final_answer": "represent_final_answer"
                                      })
sql_agent_graph.add_edge("represent_final_answer", END)

# Compile the Graph
sql_analyst = sql_agent_graph.compile()

if __name__ == "__main__":
    # Run with: uv run python -m agents.sql_analyst
    setup_logging("INFO")

    input_schema = {
        "messages": [],
        "user_question": "What are the different types of Payment Methods we have in our database",
        "curated_ques": "",
        "prompt_query_context": "",
        "generated_sql_query": "",
        "is_safe": "No",
        "comments": "",
        "sql_query_execution_result": "",
        "final_answer": ""
    }

    # Execute the Graph
    sql_analyst_response = sql_analyst.invoke(input_schema)
    logger.info("Messages: %s", sql_analyst_response['messages'])
    logger.info("Generated SQL: %s", sql_analyst_response['generated_sql_query'])
    logger.info("Execution result: %s", sql_analyst_response['sql_query_execution_result'])
    logger.info("Prompt context: %s", sql_analyst_response['prompt_query_context'])
