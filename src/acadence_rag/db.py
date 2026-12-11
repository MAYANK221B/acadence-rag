"""Open PostgreSQL connections for Acadence vector data."""

import os

import psycopg
from pgvector.psycopg import register_vector


def connect() -> psycopg.Connection:
    """Open a pgvector-ready connection using the configured DSN."""
    dsn = os.environ.get("ACADENCE_DATABASE_URL")
    if not dsn or not dsn.strip():
        raise RuntimeError(
            "Set ACADENCE_DATABASE_URL to the PostgreSQL connection string"
        )

    connection = psycopg.connect(dsn)
    try:
        register_vector(connection)
    except Exception:
        connection.close()
        raise
    return connection
