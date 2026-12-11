"""SQLite snapshots with an atomic, one-time human decision."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .models import ReviewRequest


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS analyses (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    analysis_id TEXT PRIMARY KEY REFERENCES analyses(id),
                    payload TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, plan: dict) -> dict:
        analysis = {**plan, "id": uuid4().hex, "status": "PENDING_REVIEW", "created_at": now(), "review": None}
        with self.connect() as db:
            db.execute("INSERT INTO analyses VALUES (?, ?, ?)",
                       (analysis["id"], analysis["created_at"], json.dumps(analysis)))
        return analysis

    def get(self, analysis_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if row is None:
            raise KeyError(analysis_id)
        return json.loads(row[0])

    def list(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM analyses ORDER BY created_at DESC, id DESC").fetchall()
        return [json.loads(row[0]) for row in rows]

    def review(self, analysis_id: str, request: ReviewRequest, current_revision: str) -> dict:
        with self.connect() as db:
            # Lock before reading, so two reviewers cannot both accept the same snapshot.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
            if row is None:
                raise KeyError(analysis_id)
            analysis = json.loads(row[0])
            if analysis["status"] != "PENDING_REVIEW":
                raise Conflict("This analysis already has a final review. Create a new analysis to reassess it.")
            if not (request.graph_revision == analysis["graph_revision"] == current_revision):
                raise Conflict("The graph or scenario changed. Create and review a fresh analysis.")
            if analysis["warnings"] and request.decision == "APPROVED":
                raise Conflict("Resolve unconfirmed mappings and create a fresh analysis before approval.")
            review = {"decision": request.decision, "reviewer": request.reviewer,
                      "rationale": request.rationale, "reviewed_at": now()}
            analysis.update(status=request.decision, review=review)
            db.execute("INSERT INTO reviews VALUES (?, ?)", (analysis_id, json.dumps(review)))
            db.execute("UPDATE analyses SET payload = ? WHERE id = ?", (json.dumps(analysis), analysis_id))
        return analysis
