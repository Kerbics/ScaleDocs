from sqlalchemy import text

from app.db.database import engine


def migrate() -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS document_sections (
            id VARCHAR(36) PRIMARY KEY,
            document_id VARCHAR(36) NOT NULL
                REFERENCES documents(id) ON DELETE CASCADE,
            section_index INTEGER NOT NULL,
            title VARCHAR(255) NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            CONSTRAINT uq_document_section_index
                UNIQUE (document_id, section_index)
        )
        """,
        """
        CREATE INDEX IF NOT EXISTS ix_document_sections_document_id
        ON document_sections(document_id)
        """,
        """
        ALTER TABLE document_chunks
        ADD COLUMN IF NOT EXISTS parent_id VARCHAR(36)
        """,
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'fk_document_chunks_parent_id'
            ) THEN
                ALTER TABLE document_chunks
                ADD CONSTRAINT fk_document_chunks_parent_id
                FOREIGN KEY (parent_id)
                REFERENCES document_sections(id)
                ON DELETE CASCADE;
            END IF;
        END
        $$
        """,
        """
        CREATE INDEX IF NOT EXISTS ix_document_chunks_parent_id
        ON document_chunks(parent_id)
        """
    ]

    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))

    print("Parent-child chunk migration completed.")


if __name__ == "__main__":
    migrate()
