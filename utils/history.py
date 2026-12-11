"""Turns earlier conversation messages into text for a prompt."""

MAX_MESSAGES = 6      # the last three question/answer pairs
MAX_CHARS = 500       # per message, so a long answer doesn't swamp the prompt


def format_history(messages: list) -> str:
    lines = []
    for message in messages[-MAX_MESSAGES:]:
        speaker = "User" if message.type == "human" else "Assistant"
        lines.append(f"{speaker}: {message.text[:MAX_CHARS]}")
    return "\n".join(lines)
