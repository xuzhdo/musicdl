"""Desktop and Web UI package for musicdl."""

from .app import main, run_app
from .server import create_app

__all__ = ["create_app", "main", "run_app"]
