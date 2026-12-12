"""Pytest environment isolation so local backend/.env settings never interfere with unit tests."""

import os

os.environ["DATA_BACKEND"] = "json"
os.environ["DATABASE_URL"] = ""
os.environ.setdefault("APP_ENV", "development")
