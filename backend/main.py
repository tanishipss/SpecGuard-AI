import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api.auth import router as auth_router
from backend.api.chat import router as chat_router
from backend.api.eval import router as eval_router
from backend.api.eval_runs import router as eval_runs_router
from backend.api.ingest import router as ingest_router
from backend.api.retrieve import router as retrieve_router
from backend.config import settings
from backend.db import SessionLocal, get_db
from backend.evaluation.service import mark_interrupted_runs
from backend.observability import configure_logging
from backend.rate_limit import limiter

configure_logging()



@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Evaluation runs execute inside this process, so any still marked active
    # were cut off by the last shutdown.
    try:
        with SessionLocal() as db:
            mark_interrupted_runs(db)
    except SQLAlchemyError:
        # The rest of the app must start without the evaluation tables.
        logging.getLogger(__name__).warning(
            "Could not check for interrupted evaluation runs; is `alembic upgrade head` applied?", exc_info=True
        )
    yield


app = FastAPI(title="SpecGuard AI — 3GPP Standards RAG Chatbot", lifespan=lifespan)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(ingest_router, prefix="/api/v1")
app.include_router(retrieve_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")
app.include_router(eval_router, prefix="/api/v1")
app.include_router(eval_runs_router, prefix="/api/v1")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
        return {"database": "connected"}
    except Exception:
        return {"database": "unavailable"}
