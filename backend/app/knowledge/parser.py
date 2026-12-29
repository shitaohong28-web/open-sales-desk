from pathlib import Path

from .extractor import extract_docx, extract_pdf, extract_txt, extract_xlsx


class KnowledgeParseError(ValueError):
    """Raised when an uploaded knowledge document cannot be parsed."""


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx"}


def parse_document(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise KnowledgeParseError("Supported file types: PDF, DOCX, TXT, XLSX.")
    try:
        if suffix == ".pdf":
            content = extract_pdf(data)
        elif suffix == ".docx":
            content = extract_docx(data)
        elif suffix == ".xlsx":
            content = extract_xlsx(data)
        else:
            content = extract_txt(data)
    except Exception as exc:
        raise KnowledgeParseError(f"Unable to parse {suffix[1:].upper()} document.") from exc
    if not content.strip():
        raise KnowledgeParseError("No readable text was found in the document.")
    return content.strip()
