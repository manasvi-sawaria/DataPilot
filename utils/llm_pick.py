import logging

from langchain_google_genai import ChatGoogleGenerativeAI

from config import settings, setup_logging

logger = logging.getLogger(__name__)

# Cheap model for easy tasks, stronger model for hard tasks. Names come from .env via config.py.
MODELS = {
    "low": settings.llm_model_low,         # rewrite question, final answer
    "medium": settings.llm_model_medium,   # write SQL, safety judge
    "high": settings.llm_model_high,
    "high": settings.llm_model_high,     # router + ETL agent (old name kept so other files work)
}


def pick_llm(level: str):
    """Return the chat model for a task level: low, medium, high or AI."""
    level = level.lower()
    if level not in MODELS:
        raise ValueError(f"Unsupported level: {level}")
    return ChatGoogleGenerativeAI(model=MODELS[level], thinking_level=settings.llm_thinking)


if __name__ == "__main__":
    setup_logging("INFO")
    for lvl in ["low", "medium"]:
        reply = pick_llm(lvl).invoke("What is the capital of France? Answer in one word.")
        logger.info("%s (%s) -> %s", lvl, MODELS[lvl], reply.text)
