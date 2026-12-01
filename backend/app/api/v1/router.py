from fastapi import APIRouter

from app.api.v1 import (
    auth,
    drivers,
    health,
    imports,
    mobile,
    ocr,
    org,
    transactions,
    users,
    vehicles,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["system"])
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(org.router)
api_router.include_router(vehicles.router)
api_router.include_router(drivers.router)
api_router.include_router(imports.router)
api_router.include_router(transactions.router)
api_router.include_router(mobile.router)
api_router.include_router(ocr.router)
