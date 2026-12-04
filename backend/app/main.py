from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.api.sandbox_proxy import router as sandbox_proxy_router
from app.constants import API_PREFIX, APP_TITLE, APP_VERSION, HEALTH_PATH, LOG_FORMAT
from app.exceptions import AppError
from app.lifespan import lifespan

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
)

app = FastAPI(
    title=APP_TITLE,
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


app.include_router(api_router, prefix=API_PREFIX)
app.include_router(sandbox_proxy_router)


@app.get(HEALTH_PATH)
async def health() -> dict[str, str]:
    return {"status": "ok"}
