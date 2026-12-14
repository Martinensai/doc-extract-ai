"""Persistent ChromaDB vector store and JSON document registry."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb

from src.config import CHROMA_DIR, REGISTRY_PATH
from src.ingestion.legal_chunker import DocumentChunk

logger = logging.getLogger(__name__)

COLLECTION_NAME = "legal_documents"


class VectorStore:
    """Manages ChromaDB persistent storage and indexed document metadata."""

    def __init__(self, persist_dir: Path = CHROMA_DIR, registry_path: Path = REGISTRY_PATH):
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = Path(registry_path)
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)

        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    def _load_registry(self) -> Dict[str, Any]:
        if not self.registry_path.exists():
            return {}
        try:
            return json.loads(self.registry_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_registry(self, registry: Dict[str, Any]) -> None:
        self.registry_path.write_text(
            json.dumps(registry, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def is_document_indexed(self, doc_id: str) -> bool:
        registry = self._load_registry()
        if doc_id not in registry:
            return False
        existing = self.collection.get(where={"doc_id": doc_id}, limit=1)
        return len(existing.get("ids", [])) > 0

    def get_document_info(self, doc_id: str) -> Optional[Dict[str, Any]]:
        return self._load_registry().get(doc_id)

    def list_documents(self) -> List[Dict[str, Any]]:
        registry = self._load_registry()
        return sorted(registry.values(), key=lambda d: d.get("indexed_at", ""), reverse=True)

    def delete_document(self, doc_id: str) -> None:
        existing = self.collection.get(where={"doc_id": doc_id})
        if existing.get("ids"):
            self.collection.delete(ids=existing["ids"])
        registry = self._load_registry()
        if doc_id in registry:
            del registry[doc_id]
            self._save_registry(registry)

    def upsert_chunks(
        self,
        chunks: List[DocumentChunk],
        embeddings: List[List[float]],
        doc_meta: Dict[str, Any],
    ) -> None:
        """Replace any previous chunks for doc_id and upsert the new chunks."""
        if not chunks:
            return

        doc_id = chunks[0].doc_id
        existing = self.collection.get(where={"doc_id": doc_id})
        if existing.get("ids"):
            self.collection.delete(ids=existing["ids"])

        self.collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=embeddings,
            metadatas=[c.to_metadata() for c in chunks],
        )

        registry = self._load_registry()
        registry[doc_id] = {
            **doc_meta,
            "doc_id": doc_id,
            "chunk_count": len(chunks),
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        }
        self._save_registry(registry)
        logger.info("Document %s indexé (%d chunks).", doc_id, len(chunks))

    def query_dense(
        self,
        query_embedding: List[float],
        top_k: int = 10,
        doc_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Query ChromaDB by cosine similarity."""
        total = self.collection.count()
        if total == 0:
            return []

        kwargs: Dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": min(top_k, total),
            "include": ["documents", "metadatas", "distances"],
        }
        if doc_id:
            kwargs["where"] = {"doc_id": doc_id}

        res = self.collection.query(**kwargs)
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]

        results = []
        for cid, text, meta, dist in zip(ids, docs, metas, dists):
            results.append(
                {
                    "chunk_id": cid,
                    "text": text,
                    "metadata": meta,
                    "dense_score": max(0.0, 1.0 - float(dist)),
                }
            )
        return results

    def get_all_chunks(self, doc_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return stored chunks (optionally filtered by doc_id) for BM25 sparse indexing."""
        kwargs: Dict[str, Any] = {"include": ["documents", "metadatas"]}
        if doc_id:
            kwargs["where"] = {"doc_id": doc_id}

        res = self.collection.get(**kwargs)
        results = []
        for cid, text, meta in zip(
            res.get("ids", []),
            res.get("documents", []),
            res.get("metadatas", []),
        ):
            results.append({"chunk_id": cid, "text": text, "metadata": meta})
        return results
