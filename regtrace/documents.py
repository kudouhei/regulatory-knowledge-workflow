"""Extract bounded, source-located text from uploaded PDF and DOCX bytes.

This module does not interpret document instructions, execute macros, fetch
external links, or infer graph relationships. DOCX positions are paragraph/table
locations; only a rendered document could provide dependable Word page numbers.
"""

import hashlib
import io
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARACTERS = 300_000
MAX_PDF_PAGES = 200
MAX_CHUNKS = 500
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 150


class DocumentParseError(ValueError):
    """The upload cannot be safely parsed by this prototype."""


def _filename(value: str) -> str:
    basename = unicodedata.normalize("NFC", value.replace("\\", "/").split("/")[-1])
    basename = "".join(char for char in basename if not unicodedata.category(char).startswith("C"))
    basename = basename.strip().strip(".")
    if not basename:
        raise DocumentParseError("Please provide a PDF or DOCX filename.")
    extension = PurePosixPath(basename).suffix
    # Keep a readable original name, without treating it as a storage path.
    return basename[: 180 - len(extension)] + extension if len(basename) > 180 else basename


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = "".join(char for char in text if char in "\n\t" or not unicodedata.category(char).startswith("C"))
    text = re.sub(r"[^\S\n]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in text.split("\n"))).strip()


def _split(section: str, text: str) -> list[dict[str, str]]:
    """Keep page/paragraph provenance while splitting long text with overlap."""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            # Prefer a word/line boundary near the end. Character boundaries
            # remain valid for CJK and long unbroken text.
            minimum = start + CHUNK_SIZE * 3 // 4
            boundary = max(text.rfind("\n", minimum, end), text.rfind(" ", minimum, end))
            if boundary > start:
                end = boundary
        content = text[start:end].strip()
        if content:
            chunks.append({"section": section, "text": content})
        if end == len(text):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    if len(chunks) > 1:
        for index, chunk in enumerate(chunks, 1):
            chunk["section"] = f"{section}, part {index}"
    return chunks


def _pdf(data: bytes) -> tuple[list[tuple[str, str]], int, int, list[str]]:
    from pypdf import apply_configuration

    # Limits apply only to this parsing context, not other requests or readers.
    with apply_configuration(zlib_maximum_output_length=20 * 1024 * 1024,
                             lzw_maximum_output_length=20 * 1024 * 1024,
                             run_length_maximum_output_length=20 * 1024 * 1024,
                             maximum_declared_stream_length=20 * 1024 * 1024):
        return _pdf_text(data)


def _pdf_text(data: bytes) -> tuple[list[tuple[str, str]], int, int, list[str]]:
    from pypdf import PdfReader

    if not data.lstrip().startswith(b"%PDF-"):
        raise DocumentParseError("The uploaded file does not contain a valid PDF header.")
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentParseError("Password-protected PDFs are not supported. Upload an unencrypted copy.")
        pages = len(reader.pages)
        if pages > MAX_PDF_PAGES:
            raise DocumentParseError(f"This PDF exceeds the {MAX_PDF_PAGES}-page limit.")
        units = []
        empty_pages = []
        character_count = 0
        for number, page in enumerate(reader.pages, 1):
            text = _clean(page.extract_text() or "")
            character_count += len(text)
            if character_count > MAX_TEXT_CHARACTERS:
                raise DocumentParseError("The extracted document exceeds 300,000 characters.")
            if text:
                units.append((f"Page {number}", text))
            else:
                empty_pages.append(number)
    except DocumentParseError:
        raise
    except Exception:
        raise DocumentParseError("This PDF could not be read. It may be damaged or use unsupported encryption.") from None
    if not units:
        raise DocumentParseError("This PDF has no extractable text. Scanned or image-only PDFs need OCR before upload.")
    warnings = []
    if empty_pages:
        page_list = ", ".join(str(number) for number in empty_pages[:20])
        suffix = "…" if len(empty_pages) > 20 else ""
        warnings.append(f"No text was extracted from page(s) {page_list}{suffix}. Images are not processed by OCR.")
    return units, pages, len(units), warnings


def _validate_docx_archive(data: bytes) -> None:
    """Inspect the package in memory before passing it to the OOXML reader."""
    if not data.startswith(b"PK"):
        raise DocumentParseError("This is not a readable DOCX file. Encrypted and legacy .doc files are not supported.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise DocumentParseError("The file is not a Word DOCX document.")
            if len(entries) > 1000 or len(names) != len(entries):
                raise DocumentParseError("This DOCX package contains too many or duplicate entries.")
            if sum(entry.file_size for entry in entries) > 50 * 1024 * 1024:
                raise DocumentParseError("The expanded DOCX package exceeds the 50 MB limit.")
            for entry in entries:
                name = entry.filename.lower()
                if entry.flag_bits & 1:
                    raise DocumentParseError("Encrypted DOCX packages are not supported.")
                if "vbaproject" in name or name.endswith(".vba"):
                    raise DocumentParseError("Macro-enabled Word documents are not supported.")
                if entry.file_size > 1024 * 1024 and entry.file_size / max(entry.compress_size, 1) > 200:
                    raise DocumentParseError("The DOCX package has an excessive compression ratio.")
                if name.endswith((".xml", ".rels")):
                    if entry.file_size > 20 * 1024 * 1024:
                        raise DocumentParseError("A DOCX XML part exceeds the 20 MB limit.")
                    xml = archive.read(entry)
                    # Strip UTF-16/32 NUL bytes for this declaration check too.
                    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", xml.replace(b"\x00", b""), re.IGNORECASE):
                        raise DocumentParseError("DOCX files containing XML entity declarations are not supported.")
    except DocumentParseError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError, ValueError, NotImplementedError):
        raise DocumentParseError("The DOCX package could not be read. Upload an unencrypted, undamaged .docx file.") from None


def _docx(data: bytes) -> tuple[list[tuple[str, str]], None, int, list[str]]:
    from docx import Document
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph

    _validate_docx_archive(data)
    warnings = ["Word locations use body paragraphs and table rows, not rendered page numbers."]
    paragraphs = 0
    characters = 0

    def cell_text(cell, depth: int) -> str:
        nonlocal paragraphs
        parts = []
        for block in cell.iter_inner_content():
            if isinstance(block, Paragraph):
                text = _clean(block.text)
                if text:
                    paragraphs += 1
                    parts.append(text)
            elif isinstance(block, Table):
                if depth >= 3:
                    warning = "Nested tables deeper than three levels were skipped."
                    if warning not in warnings:
                        warnings.append(warning)
                    continue
                for row in block.rows:
                    cells = []
                    # Physical cells avoid expanding an untrusted gridSpan into
                    # thousands of repeated references via row.cells.
                    for cell_xml in row._tr.tc_lst:
                        child = _Cell(cell_xml, block)
                        cells.append(cell_text(child, depth + 1))
                    parts.append(" | ".join(cells))
        return _clean("\n".join(parts))

    try:
        document = Document(io.BytesIO(data))
        units = []
        paragraph_number = 0
        table_number = 0
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                paragraph_number += 1
                text = _clean(block.text)
                section = f"Paragraph {paragraph_number}"
                if text:
                    paragraphs += 1
                    units.append((section, text))
                    characters += len(text)
            elif isinstance(block, Table):
                table_number += 1
                for row_number, row in enumerate(block.rows, 1):
                    cells = []
                    for cell_xml in row._tr.tc_lst:
                        cell = _Cell(cell_xml, block)
                        cells.append(cell_text(cell, 1))
                    text = _clean(" | ".join(cells))
                    if text.strip(" |"):
                        units.append((f"Table {table_number}, row {row_number}", text))
                        characters += len(text)
                        if characters > MAX_TEXT_CHARACTERS:
                            raise DocumentParseError("The extracted document exceeds 300,000 characters.")
            if characters > MAX_TEXT_CHARACTERS:
                raise DocumentParseError("The extracted document exceeds 300,000 characters.")
    except DocumentParseError:
        raise
    except Exception:
        raise DocumentParseError("This Word document could not be parsed. Upload an undamaged .docx file.") from None
    if not units:
        raise DocumentParseError("This Word document has no extractable body text. Images require OCR before upload.")
    return units, None, paragraphs, warnings


def parse_document(filename: str, data: bytes) -> dict:
    """Return normalized text chunks and provenance without writing any files."""
    filename = _filename(filename)
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise DocumentParseError("Upload a PDF or Word .docx file. Legacy .doc files are not supported.")
    if not data:
        raise DocumentParseError("The uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise DocumentParseError("The uploaded file exceeds the 10 MB limit.")
    if extension == ".pdf":
        units, pages, paragraphs, warnings = _pdf(data)
        media_type = "application/pdf"
    else:
        units, pages, paragraphs, warnings = _docx(data)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    chunks = []
    for section, text in units:
        chunks.extend(_split(section, text))
        if len(chunks) > MAX_CHUNKS:
            raise DocumentParseError(f"This document exceeds the {MAX_CHUNKS}-passage limit. Split it into smaller files.")
    return {
        "filename": filename, "media_type": media_type,
        "sha256": hashlib.sha256(data).hexdigest(), "pages": pages,
        "paragraphs": paragraphs, "characters": sum(len(text) for _, text in units),
        "warnings": warnings, "chunks": chunks,
    }
