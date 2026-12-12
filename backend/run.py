"""Local development entry point.

Windows:  python run.py
Render:   gunicorn wsgi:app --bind 0.0.0.0:$PORT   (see render.yaml)
"""
from __future__ import annotations

from app import create_app
from app.config import Config

app = create_app(Config)

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
