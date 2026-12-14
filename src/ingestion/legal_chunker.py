"""Legal-aware hierarchical document chunking with page and article metadata."""

from dataclasses import dataclass, asdict
import re
from typing import List


PAGE_MARKER_RE = re.compile(r"---\s*PAGE\s+(\d+)\s*---", re.IGNORECASE)
ARTICLE_HEADER_RE = re.compile(
    r"^(?:[«\"]\s*)?(Article\s+(?:premier|unique|\d+(?:er)?(?:\s*[-–]\s*\d+|\s+(?:bis|ter|quater))?))\b\s*:?",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class DocumentChunk:
    """A single semantic chunk with full traceability metadata."""

    chunk_id: str
    doc_id: str
    type_doc: str
    numero_doc: str
    article: str
    page_start: int
    page_end: int
    source_url: str
    text: str

    def to_metadata(self) -> dict:
        data = asdict(self)
        data.pop("text", None)
        return data


def _extract_page_spans(raw_text: str) -> tuple[str, list[tuple[int, int, int]]]:
    """Strip page markers and return (clean_text, [(char_start, char_end, page_num), ...])."""
    matches = list(PAGE_MARKER_RE.finditer(raw_text))
    if not matches:
        return raw_text.strip(), [(0, len(raw_text.strip()), 1)]

    clean_parts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    cursor = 0

    for i, match in enumerate(matches):
        page_num = int(match.group(1))
        content_start = match.end()
        content_end = matches[i + 1].start() if i + 1 < len(matches) else len(raw_text)
        page_content = raw_text[content_start:content_end].strip()
        if not page_content:
            continue
        if clean_parts:
            clean_parts.append("\n\n")
            cursor += 2
        start_idx = cursor
        clean_parts.append(page_content)
        cursor += len(page_content)
        spans.append((start_idx, cursor, page_num))

    return "".join(clean_parts), spans


def _pages_for_range(start: int, end: int, spans: list[tuple[int, int, int]]) -> tuple[int, int]:
    """Return (page_start, page_end) overlapping [start, end]."""
    overlapping = [p for s, e, p in spans if e > start and s < end]
    if not overlapping:
        return (spans[0][2], spans[0][2]) if spans else (1, 1)
    return min(overlapping), max(overlapping)


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split oversized sections cleanly on paragraph/sentence boundaries with overlap."""
    if len(text) <= max_chars:
        return [text.strip()]

    chunks: list[str] = []
    start = 0
    text_len = len(text)

    while start < text_len:
        end = min(start + max_chars, text_len)
        if end < text_len:
            # Prefer breaking at newline or sentence end
            split_pos = max(text.rfind("\n\n", start, end), text.rfind(". ", start, end))
            if split_pos > start + int(max_chars * 0.4):
                end = split_pos + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= text_len:
            break
        start = max(end - overlap, start + 1)

    return chunks


def chunk_legal_document(
    raw_text: str,
    doc_id: str,
    type_doc: str,
    numero_doc: str,
    source_url: str,
    max_chars: int = 1000,
    overlap: int = 150,
) -> List[DocumentChunk]:
    """Chunk a legal/financial document by Articles & Préambule while preserving page metadata."""
    clean_text, page_spans = _extract_page_spans(raw_text)
    if not clean_text:
        return []

    article_matches = list(ARTICLE_HEADER_RE.finditer(clean_text))
    sections: list[tuple[str, int, int]] = []

    if article_matches:
        if article_matches[0].start() > 0:
            sections.append(("Préambule / En-tête", 0, article_matches[0].start()))
        for idx, match in enumerate(article_matches):
            sec_start = match.start()
            sec_end = article_matches[idx + 1].start() if idx + 1 < len(article_matches) else len(clean_text)
            label = re.sub(r"\s+", " ", match.group(1)).strip()
            sections.append((label, sec_start, sec_end))
    else:
        sections.append(("Corps du document", 0, len(clean_text)))

    chunks: list[DocumentChunk] = []
    chunk_counter = 0

    for label, sec_start, sec_end in sections:
        section_text = clean_text[sec_start:sec_end].strip()
        if not section_text:
            continue

        page_start, page_end = _pages_for_range(sec_start, sec_end, page_spans)
        sub_texts = _split_long_text(section_text, max_chars=max_chars, overlap=overlap)

        for sub_idx, sub_text in enumerate(sub_texts, start=1):
            chunk_counter += 1
            part_label = label if len(sub_texts) == 1 else f"{label} (partie {sub_idx}/{len(sub_texts)})"
            contextual_text = f"[{type_doc.upper()} {numero_doc} | {part_label} | p.{page_start}]\n{sub_text}"
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{doc_id}::chunk_{chunk_counter:04d}",
                    doc_id=doc_id,
                    type_doc=type_doc,
                    numero_doc=numero_doc,
                    article=part_label,
                    page_start=page_start,
                    page_end=page_end,
                    source_url=source_url,
                    text=contextual_text,
                )
            )

    return chunks
