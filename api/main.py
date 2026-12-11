"""HTTP API for the data agent. Run from the project root:

    uv run uvicorn api.main:app --reload
"""

import hmac
import json
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from config import settings, setup_logging
from utils.etl_tools import PROJECT_ROOT, etl_available, resolve_download_file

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
    allow_headers=["Content-Type", "X-Access-Code"],
)


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    thread_id: str = Field(..., min_length=1, max_length=100, description="One per conversation")


class QueryResponse(BaseModel):
    answer: str
    sql: str = Field("", description="Empty when the question wasn't answered with SQL")
    rows: list[dict] | None = Field(None, description="None when no query ran or it failed")
    file: str = Field("", description="File an ETL request saved (download it from /files); empty if none")


def require_access_code(x_access_code: str = Header("")) -> None:
    """With ACCESS_CODE set, a request needs the same code in the X-Access-Code header."""
    if settings.access_code and not hmac.compare_digest(x_access_code.encode(), settings.access_code.encode()):
        raise HTTPException(status_code=401, detail="Wrong or missing access code")


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "etl_enabled": etl_available(),
        "access_code_required": bool(settings.access_code),
    }


# A plain def, so FastAPI runs the blocking agent call in a worker thread
@app.post("/query", response_model=QueryResponse, dependencies=[Depends(require_access_code)])
def query(body: QueryRequest, request: Request) -> QueryResponse:
    try:
        result = request.app.state.agent.invoke(
            {"messages": [HumanMessage(content=body.question)]},
            {"configurable": {"thread_id": body.thread_id}},
        )
    except Exception:  # e.g. a model rate limit
        # Full error and traceback in the server log only: it can hold SQL, paths or provider details
        logger.exception("Agent failed (thread %s)", body.thread_id)
        raise HTTPException(status_code=502, detail="Something went wrong. Please try again in a minute.")

    return QueryResponse(
        answer=result.get("final_answer") or "",
        sql=result.get("generated_sql") or "",
        rows=_parse_rows(result.get("rows") or ""),
        file=result.get("saved_file") or "",
    )


@app.get("/files", dependencies=[Depends(require_access_code)])
def download(path: str = Query(..., max_length=300, description="e.g. data/transform/transformed_data.csv")):
    """Send a file the ETL agent saved, as a download. Only data files inside data/ are allowed."""
    # Without ETL there are no saved files, and data/ also holds the raw users.csv
    if not etl_available():
        raise HTTPException(status_code=404, detail="Downloads are only available when ETL is enabled")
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


# The built React app (cd frontend; npm run build), served at / on the same origin as the API
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
