from contextlib import contextmanager
from sqlalchemy import text

from app.db.database import engine


@contextmanager
def document_lock(document_id: str):
    connection = engine.connect()

    try:
        connection.execute(
            text("SELECT pg_advisory_lock(hashtextextended(:document_id, 0))"),
            {"document_id": document_id}
        )

        connection.commit()

        yield

    finally:
        connection.execute(
            text("SELECT pg_advisory_unlock(hashtextextended(:document_id, 0))"),
            {"document_id": document_id}
        )

        connection.commit()
        connection.close()