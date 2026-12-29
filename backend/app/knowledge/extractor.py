import html
import re
import zlib
from io import BytesIO
from zipfile import ZipFile


def _decode_pdf_literal(value: bytes) -> str:
    value = re.sub(
        rb"\\([0-7]{1,3})",
        lambda match: bytes([int(match.group(1), 8)]),
        value,
    )
    replacements = {
        rb"\n": b"\n", rb"\r": b"\r", rb"\t": b"\t",
        rb"\(": b"(", rb"\)": b")", rb"\\": b"\\",
    }
    for source, target in replacements.items():
        value = value.replace(source, target)
    return value.decode("latin-1", errors="ignore")


def _extract_pdf_fallback(data: bytes) -> str:
    blocks = []
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    for stream in streams:
        candidates = [stream]
        try:
            candidates.append(zlib.decompress(stream))
        except zlib.error:
            pass
        for candidate in candidates:
            literals = re.findall(rb"\(((?:\\.|[^\\)])*)\)\s*Tj", candidate)
            arrays = re.findall(rb"\[(.*?)\]\s*TJ", candidate, re.DOTALL)
            for value in literals:
                blocks.append(_decode_pdf_literal(value))
            for array in arrays:
                parts = re.findall(rb"\(((?:\\.|[^\\)])*)\)", array)
                if parts:
                    blocks.append("".join(_decode_pdf_literal(part) for part in parts))
    return "\n".join(block.strip() for block in blocks if block.strip())


def extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return _extract_pdf_fallback(data)
    reader = PdfReader(BytesIO(data))
    return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()


def extract_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError:
        with ZipFile(BytesIO(data)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="ignore")
        xml = re.sub(r"</w:p>", "\n", xml)
        xml = re.sub(r"</w:tc>", " | ", xml)
        text = re.sub(r"<[^>]+>", "", xml)
        return html.unescape(text).strip()
    document = Document(BytesIO(data))
    blocks = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            values = [cell.text.strip() for cell in row.cells]
            if any(values):
                blocks.append(" | ".join(values))
    return "\n".join(blocks).strip()


def extract_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    raise ValueError("Unable to decode text file.")


def extract_xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    blocks = []
    try:
        for sheet in workbook.worksheets:
            blocks.append(f"[Sheet: {sheet.title}]")
            for row in sheet.iter_rows(values_only=True):
                values = [str(value).strip() for value in row if value is not None]
                if values:
                    blocks.append(" | ".join(values))
    finally:
        workbook.close()
    return "\n".join(blocks).strip()
