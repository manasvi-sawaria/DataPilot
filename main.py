import argparse
import logging
import uuid

from config import setup_logging

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the data agent a question.")
    parser.add_argument("question", nargs="?", help='e.g. "How many rides were cancelled?"')
    parser.add_argument("--chat", action="store_true",
                        help="keep asking questions in one conversation until you type exit")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="show route, generated SQL and other logs (on stderr)")
    args = parser.parse_args()
    if args.chat == bool(args.question):
        parser.error("give either a question or --chat")

    setup_logging("INFO" if args.verbose else None)

    # Imported after logging is set up so import-time log lines are not lost.
    from langchain_core.messages import HumanMessage
    from agents.data_agent import data_agent

    # One thread_id is one conversation
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    def ask(question: str) -> None:
        result = data_agent.invoke({"messages": [HumanMessage(content=question)]}, config)
        logger.info("Generated SQL: %s", result.get("generated_sql") or "(none)")
        logger.info("Rows: %s", result.get("rows") or "(none)")
        print(result["final_answer"])

    if not args.chat:
        ask(args.question)
        return

    print("Chat mode. Type exit to quit.")
    while True:
        try:
            question = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() == "exit":
            break
        if not question:
            continue
        try:
            ask(question)
        except Exception as e:  # e.g. a rate limit: report it and keep the conversation going
            logger.error("Could not answer: %s", e)


if __name__ == "__main__":
    main()
