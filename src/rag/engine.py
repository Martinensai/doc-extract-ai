"""End-to-end RAG Engine: auto-download, OCR extraction, chunking, indexing, retrieval, and generation."""

from dataclasses import dataclass, field
import logging
import time
from typing import Any, Callable, Dict, List, Optional

from src.config import get_settings, normalize_doc_type
from src.ingestion.downloader import build_sgg_url, download_document
from src.ingestion.legal_chunker import chunk_legal_document
from src.ingestion.ocr_extractor import extract_text_from_pdf
from src.rag.embeddings import EmbeddingService
from src.rag.generator import GeminiGenerator
from src.rag.hybrid_retriever import HybridRetriever, RetrievedChunk
from src.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], None]


@dataclass
class RAGResponse:
    """Structured output returned by LegalRAGEngine.ask()."""

    answer: str
    retrieved_chunks: List[RetrievedChunk]
    doc_status: Dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    embedding_backend: str = ""
    llm_configured: bool = False


class LegalRAGEngine:
    """Orchestrates document ingestion, hybrid retrieval, and grounded LLM generation."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        embedding_service: Optional[EmbeddingService] = None,
        generator: Optional[GeminiGenerator] = None,
    ):
        self.settings = get_settings()
        self.vector_store = vector_store or VectorStore()
        self.embedding_service = embedding_service or EmbeddingService()
        self.retriever = HybridRetriever(self.vector_store, self.embedding_service)
        self.generator = generator or GeminiGenerator()

    @staticmethod
    def make_doc_id(type_doc: str, numero_doc: str) -> str:
        return f"{normalize_doc_type(type_doc)}/{numero_doc.strip()}"

    def ensure_document_indexed(
        self,
        type_doc: str,
        numero_doc: str,
        custom_url: Optional[str] = None,
        force_reindex: bool = False,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> Dict[str, Any]:
        """Ensure a document is downloaded, OCR-extracted, chunked, and indexed in ChromaDB."""
        norm_type = normalize_doc_type(type_doc)
        clean_num = numero_doc.strip()
        doc_id = self.make_doc_id(norm_type, clean_num)

        def notify(msg: str) -> None:
            logger.info(msg)
            if progress_callback:
                progress_callback(msg)

        if not force_reindex and self.vector_store.is_document_indexed(doc_id):
            info = self.vector_store.get_document_info(doc_id) or {}
            notify(f"Document {doc_id} déjà présent dans l'index vectoriel.")
            return {"status": "already_indexed", **info}

        source_url = custom_url.strip() if custom_url else build_sgg_url(norm_type, clean_num)

        notify(f"1/4 Vérification et téléchargement de {doc_id} ({source_url})...")
        pdf_path, source_url, was_downloaded = download_document(
            type_doc=norm_type,
            numero=clean_num,
            custom_url=custom_url,
            force=force_reindex,
        )

        notify(f"2/4 Extraction du texte (PyMuPDF / OCR Tesseract) pour {doc_id}...")
        raw_text, txt_path, extract_stats = extract_text_from_pdf(
            pdf_path=pdf_path,
            type_doc=norm_type,
            numero=clean_num,
            force_ocr=force_reindex,
        )

        notify(f"3/4 Découpage juridique intelligent (Articles & Pages) pour {doc_id}...")
        chunks = chunk_legal_document(
            raw_text=raw_text,
            doc_id=doc_id,
            type_doc=norm_type,
            numero_doc=clean_num,
            source_url=source_url,
            max_chars=self.settings.chunk_size,
            overlap=self.settings.chunk_overlap,
        )
        if not chunks:
            raise RuntimeError(f"Aucun chunk généré pour {doc_id}.")

        notify(f"4/4 Vectorisation ({len(chunks)} chunks) et indexation ChromaDB...")
        vectors, backend = self.embedding_service.embed_texts([c.text for c in chunks])
        doc_meta = {
            "type_doc": norm_type,
            "numero_doc": clean_num,
            "source_url": source_url,
            "pdf_path": str(pdf_path),
            "txt_path": str(txt_path),
            "was_downloaded": was_downloaded,
            "extraction": extract_stats,
            "embedding_backend": backend,
        }
        self.vector_store.upsert_chunks(chunks, vectors, doc_meta)

        return {"status": "newly_indexed", "doc_id": doc_id, "chunk_count": len(chunks), **doc_meta}

    def ask(
        self,
        question: str,
        type_doc: Optional[str] = None,
        numero_doc: Optional[str] = None,
        custom_url: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
        top_k: Optional[int] = None,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> RAGResponse:
        """Answer a question: auto-ingest target document if missing, retrieve via Hybrid RRF, and generate."""
        t0 = time.perf_counter()
        doc_status: Dict[str, Any] = {"scope": "all_documents"}
        target_doc_id: Optional[str] = None

        if type_doc and numero_doc:
            target_doc_id = self.make_doc_id(type_doc, numero_doc)
            doc_status = self.ensure_document_indexed(
                type_doc=type_doc,
                numero_doc=numero_doc,
                custom_url=custom_url,
                progress_callback=progress_callback,
            )

        if progress_callback:
            progress_callback("Recherche hybride (ChromaDB Dense + BM25 + RRF)...")

        retrieved = self.retriever.retrieve(
            query=question,
            doc_id=target_doc_id,
            top_k_dense=self.settings.top_k_dense,
            top_k_bm25=self.settings.top_k_bm25,
            top_k_final=top_k or self.settings.top_k_final,
            rrf_k=self.settings.rrf_k,
        )

        if progress_callback:
            progress_callback("Génération de la réponse sourcée avec Gemini...")

        answer = self.generator.generate(
            question=question,
            chunks=retrieved,
            chat_history=chat_history,
        )

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return RAGResponse(
            answer=answer,
            retrieved_chunks=retrieved,
            doc_status=doc_status,
            latency_ms=latency_ms,
            embedding_backend=self.embedding_service.backend_name,
            llm_configured=self.generator.is_configured,
        )
