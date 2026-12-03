# \backend\app\api\router.py

# backend/app/api/router.py
from fastapi import APIRouter, Depends

from app.api.routes import applications, cvs, dashboard, jobs, notifications, pipeline, profile
from app.core.security import require_api_key

api_router = APIRouter(dependencies=[Depends(require_api_key)])
for module in (profile, cvs, jobs, applications, notifications, dashboard, pipeline):
    api_router.include_router(module.router)
