"""FastAPI REST backend for DocuExtract AI (Legal & Financial RAG Engine)."""

import logging
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.ingestion.downloader import DocumentDownloadError
from src.rag.engine import LegalRAGEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="DocuExtract AI - Legal & Financial RAG API",
    description="API RAG hybride (ChromaDB + BM25 + RRF + Gemini) avec téléchargement automatique et OCR.",
    version="2.0.0",
)

_engine: Optional[LegalRAGEngine] = None


def get_engine() -> LegalRAGEngine:
    global _engine
    if _engine is None:
        _engine = LegalRAGEngine()
    return _engine


class IngestRequest(BaseModel):
    type_doc: str = Field(..., examples=["decret"])
    numero_doc: str = Field(..., examples=["2025-652"])
    custom_url: Optional[str] = Field(default=None, description="URL PDF personnalisée optionnelle")
    force_reindex: bool = False


class ChatMessage(BaseModel):
    role: str
    content: str


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2)
    type_doc: Optional[str] = Field(default=None, examples=["decret"])
    numero_doc: Optional[str] = Field(default=None, examples=["2025-652"])
    custom_url: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=20)
    chat_history: List[ChatMessage] = Field(default_factory=list)


class SourceChunkOut(BaseModel):
    chunk_id: str
    article: str
    page_start: int
    page_end: int
    doc_id: str
    source_url: str
    rrf_score: float
    dense_score: float
    bm25_score: float
    excerpt: str


class AskResponse(BaseModel):
    answer: str
    latency_ms: float
    embedding_backend: str
    llm_configured: bool
    doc_status: Dict[str, Any]
    sources: List[SourceChunkOut]


@app.get("/health")
def health_check():
    engine = get_engine()
    return {
        "status": "ok",
        "indexed_documents": len(engine.vector_store.list_documents()),
        "embedding_backend": engine.embedding_service.backend_name,
        "llm_configured": engine.generator.is_configured,
    }


@app.get("/documents")
def list_documents():
    engine = get_engine()
    return {"documents": engine.vector_store.list_documents()}


@app.post("/ingest")
def ingest_document(payload: IngestRequest):
    engine = get_engine()
    try:
        result = engine.ensure_document_indexed(
            type_doc=payload.type_doc,
            numero_doc=payload.numero_doc,
            custom_url=payload.custom_url,
            force_reindex=payload.force_reindex,
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DocumentDownloadError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Erreur lors de l'ingestion")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/ask", response_model=AskResponse)
def ask_question(payload: AskRequest):
    engine = get_engine()
    try:
        res = engine.ask(
            question=payload.question,
            type_doc=payload.type_doc,
            numero_doc=payload.numero_doc,
            custom_url=payload.custom_url,
            chat_history=[m.model_dump() for m in payload.chat_history],
            top_k=payload.top_k,
        )
        sources = [
            SourceChunkOut(
                chunk_id=c.chunk_id,
                article=str(c.metadata.get("article", "")),
                page_start=int(c.metadata.get("page_start", 1)),
                page_end=int(c.metadata.get("page_end", 1)),
                doc_id=str(c.metadata.get("doc_id", "")),
                source_url=str(c.metadata.get("source_url", "")),
                rrf_score=round(c.rrf_score, 5),
                dense_score=round(c.dense_score, 4),
                bm25_score=round(c.bm25_score, 4),
                excerpt=c.text,
            )
            for c in res.retrieved_chunks
        ]
        return AskResponse(
            answer=res.answer,
            latency_ms=res.latency_ms,
            embedding_backend=res.embedding_backend,
            llm_configured=res.llm_configured,
            doc_status=res.doc_status,
            sources=sources,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DocumentDownloadError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Erreur lors de la requête RAG")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/documents/{type_doc}/{numero_doc}")
def delete_document(type_doc: str, numero_doc: str):
    engine = get_engine()
    doc_id = engine.make_doc_id(type_doc, numero_doc)
    engine.vector_store.delete_document(doc_id)
    return {"deleted": doc_id}
