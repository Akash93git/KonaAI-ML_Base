# # Copyright (C) KonaAI - All Rights Reserved
"""Register all API routers"""
from intelligence_base.butler.api import butler_router
from intelligence_base.butler.api_setup import app  # Import app after it's created


# Configure main router after all components are initialized
app.include_router(butler_router, prefix="/api")
