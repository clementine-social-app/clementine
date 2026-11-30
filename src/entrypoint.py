from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from workers import WorkerEntrypoint
import workers.asgi

from config import get_config
from db.supabase_client import SupabaseClient
from routes.admin_routes import router as admin_router
from routes.auth_routes import router as auth_router
from routes.chat_routes import router as chat_router
from routes.discovery_routes import router as discovery_router
from routes.photo_routes import router as photo_router
from routes.profile_routes import router as profile_router
from routes.safety_routes import router as safety_router

app = FastAPI(
    title="Clementine Backend API",
    description="Privacy-First Amman Community Platform",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def inject_env_middleware(request: Request, call_next):
    """
    Middleware to ensure Cloudflare Worker env bindings are attached
    to FastAPI request state for route handlers and services.
    """
    env = request.scope.get("env")
    request.state.env = env
    response = await call_next(request)
    return response


@app.get("/api/health")
async def health(request: Request):
    """
    Health check verifying Cloudflare Worker ASGI execution and Supabase PostgreSQL connectivity.
    """
    env = getattr(request.state, "env", None)
    try:
        config = get_config(env)
        client = SupabaseClient(config.supabase_url, config.supabase_service_key)
        is_connected = await client.health_check()
        database_status = "connected" if is_connected else "disconnected"
    except Exception as exc:
        database_status = f"disconnected ({exc})"

    return {
        "status": "healthy",
        "worker": "online",
        "database": database_status,
    }


app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(profile_router)
app.include_router(photo_router)
app.include_router(discovery_router)
app.include_router(safety_router)


@app.get("/control", include_in_schema=False)
async def control_panel(request: Request):
    """Serve the admin control panel (auth is enforced by the /api/admin endpoints)."""
    env = request.scope.get("env")
    if env is None or not hasattr(env, "ASSETS"):
        return Response(content="Not Found", status_code=404)
    resp = await env.ASSETS.fetch("https://assets.local/control.html")
    body = await resp.bytes()
    return Response(
        content=body,
        status_code=resp.status,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
    )


@app.get("/{path:path}")
async def frontend_assets(path: str, request: Request):
    """
    Proxy unmatched GET routes to Workers Static Assets (public/).
    Equivalent to serving a mobile-first onboarding UI beside the API.
    """
    env = request.scope.get("env")
    if env is None or not hasattr(env, "ASSETS"):
        return Response(content="Not Found", status_code=404)

    asset_path = path if path else "index.html"
    asset_url = f"https://assets.local/{asset_path}"
    resp = await env.ASSETS.fetch(asset_url)
    body = await resp.bytes()
    return Response(content=body, status_code=resp.status, headers=dict(resp.headers))


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await workers.asgi.fetch(app, request, self.env, self.ctx)


async def on_fetch(request, env, ctx=None):
    return await workers.asgi.fetch(app, request, env, ctx)
