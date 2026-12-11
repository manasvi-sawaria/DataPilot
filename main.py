import argparse
import logging

from config import setup_logging

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the data agent a question.")
    parser.add_argument("question", help='e.g. "How many rides were cancelled?"')
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="show route, generated SQL and other logs (on stderr)")
    args = parser.parse_args()

    setup_logging("INFO" if args.verbose else None)

    # Imported after logging is set up so import-time log lines are not lost.
    from langchain_core.messages import HumanMessage
    from agents.data_agent import data_agent

    result = data_agent.invoke({"messages": [HumanMessage(content=args.question)]})

    # Fields a route never sets (e.g. generated_sql on the "other" route) are missing from the result.
    logger.info("Generated SQL: %s", result.get("generated_sql") or "(none)")
    logger.info("Rows: %s", result.get("rows") or "(none)")

    print(result["final_answer"])


if __name__ == "__main__":
    main()
