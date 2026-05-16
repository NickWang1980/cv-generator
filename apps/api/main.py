"""FastAPI application factory for the openJobsPredator API.

Provides ``create_app()`` which configures middleware, error handlers, routers,
and the WebSocket router. The module-level ``app`` is the entry point used by
``uvicorn apps.api.main:app --reload --port 18000``.
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from packages.common.config import get_settings
from packages.common.errors import register_error_handlers
from packages.common.logging import configure_logging, get_logger

if TYPE_CHECKING:
    pass


_ROUTER_MODULES: tuple[tuple[str, str], ...] = (
    ("auth", "Auth"),
    ("users", "Users"),
    ("profiles", "Profiles"),
    ("sites", "Sites"),
    ("llm", "LLM"),
    ("search", "Search"),
    ("cv", "CV"),
    ("apply", "Apply"),
    ("applications", "Applications"),
    ("settings", "Settings"),
    ("admin", "Admin"),
)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    logger = get_logger("apps.api.main")

    app = FastAPI(
        title="openJobsPredator API",
        version="1.0.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    # --- CORS ------------------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_base_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Custom middleware -----------------------------------------------
    # Imported lazily so this module remains importable even if a sibling
    # middleware file is being edited.
    from apps.api.middleware.tenant_scope import TenantScopeMiddleware
    from apps.api.middleware.audit import AuditMiddleware
    from apps.api.middleware.rate_limit import RateLimitMiddleware

    app.add_middleware(AuditMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(TenantScopeMiddleware)

    # --- Error handlers --------------------------------------------------
    register_error_handlers(app)

    # --- REST routers ----------------------------------------------------
    for mod_name, tag in _ROUTER_MODULES:
        try:
            module = import_module(f"apps.api.routers.{mod_name}")
        except ImportError as exc:
            logger.warning(
                "router_import_failed",
                router=mod_name,
                error=str(exc),
            )
            continue
        router = getattr(module, "router", None)
        if router is None:
            logger.warning("router_missing_attr", router=mod_name)
            continue
        app.include_router(router, prefix="/api/v1", tags=[tag])

    # --- WebSocket router ------------------------------------------------
    try:
        ws_module = import_module("apps.api.ws")
        ws_router = getattr(ws_module, "ws_router", None)
        if ws_router is not None:
            app.include_router(ws_router, prefix="/ws")
        else:
            logger.warning("ws_router_missing_attr")
    except ImportError as exc:
        logger.warning("ws_router_import_failed", error=str(exc))

    @app.on_event("startup")
    async def _on_startup() -> None:  # pragma: no cover - trivial
        configure_logging(settings.log_level, settings.log_format)
        logger.info(
            "api_startup",
            app_env=settings.app_env,
            app_name=settings.app_name,
        )

    @app.get("/health", tags=["Meta"])
    async def health() -> dict[str, str]:
        """Liveness probe."""
        return {"status": "ok"}

    return app


app = create_app()
