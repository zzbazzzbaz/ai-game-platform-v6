from __future__ import annotations

from fastapi import APIRouter

from app.api import auth, chat, conversations, deployments, games, play_internal

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(games.router)
api_router.include_router(conversations.router)
api_router.include_router(chat.router)
api_router.include_router(deployments.router)
api_router.include_router(play_internal.router)
