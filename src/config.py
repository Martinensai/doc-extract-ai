"""Central configuration for DocuExtract AI (Legal & Financial RAG Engine)."""

from dataclasses import dataclass
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
EXTRACTED_DIR = DATA_DIR / "extracted"
CHROMA_DIR = DATA_DIR / "chroma_db"
REGISTRY_PATH = DATA_DIR / "registry.json"

VALID_DOC_TYPES = ("decret", "loi", "ordonnance", "arrete", "accord", "decision")

DOC_TYPE_ALIASES = {
    "decrets": "decret",
    "lois": "loi",
    "ordonnances": "ordonnance",
    "arretes": "arrete",
    "accords": "accord",
    "decisions": "decision",
}


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables with sensible defaults."""

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_llm_model: str = os.getenv("GEMINI_LLM_MODEL", "gemini-3.5-flash-lite")
    gemini_embedding_model: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    sgg_base_url: str = os.getenv("SGG_BASE_URL", "https://sgg.gouv.bj/doc/")
    chunk_size: int = int(os.getenv("RAG_CHUNK_SIZE", "1000"))
    chunk_overlap: int = int(os.getenv("RAG_CHUNK_OVERLAP", "150"))
    top_k_dense: int = int(os.getenv("RAG_TOP_K_DENSE", "10"))
    top_k_bm25: int = int(os.getenv("RAG_TOP_K_BM25", "10"))
    top_k_final: int = int(os.getenv("RAG_TOP_K_FINAL", "5"))
    rrf_k: int = int(os.getenv("RAG_RRF_K", "60"))


def get_settings() -> Settings:
    """Return a fresh Settings instance (re-reading env if needed)."""
    load_dotenv(override=False)
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_llm_model=os.getenv("GEMINI_LLM_MODEL", "gemini-3.5-flash-lite"),
        gemini_embedding_model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        sgg_base_url=os.getenv("SGG_BASE_URL", "https://sgg.gouv.bj/doc/"),
    )


def normalize_doc_type(type_doc: str) -> str:
    """Normalize document type (lowercase, singular)."""
    cleaned = type_doc.strip().lower()
    return DOC_TYPE_ALIASES.get(cleaned, cleaned)
