from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.eval import router as eval_router
from app.api.routes.profile import router as profile_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(eval_router)


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return service health status and active environment."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }
