"""Vercel entry point: serves the FastAPI app in backend/app."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402,F401

init_db()
