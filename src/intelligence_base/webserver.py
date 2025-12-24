# # Copyright (C) KonaAI - All Rights Reserved
"""This module starts the FastAPI app"""
import time

import uvicorn
from starlette.requests import Request

from intelligence_base.admin.console import setup_nicegui_app
from intelligence_base.api_routes import app
from intelligence_base.utils.api_response import APIResponse
from intelligence_base.utils.status import Status
from intelligence_base.utils.status import StatusType


@app.exception_handler(Exception)
async def custom_exception_handler(request: Request, exc: Exception):
    """
    Handles unhandled exceptions during request processing.

    This asynchronous function is triggered when an unhandled exception occurs
    while processing a request. It logs the error details and returns a standardized
    API response with a 500 status code.

    Args:
    ----
        request (Request): The incoming HTTP request object.
        exc (Exception): The exception that was raised.

    Returns:
        APIResponse: A response object containing the error status, a 500 status code,
        a generic error message, and the exception details.
    """
    Status.FAILED(
        "Unhandled exception",
        request_path=request.url.path,
        method=request.method,
    )

    return APIResponse(
        status=StatusType.FAILED,
        status_code=500,
        message="Something went wrong!",
        error=str(exc),
    )


def main(port: int):
    """
    Starts the FastAPI application on the specified port.
    This function sets up the NiceGUI app, logs the server status, waits briefly for the console to be ready,
    and then runs the Uvicorn server on all available network interfaces.
    Args:
    ----
        port (int): The port number on which to run the web server.
    """
    setup_nicegui_app(app)

    # hostname = socket.gethostname()
    # local_ip = socket.gethostbyname(hostname)
    # Status.INFO(f"Running webserver on: {hostname} [{local_ip}]")
    Status.INFO(f"Running webserver on port: {port}")

    time.sleep(1)  # Wait for the console to be ready

    uvicorn.run(
        app=app,
        port=port,
        timeout_graceful_shutdown=5,
        host="0.0.0.0",  # nosec
        access_log=False,
    )


if __name__ == "__main__":
    main(port=80)
