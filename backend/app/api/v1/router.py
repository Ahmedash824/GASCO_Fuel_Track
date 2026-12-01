from fastapi import APIRouter

from app.api.v1 import auth, health, org, users

api_router = APIRouter()
api_router.include_router(health.router, tags=["system"])
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(org.router)
