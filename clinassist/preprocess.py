"""Stage 1 - input readers, normalisation and line splitting."""
import io
import re
import unicodedata

HEADER_RE = re.compile(
    r"(?i)^\s*(?:patient|pt|name|age|sex|gender|dob|mrn|uhid|address|addr|phone|ph|mobile|email|ward|bed|date|"
    r"doctor|dr|consultant|diagnosis|dx|hospital|admission|doa|dod|discharge date)\b")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
BULLET_RE = re.compile(r"^\s*(?:[-*\u2022]|\(?\d{1,2}[.)])\s+")


def normalize(text: str, dic) -> str:
    t = unicodedata.normalize("NFC", text)
    t = t.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ")
    t = re.sub(r"(?<![\d/])1/2(?![\d/])", "½", t)
    t = re.sub(r"[ \t]+", " ", t)
    for rx, canon in dic.dotted:                      # B.D. / b.d / t.d.s. -> BD / TDS
        t = rx.sub(canon, t)
    return t


def _split_multi_drug(part, dic):
    """Split "Tab X ... , Tab Y ..." into one line per drug (each piece is validated on its own)."""
    if dic is None:
        return [part]
    skip = {"DROPS", "EYE_DROPS", "EAR_DROPS"}
    hits = [m for m in dic.alias_re["forms"].finditer(part) if dic.code_of("forms", m.group(1)) not in skip]
    if len(hits) < 2:
        return [part]
    cuts = [0] + [m.start() for m in hits[1:]]
    pieces = [part[a:b].strip(" ,;.") for a, b in zip(cuts, cuts[1:] + [len(part)])]
    return [x for x in pieces if x]


def split_lines(text: str, dic=None):
    lines = []
    for raw in re.split(r"[\r\n;]+", text):
        raw = BULLET_RE.sub("", raw).strip()
        if not raw:
            continue
        # split "…5 days. Tab Y …" into separate instructions
        for part in re.split(r"(?<=[.!])\s+(?=[A-Z])", raw):
            part = part.strip()
            if part:
                lines.extend(_split_multi_drug(part, dic))
    return lines


def read_pages(name: str, data: bytes, mode="printed"):
    """Return (pages, source). See read_pages_ex for the OCR engine name.
    """
    r = read_pages_ex(name, data, mode)
    return r[0], r[1]


def read_pages_ex(name: str, data: bytes, mode="printed"):
    """Return (pages, source, engine). pages = list of text, one per PDF page (1 item for txt/docx/image);
    source = "text" (real text layer) or "ocr" (scanned PDF / photo, read by offline OCR)."""
    n = name.lower()
    if n.endswith(".txt"):
        return [data.decode("utf-8", errors="replace")], "text", "none"
    if n.endswith(".docx"):
        try:
            import docx
        except ImportError as e:
            raise RuntimeError("python-docx is not installed") from e
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" ".join(c.text for c in row.cells))
        return ["\n".join(parts)], "text", "none"
    if n.endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise RuntimeError("pypdf is not installed") from e
        pages = []
        try:
            pages = [(p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages]
        except Exception:
            pass                                        # fall through to OCR
        if mode != "handwritten" and pages and all(sum(c.isalnum() for c in page) >= 5 for page in pages):   # real text layer
            return pages, "text", "none"
        from . import ocr                               # scanned PDF -> offline OCR, page by page
        pages, engine = ocr.ocr_pdf_pages_ex(data, mode)
        if not any(p.strip() for p in pages):
            raise RuntimeError("No readable text found in this PDF, even after OCR. Try a clearer, straighter scan.")
        return pages, "ocr", engine
    if n.endswith(IMAGE_EXT):
        from . import ocr
        text, engine = ocr.ocr_image_ex(data, mode)
        if not text.strip():
            raise RuntimeError("No readable text found in this image. Try a clearer, well-lit, straight photo.")
        return [text], "ocr", engine
    raise RuntimeError("Unsupported file type (use .txt, .docx, .pdf, .png, .jpg, .jpeg, .bmp, .tif or .webp)")


def read_file(name: str, data: bytes) -> str:
    return "\n".join(read_pages(name, data)[0])
