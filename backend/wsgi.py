"""WSGI entry point used by Gunicorn on Render."""
from __future__ import annotations

from app import create_app
from app.config import Config

app = create_app(Config)
