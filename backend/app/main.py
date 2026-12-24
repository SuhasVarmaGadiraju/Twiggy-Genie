import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from app.api.routes.auth import router as auth_router
from app.api.routes.cart import router as cart_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.chat import router as chat_router
from app.api.routes.eval import router as eval_router
from app.api.routes.orders import router as orders_router
from app.api.routes.profile import router as profile_router
from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.db.session import SessionLocal, engine
from app.mcp import create_mcp_http_app, mcp_http_app, mcp_server
from app.services.order_simulator import reconcile_active_orders

settings = get_settings()
_mcp_asgi_holder: dict[str, object] = {"app": mcp_http_app}


def _resolve_frontend_dist_dir() -> Path | None:
    candidates = []
    if settings.frontend_dist_dir.strip():
        candidates.append(Path(settings.frontend_dist_dir.strip()))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend([repo_root / "frontend" / "dist", Path("/app/frontend_dist")])
    for cand in candidates:
        if cand.is_dir() and (cand / "index.html").is_file():
            return cand.resolve()
    return None


async def _mcp_asgi_dispatch(scope, receive, send) -> None:
    if scope.get("type") == "http":
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        if path == "/mcp":
            target = _mcp_asgi_holder["app"]
            await target(scope, receive, send)  # type: ignore[misc]
            return
        if path == "/api" or path.startswith("/api/"):
            resp = JSONResponse(status_code=404, content={"detail": "Not Found"})
            await resp(scope, receive, send)
            return
        dist_dir = _resolve_frontend_dist_dir()
        if dist_dir is not None and method in {"GET", "HEAD"}:
            rel_path = path.lstrip("/")
            if rel_path:
                candidate = (dist_dir / rel_path).resolve()
                if candidate.is_relative_to(dist_dir) and candidate.is_file():
                    resp = FileResponse(candidate)
                    await resp(scope, receive, send)
                    return
            resp = FileResponse(dist_dir / "index.html")
            await resp(scope, receive, send)
            return

    target = _mcp_asgi_holder["app"]
    await target(scope, receive, send)  # type: ignore[misc]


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
    fresh_mcp_app = create_mcp_http_app(mcp_server)
    _mcp_asgi_holder["app"] = fresh_mcp_app
    try:
        async with fresh_mcp_app.router.lifespan_context(fresh_mcp_app):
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
app.include_router(chat_router)


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return service health status and active environment."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }


@app.get("/api/ready", tags=["health"])
def readiness_check() -> JSONResponse:
    """Verify PostgreSQL connectivity without calling any LLM provider."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return JSONResponse(
            status_code=200,
            content={"status": "ready", "database": "ok"},
        )
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable"},
        )


# Mount the Streamable HTTP MCP app at "/" so its internal "/mcp" route
# serves directly on /mcp without /mcp/mcp nesting or trailing-slash redirects.
app.mount("/", _mcp_asgi_dispatch)
