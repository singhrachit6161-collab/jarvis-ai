"""Semantic memory with ChromaDB (optional).

ChromaDB's default embedding model (all-MiniLM-L6-v2, ~80 MB) is downloaded on
first use. If ChromaDB is missing or the model can't be loaded (offline), the
store reports ``available = False`` and the memory manager falls back to
SQLite keyword search.
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


class VectorStore:
    def __init__(self, path: Path, enabled: bool = True) -> None:
        self.available = False
        self._col = None
        if not enabled:
            return
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            client = chromadb.PersistentClient(
                path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
            )
            self._col = client.get_or_create_collection("jarvis_memory", metadata={"hnsw:space": "cosine"})
            self.available = True
        except Exception as exc:  # ImportError or init failure
            log.warning("Semantic memory unavailable: %s", exc)

    def add(self, memory_id: int, text: str, kind: str) -> None:
        if not self.available:
            return
        try:
            self._col.upsert(ids=[str(memory_id)], documents=[text], metadatas=[{"kind": kind}])
        except Exception as exc:
            log.warning("Vector add failed (%s); disabling semantic memory", exc)
            self.available = False

    def search(self, text: str, n: int = 4, max_distance: float = 0.75) -> list[int]:
        if not self.available or not text.strip():
            return []
        try:
            count = self._col.count()
            if not count:
                return []
            res = self._col.query(query_texts=[text], n_results=min(n, count))
            ids, dists = res["ids"][0], res["distances"][0]
            return [int(i) for i, d in zip(ids, dists) if d <= max_distance]
        except Exception as exc:
            log.warning("Vector search failed: %s", exc)
            return []

    def delete(self, memory_id: int) -> None:
        if self.available:
            try:
                self._col.delete(ids=[str(memory_id)])
            except Exception:
                pass

    def clear(self) -> None:
        if self.available:
            try:
                ids = self._col.get()["ids"]
                if ids:
                    self._col.delete(ids=ids)
            except Exception as exc:
                log.warning("Vector clear failed: %s", exc)
