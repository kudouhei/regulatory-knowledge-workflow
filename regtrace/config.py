"""Environment settings for the real services and the explicit offline learning mode."""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["standard", "offline"] = "standard"
    graph_backend: Literal["neo4j", "memory"] = "neo4j"
    search_backend: Literal["qdrant", "lexical"] = "qdrant"
    workspace_id: str = "regtrace-demo"
    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = Field(default="", repr=False)
    neo4j_database: str = "neo4j"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str | None = Field(default=None, repr=False)
    qdrant_collection: str = "regtrace-passages"
    qdrant_local_path: str | None = None
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_api_key: str | None = Field(default=None, repr=False)
    llm_model: str = "qwen2.5:7b"
    llm_enabled: bool = True
    embedding_base_url: str = "http://127.0.0.1:11434/v1"
    embedding_api_key: str | None = Field(default=None, repr=False)
    embedding_model: str = "nomic-embed-text"
    request_timeout: float = Field(default=120, gt=0, le=600)
    vector_min_score: float = Field(default=0.45, ge=-1, le=1)
    retrieval_top_k: int = Field(default=3, ge=1, le=10)

    @classmethod
    def offline(cls) -> "Settings":
        return cls(mode="offline", graph_backend="memory", search_backend="lexical", llm_enabled=False)

    @classmethod
    def from_env(cls) -> "Settings":
        # Existing environment variables win over the ignored project-local file.
        load_dotenv(Path.cwd() / ".env", override=False)
        if os.environ.get("REGTRACE_MODE", "standard").lower() == "offline":
            return cls.offline()
        names = {
            "neo4j_uri": "NEO4J_URI", "neo4j_user": "NEO4J_USER",
            "neo4j_password": "NEO4J_PASSWORD", "neo4j_database": "NEO4J_DATABASE",
            "qdrant_url": "QDRANT_URL", "qdrant_api_key": "QDRANT_API_KEY",
        }
        values = {}
        for field in cls.model_fields:
            name = names.get(field, "REGTRACE_" + field.upper())
            if name in os.environ and os.environ[name] != "":
                values[field] = os.environ[name]
        return cls.model_validate(values)
