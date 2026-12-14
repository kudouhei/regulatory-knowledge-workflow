"""Keep uploaded originals, parsed passages and provenance in local SQLite.

Uploads become search sources. They do not create requirements or confirmed graph
dependencies. Deletion is soft, and never modifies a saved impact assessment.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .models import Passage, Source
from .store import now

MAX_DOCUMENTS = 20
MAX_TOTAL_CHUNKS = 1000


class DocumentStore:
    def __init__(self, path: str | Path, workspace: str):
        self.path = Path(path)
        self.workspace = workspace
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    workspace TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    parsed TEXT NOT NULL,
                    original BLOB NOT NULL,
                    deleted_at TEXT,
                    UNIQUE(workspace, sha256)
                )
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def summary(row) -> dict:
        parsed = json.loads(row["parsed"])
        return {
            "id": row["id"], "source_id": "upload-" + row["id"],
            "filename": row["filename"], "media_type": row["media_type"],
            "size_bytes": row["size_bytes"], "sha256": row["sha256"],
            "uploaded_at": row["uploaded_at"], "pages": parsed["pages"],
            "paragraphs": parsed["paragraphs"], "characters": parsed["characters"],
            "chunk_count": len(parsed["chunks"]), "warnings": parsed["warnings"],
        }

    def rows(self) -> list:
        with self.connect() as db:
            return db.execute(
                "SELECT id,workspace,sha256,filename,media_type,size_bytes,uploaded_at,parsed,deleted_at "
                "FROM documents WHERE workspace = ? AND deleted_at IS NULL ORDER BY uploaded_at, id",
                (self.workspace,),
            ).fetchall()

    def list(self) -> list[dict]:
        return [self.summary(row) for row in self.rows()]

    def get(self, document_id: str):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM documents WHERE workspace = ? AND id = ? AND deleted_at IS NULL",
                (self.workspace, document_id),
            ).fetchone()
        if row is None:
            raise KeyError(document_id)
        return row

    def save(self, parsed: dict, original: bytes) -> tuple[dict, bool]:
        digest = hashlib.sha256(original).hexdigest()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM documents WHERE workspace = ? AND sha256 = ?",
                                  (self.workspace, digest)).fetchone()
            if existing is not None and existing["deleted_at"] is None:
                return self.summary(existing), True
            active = db.execute("SELECT parsed FROM documents WHERE workspace = ? AND deleted_at IS NULL",
                                (self.workspace,)).fetchall()
            if len(active) >= MAX_DOCUMENTS:
                raise ValueError(f"This learning workspace supports up to {MAX_DOCUMENTS} uploaded documents. Remove an existing document first.")
            count = sum(len(json.loads(row["parsed"])["chunks"]) for row in active)
            if count + len(parsed["chunks"]) > MAX_TOTAL_CHUNKS:
                raise ValueError(f"The uploaded corpus exceeds {MAX_TOTAL_CHUNKS} passages. Use smaller documents or remove unused sources.")
            if existing is not None:
                # Restore the same content and IDs so past source references stay stable.
                document_id = existing["id"]
                db.execute("UPDATE documents SET deleted_at = NULL WHERE id = ?", (document_id,))
            else:
                document_id = uuid4().hex
                db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                           (document_id, self.workspace, digest, parsed["filename"], parsed["media_type"],
                            len(original), now(), json.dumps(parsed, ensure_ascii=False), original))
            row = db.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        return self.summary(row), False

    def delete(self, document_id: str) -> None:
        with self.connect() as db:
            cursor = db.execute("UPDATE documents SET deleted_at = ? WHERE workspace = ? AND id = ? AND deleted_at IS NULL",
                                (now(), self.workspace, document_id))
            if not cursor.rowcount:
                raise KeyError(document_id)

    @staticmethod
    def passages(row) -> list[Passage]:
        parsed = json.loads(row["parsed"])
        return [Passage(id=f"P-{row['id']}-{index:04d}", source_id="upload-" + row["id"],
                        section=chunk["section"], text=chunk["text"], node_ids=[])
                for index, chunk in enumerate(parsed["chunks"], 1)]

    def corpus(self) -> tuple[list[Source], list[Passage]]:
        sources, passages = [], []
        for row in self.rows():
            sources.append(Source(id="upload-" + row["id"], title=row["filename"], kind="uploaded_document",
                                  url=f"/api/documents/{row['id']}/file", version=row["sha256"][:16],
                                  description="Uploaded document with extracted text. Its authority and applicability have not been independently confirmed."))
            passages.extend(self.passages(row))
        return sources, passages

    def detail(self, document_id: str) -> dict:
        row = self.get(document_id)
        return {"document": self.summary(row),
                "chunks": [{"id": p.id, "section": p.section, "text": p.text} for p in self.passages(row)]}
