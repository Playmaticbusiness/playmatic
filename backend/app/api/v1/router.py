from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    dashboard_analytics,
    dashboard_clients,
    dashboard_conversations,
    dashboard_reservations,
    dashboard_settings,
    dashboard_tables,
    health,
    realtime,
    webhooks,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(webhooks.router)
api_router.include_router(auth.router)
api_router.include_router(realtime.router)
api_router.include_router(dashboard_reservations.router)
api_router.include_router(dashboard_conversations.router)
api_router.include_router(dashboard_tables.router)
api_router.include_router(dashboard_settings.router)
api_router.include_router(dashboard_analytics.router)
api_router.include_router(dashboard_clients.router)
