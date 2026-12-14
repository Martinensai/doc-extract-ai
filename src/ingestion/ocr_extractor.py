"""Smart PDF text extractor: PyMuPDF native text first, OpenCV + Tesseract OCR fallback."""

from pathlib import Path
import logging
from typing import Optional

import pymupdf as fitz

from src.config import EXTRACTED_DIR, normalize_doc_type

logger = logging.getLogger(__name__)

MIN_NATIVE_CHARS_PER_PAGE = 50


def _ocr_page_image(page: fitz.Page, dpi: int = 300) -> str:
    """Render a PDF page to an image, preprocess with OpenCV if available, and run Tesseract OCR."""
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        logger.warning("pytesseract ou Pillow non installé : OCR ignoré pour la page.")
        return ""

    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

    try:
        import cv2
        import numpy as np

        img_np = np.array(img)
        gray = cv2.cvtColor(img_np, cv2.COLOR_RGB2GRAY)
        denoised = cv2.fastNlMeansDenoising(gray, h=10)
        _, thresh = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        processed_img = Image.fromarray(thresh)
    except ImportError:
        processed_img = img

    try:
        return pytesseract.image_to_string(processed_img, lang="fra")
    except pytesseract.TesseractNotFoundError:
        logger.warning("Binaire Tesseract introuvable sur le système : OCR ignoré.")
        return ""
    except Exception as exc:
        logger.warning("Erreur Tesseract OCR (%s), nouvelle tentative sans langue 'fra'...", exc)
        try:
            return pytesseract.image_to_string(processed_img)
        except Exception as inner_exc:
            logger.error("Échec OCR complet sur la page : %s", inner_exc)
            return ""


def extract_text_from_pdf(
    pdf_path: Path,
    type_doc: str,
    numero: str,
    force_ocr: bool = False,
    output_txt_path: Optional[Path] = None,
) -> tuple[str, Path, dict]:
    """Extract page-annotated text from a PDF, using cached .txt if already extracted.

    Returns:
        (full_text, txt_path, stats)
    """
    norm_type = normalize_doc_type(type_doc)
    clean_num = numero.strip()
    txt_path = output_txt_path or (EXTRACTED_DIR / norm_type / f"{clean_num}.txt")
    txt_path.parent.mkdir(parents=True, exist_ok=True)

    if txt_path.exists() and txt_path.stat().st_size > 0 and not force_ocr:
        cached_text = txt_path.read_text(encoding="utf-8", errors="replace")
        if cached_text.strip():
            logger.info("Texte extrait déjà en cache : %s", txt_path)
            return cached_text, txt_path, {"source": "cache", "pages": cached_text.count("--- PAGE ")}

    if not pdf_path.exists():
        raise FileNotFoundError(f"Fichier PDF introuvable : {pdf_path}")

    doc = fitz.open(pdf_path)
    pages_output: list[str] = []
    native_pages = 0
    ocr_pages = 0

    try:
        for idx, page in enumerate(doc, start=1):
            native_text = page.get_text("text").strip()
            if len(native_text) >= MIN_NATIVE_CHARS_PER_PAGE and not force_ocr:
                page_text = native_text
                native_pages += 1
            else:
                ocr_text = _ocr_page_image(page).strip()
                page_text = ocr_text if len(ocr_text) > len(native_text) else native_text
                ocr_pages += 1

            pages_output.append(f"--- PAGE {idx} ---\n\n{page_text}")
    finally:
        doc.close()

    full_text = "\n\n".join(pages_output).strip()
    if not full_text:
        raise RuntimeError(
            f"Aucun texte n'a pu être extrait de {pdf_path}. "
            "Si le PDF est scanné, vérifiez que Tesseract OCR est installé."
        )

    txt_path.write_text(full_text, encoding="utf-8")
    stats = {
        "source": "extracted",
        "pages": len(pages_output),
        "native_pages": native_pages,
        "ocr_pages": ocr_pages,
    }
    logger.info("Extraction terminée (%s) : %s", stats, txt_path)
    return full_text, txt_path, stats
