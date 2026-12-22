"""Strict PostgreSQL test isolation helpers for MRKT backend tests."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

FORBIDDEN_DATABASES = frozenset({"mrkt", "mrkt_mig_test_p12"})


def _extract_db_name(db_url: str) -> str:
    parsed = urlparse(db_url)
    return parsed.path.lstrip("/").split("?")[0].strip()


def require_isolated_test_db_url() -> str:
    """Return TEST_DATABASE_URL after verifying it targets an isolated temporary DB."""
    db_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not db_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must be explicitly set to a dedicated isolated test database "
            "(fallback to 'mrkt' or 'mrkt_mig_test_p12' is forbidden)."
        )

    db_name = _extract_db_name(db_url)
    if not db_name or db_name in FORBIDDEN_DATABASES:
        raise RuntimeError(
            f"Refusing to run tests against protected database '{db_name or '<empty>'}'. "
            "Use a dedicated temporary PostgreSQL database."
        )
    return db_url


def create_isolated_pg_engine() -> tuple[Engine, str]:
    """Create a SQLAlchemy Engine and assert current_database() is isolated."""
    db_url = require_isolated_test_db_url()
    expected_db = _extract_db_name(db_url)
    engine = create_engine(db_url, pool_pre_ping=True, future=True)
    try:
        with engine.connect() as probe:
            actual_db = probe.execute(text("SELECT current_database()")).scalar()
    except Exception:
        engine.dispose()
        raise

    if actual_db in FORBIDDEN_DATABASES or actual_db != expected_db:
        engine.dispose()
        raise RuntimeError(
            f"Database isolation check failed: expected '{expected_db}', got '{actual_db}'."
        )
    return engine, db_url
