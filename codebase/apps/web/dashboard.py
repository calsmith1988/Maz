"""
Web dashboard sub-app.
Serves the operations dashboard HTML page at the mount root.
All data comes from the API — the dashboard is purely a client.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import HTMLResponse


_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


def create_dashboard_app() -> FastAPI:
    dashboard = FastAPI(title="Maz Dashboard")

    @dashboard.get("/", response_class=HTMLResponse)
    async def dashboard_index():
        html_path = os.path.join(_STATIC_DIR, "index.html")
        with open(html_path, encoding="utf-8") as f:
            return HTMLResponse(content=f.read())

    return dashboard
