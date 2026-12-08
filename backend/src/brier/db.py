"""Database connection shared by Alembic, the batch CLI and the API."""

from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine


class DatabaseNotConfigured(RuntimeError):
    pass


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise DatabaseNotConfigured("DATABASE_URL is not set")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


@lru_cache(maxsize=2)
def _engine(url: str) -> Engine:
    # UTC session time zone: instants are converted to KST explicitly where they are shown.
    return create_engine(url, pool_pre_ping=True, connect_args={"options": "-c timezone=UTC"})


def get_engine() -> Engine:
    return _engine(database_url())
