import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.auth import router as auth_router
from app.api.routes.cart import router as cart_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.eval import router as eval_router
from app.api.routes.orders import router as orders_router
from app.api.routes.profile import router as profile_router
from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.db.session import SessionLocal
from app.mcp import mcp_http_app
from app.services.order_simulator import reconcile_active_orders

settings = get_settings()


async def _order_simulator_loop() -> None:
    """Periodically reconcile active simulated orders using persisted timestamps."""
    interval = max(1, settings.order_sim_step_seconds)
    while True:
        try:
            await asyncio.sleep(interval)
            with SessionLocal() as db:
                reconcile_active_orders(db)
        except asyncio.CancelledError:
            break
        except Exception:
            # Keep background loop resilient without crashing the server.
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_order_simulator_loop())
    try:
        async with mcp_http_app.router.lifespan_context(mcp_http_app):
            yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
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
app.include_router(orders_router)


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return service health status and active environment."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }


# Mount the Streamable HTTP MCP app at "/" so its internal "/mcp" route
# serves directly on /mcp without /mcp/mcp nesting or trailing-slash redirects.
app.mount("/", mcp_http_app)
