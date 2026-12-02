from fastapi import APIRouter

from app.api.v1 import audit_logs, projects, tasks, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(users.router)
api_router.include_router(projects.router)
api_router.include_router(tasks.router)
api_router.include_router(audit_logs.router)
