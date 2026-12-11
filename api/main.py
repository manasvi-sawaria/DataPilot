"""HTTP API for the data agent. Run from the project root:

    uv run uvicorn api.main:app --reload
"""

import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from config import setup_logging
from utils.etl_tools import resolve_download_file

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    # Build the graph once. Its MemorySaver keeps every thread's conversation until the server stops.
    from agents.data_agent import data_agent
    app.state.agent = data_agent
    yield


app = FastAPI(title="AI Data Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # the Vite dev server
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    thread_id: str = Field(..., min_length=1, max_length=100, description="One per conversation")


class QueryResponse(BaseModel):
    answer: str
    sql: str = Field("", description="Empty when the question wasn't answered with SQL")
    rows: list[dict] | None = Field(None, description="None when no query ran or it failed")
    file: str = Field("", description="File an ETL request saved (download it from /files); empty if none")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# A plain def, so FastAPI runs the blocking agent call in a worker thread
@app.post("/query", response_model=QueryResponse)
def query(body: QueryRequest, request: Request) -> QueryResponse:
    try:
        result = request.app.state.agent.invoke(
            {"messages": [HumanMessage(content=body.question)]},
            {"configurable": {"thread_id": body.thread_id}},
        )
    except Exception as e:  # e.g. a model rate limit
        logger.exception("Agent failed")
        raise HTTPException(status_code=502, detail=f"The agent failed: {e}")

    return QueryResponse(
        answer=result.get("final_answer") or "",
        sql=result.get("generated_sql") or "",
        rows=_parse_rows(result.get("rows") or ""),
        file=result.get("saved_file") or "",
    )


@app.get("/files")
def download(path: str = Query(..., max_length=300, description="e.g. data/transform/transformed_data.csv")):
    """Send a file the ETL agent saved, as a download. Only data files inside data/ are allowed."""
    try:
        file = resolve_download_file(path)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    # filename= makes the browser save it instead of opening it
    return FileResponse(file, filename=file.name)


def _parse_rows(rows: str) -> list[dict] | None:
    """utils/database.py returns rows as JSON text, or an error message if the query failed."""
    try:
        parsed = json.loads(rows)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, list) else None
