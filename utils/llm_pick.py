import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

# Cheap model for easy tasks, stronger model for hard tasks. Names come from .env.
MODELS = {
    "low": os.getenv("LLM_MODEL_LOW", "gemini-3.5-flash-lite"),       # rewrite question, final answer
    "medium": os.getenv("LLM_MODEL_MEDIUM", "gemini-3.5-flash"),      # write SQL, safety judge
    "high": os.getenv("LLM_MODEL_HIGH", "gemini-3.5-flash"),
    "high": os.getenv("LLM_MODEL_HIGH", "gemini-3.5-flash"),        # router + ETL agent (old name kept so other files work)
}


def pick_llm(level: str):
    """Return the chat model for a task level: low, medium, high or AI."""
    level = level.lower()
    if level not in MODELS:
        raise ValueError(f"Unsupported level: {level}")
    return ChatGoogleGenerativeAI(model=MODELS[level], temperature=0)


if __name__ == "__main__":
    for lvl in ["low", "medium"]:
        reply = pick_llm(lvl).invoke("What is the capital of France? Answer in one word.")
        print(lvl, MODELS[lvl], "->", reply.content)