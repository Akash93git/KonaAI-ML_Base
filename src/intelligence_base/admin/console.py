# # Copyright (C) KonaAI - All Rights Reserved
"""This module contains the main NiceGUI application."""
import secrets
from typing import Optional

from fastapi import FastAPI
from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import app
from nicegui import ui
from starlette.middleware.base import BaseHTTPMiddleware

from intelligence_base.admin.all_pages import create_ui_routes
from intelligence_base.utils.conf import Setup
from intelligence_base.utils.status import Status


unrestricted_page_routes = {"/login"}


class AuthMiddleware(BaseHTTPMiddleware):
    """Middleware to restrict access to authenticated users only."""

    async def dispatch(self, request: Request, call_next):
        """Dispatch middleware to restrict access to authenticated users only."""
        if request.url.path.startswith("/api"):
            return await call_next(request)

        if not app.storage.user.get("authenticated", False):
            if (
                not request.url.path.startswith("/_nicegui")
                and request.url.path not in unrestricted_page_routes
            ):
                app.storage.user["referrer_path"] = request.url.path
                return RedirectResponse("/login")

        return await call_next(request)


def setup_nicegui_app(fastapi_app: FastAPI) -> app:  # type: ignore
    """
    Configure and run the NiceGUI application integrated with FastAPI.
    """

    # Setup UI routes
    create_ui_routes()

    # Add authentication middleware
    app.add_middleware(AuthMiddleware)

    # Register exception handler
    app.on_exception(_handle_exception)

    # CORRECT: use importlib.resources path directly
    favicon_path = Setup().assets_path.joinpath("konaai.ico")

    ui.run_with(
        fastapi_app,
        title="KonaAI Intelligence",
        storage_secret=secrets.token_urlsafe(32),
        favicon=favicon_path,
    )


def _handle_exception(exc: Optional[Exception] = None):
    """Handle uncaught exceptions in the NiceGUI app."""
    Status.FAILED(
        "An unexpected error occurred in the NiceGUI application.",
        error=exc,
    )


if __name__ in {"__main__", "__mp_main__"}:
    create_ui_routes()
    ui.run(
        title="KonaAI Intelligence",
        storage_secret=secrets.token_urlsafe(32),
        reload=True,
    )
