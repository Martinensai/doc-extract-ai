"""Document downloader for official Benin legal texts (sgg.gouv.bj) and custom URLs."""

from pathlib import Path
from typing import Optional
import logging
import requests

from src.config import RAW_DIR, VALID_DOC_TYPES, get_settings, normalize_doc_type

logger = logging.getLogger(__name__)


class DocumentDownloadError(RuntimeError):
    """Raised when a document cannot be downloaded or is not a valid PDF."""


def build_sgg_url(type_doc: str, numero: str) -> str:
    """Build the official SGG Benin download URL for a document."""
    norm_type = normalize_doc_type(type_doc)
    if norm_type not in VALID_DOC_TYPES:
        raise ValueError(
            f"Type de document invalide '{type_doc}'. Valeurs attendues: {', '.join(VALID_DOC_TYPES)}"
        )
    base_url = get_settings().sgg_base_url.rstrip("/")
    return f"{base_url}/{norm_type}-{numero.strip()}/download"


def download_document(
    type_doc: str,
    numero: str,
    custom_url: Optional[str] = None,
    force: bool = False,
    timeout: int = 30,
) -> tuple[Path, str, bool]:
    """Ensure a PDF document exists locally; download it if missing.

    Returns:
        (pdf_path, source_url, was_downloaded)
    """
    norm_type = normalize_doc_type(type_doc)
    clean_num = numero.strip()
    source_url = custom_url.strip() if custom_url else build_sgg_url(norm_type, clean_num)

    target_dir = RAW_DIR / norm_type
    target_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = target_dir / f"{clean_num}.pdf"

    if pdf_path.exists() and pdf_path.stat().st_size > 0 and not force:
        logger.info("Document déjà présent en local : %s", pdf_path)
        return pdf_path, source_url, False

    logger.info("Téléchargement du document depuis %s ...", source_url)
    try:
        response = requests.get(
            source_url,
            stream=True,
            timeout=timeout,
            headers={"User-Agent": "DocuExtractAI/2.0 (Legal-RAG)"},
        )
    except requests.RequestException as exc:
        raise DocumentDownloadError(
            f"Échec de connexion lors du téléchargement ({source_url}): {exc}"
        ) from exc

    if response.status_code != 200:
        raise DocumentDownloadError(
            f"Document introuvable ou inaccessible (HTTP {response.status_code}) sur {source_url}"
        )

    content = response.content
    if not content or (not content[:5].startswith(b"%PDF") and "pdf" not in response.headers.get("Content-Type", "").lower()):
        raise DocumentDownloadError(
            f"Le fichier retourné par {source_url} n'est pas un PDF valide."
        )

    tmp_path = pdf_path.with_suffix(".pdf.tmp")
    tmp_path.write_bytes(content)
    tmp_path.replace(pdf_path)

    logger.info("Document téléchargé avec succès : %s (%d octets)", pdf_path, len(content))
    return pdf_path, source_url, True
