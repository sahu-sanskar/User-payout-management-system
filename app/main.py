from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .db import init_db
from .errors import DomainError
from .routers import admin, sales, users, withdrawals


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="User Payout Management System",
    version="1.0.0",
    description="Affiliate payout ledger: advances, reconciliation, withdrawals (Q1) "
    "and failed-payout recovery (Q2).",
    lifespan=lifespan,
)


@app.exception_handler(DomainError)
async def _domain_error_handler(_: Request, exc: DomainError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.code, "detail": exc.detail},
    )


API_PREFIX = "/api/v1"
for module in (users, sales, admin, withdrawals):
    app.include_router(module.router, prefix=API_PREFIX)


@app.get("/health")
def health():
    return {"status": "ok"}
