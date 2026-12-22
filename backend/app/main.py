from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.auth import router as auth_router
from app.api.routes.cart import router as cart_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.eval import router as eval_router
from app.api.routes.profile import router as profile_router
from app.core.config import get_settings
from app.core.exceptions import CommerceError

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

@app.exception_handler(CommerceError)
def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
    """Return structured machine-readable error responses for domain errors."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(eval_router)
app.include_router(catalog_router)
app.include_router(cart_router)


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return service health status and active environment."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }
