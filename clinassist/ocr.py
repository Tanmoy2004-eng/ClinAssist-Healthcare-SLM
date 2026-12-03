"""OCR for scanned PDFs and prescription photos - fully offline.

Why this module looks the way it does
-------------------------------------
No single OCR engine is best on every document, and the previous single-engine version (RapidOCR only) had a known
failure: it silently drops the spaces between words ("TabParacetol500mgBDfor5days"), which then breaks the parser.
So every engine that is installed reads the page, and the reading that scores best on *prescription-shaped text*
(known abbreviations, doses, plain words; penalty for glued / garbled tokens) is kept.

Engines (all optional, all offline):
  tesseract  - pip: pytesseract  + the Tesseract program (and its English data) installed on the machine
  onnxtr     - pip: onnxtr[cpu]  (docTR models on onnxruntime, no torch). Models: run scripts/fetch_ocr_models.py once
  rapidocr   - pip: rapidocr-onnxruntime (models bundled in the wheel; zero setup, weakest on word spacing)
Set CLINASSIST_OCR=tesseract|onnxtr|rapidocr to force one engine; default "auto".
Pages of a PDF are rendered with pypdfium2 (pure pip wheel, no poppler needed).
Handwriting is a separate mode (htr.py); this module is for printed / typed text.
"""
import io
import os
import re
import shutil
import threading

from . import config

MAX_PAGES = 15
TARGET_SIDE = 2000          # PDF pages are rendered so that the long side is about this many pixels
MIN_SIDE, MAX_SIDE = 1400, 2600
ORDER = ("tesseract", "onnxtr", "rapidocr")      # preference when two readings score the same
_lock = threading.Lock()
_engines = {}               # name -> callable(PIL RGB image) -> text   (built lazily, cached)
_failed = {}                # name -> reason it is unavailable


# ----------------------------------------------------------------------------------------------------------------
# image preparation
# ----------------------------------------------------------------------------------------------------------------
def prepare(img):
    """EXIF-rotate, force RGB and bring the long side into a range every engine is comfortable with."""
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):                      # transparent PNG -> white background (not black)
        rgba = img.convert("RGBA"); bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba)
    img = img.convert("RGB")
    w, h = img.size
    m = max(w, h)
    if m > MAX_SIDE:
        k = MAX_SIDE / m
    elif m < MIN_SIDE:
        k = min(3.0, MIN_SIDE / m)                           # small snippets: small text needs more pixels
    else:
        k = 1.0
    if abs(k - 1.0) > 0.02:
        img = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    return img


def skew_angle(img, limit=6.0, step=0.5):
    """Estimate page skew (degrees) with a projection-profile search on a small binarised copy. 0.0 if unsure."""
    import numpy as np
    from PIL import ImageOps
    g = ImageOps.autocontrast(img.convert("L"))
    g.thumbnail((700, 700))
    a = np.asarray(g)
    ink = a < max(40, min(200, int(a.mean() - 0.5 * a.std())))
    if ink.sum() < 50:
        return 0.0
    from PIL import Image
    mask = Image.fromarray((ink * 255).astype("uint8"))
    best, best_score, base_score = 0.0, -1.0, None
    n = int(limit / step)
    for i in range(-n, n + 1):
        ang = i * step
        r = np.asarray(mask.rotate(ang, resample=Image.BILINEAR, expand=True)) > 0
        prof = r.sum(axis=1).astype("float64")
        score = float(np.sum(np.diff(prof) ** 2))
        if ang == 0.0:
            base_score = score
        if score > best_score:
            best, best_score = ang, score
    if base_score is None or best_score < base_score * 1.05:   # no clear improvement -> leave the page alone
        return 0.0
    return best


def deskew(img):
    from PIL import Image
    ang = skew_angle(img)
    if abs(ang) < 0.4:
        return img
    return img.rotate(ang, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))


def flatten_background(img):
    """Divide out slow lighting changes (shadows, uneven phone-camera light). Returns a grayscale PIL image."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return img.convert("L")
    from PIL import Image
    g = np.asarray(img.convert("L"))
    k = max(25, (min(g.shape) // 12) | 1)
    bg = cv2.medianBlur(cv2.dilate(g, np.ones((7, 7), np.uint8)), k)
    out = cv2.divide(g, bg, scale=255)
    return Image.fromarray(out)


# ----------------------------------------------------------------------------------------------------------------
# engines
# ----------------------------------------------------------------------------------------------------------------
def _tesseract():
    import pytesseract
    cmd = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd:
        for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
            if os.path.exists(p):
                cmd = p
                break
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    pytesseract.get_tesseract_version()                     # raises if the program is missing
    if "eng" not in pytesseract.get_languages(config=""):
        raise RuntimeError("Tesseract has no English data (eng.traineddata)")

    def run(img):
        g = flatten_background(img)
        return pytesseract.image_to_string(g, lang="eng", config="--oem 1 --psm 6 -c preserve_interword_spaces=1")
    return run


def onnxtr_model_dir():
    """Folder holding the OnnxTR model files, or None. Looked up locally only - the app never downloads anything."""
    from pathlib import Path
    for d in (config.OCR_MODEL_DIR, Path.home() / ".cache" / "onnxtr"):
        m = d / "models"                                     # OnnxTR keeps its files in <cache>/models/
        if m.is_dir() and list(m.glob("db_mobilenet_v3_large*.onnx")) and list(m.glob("crnn_mobilenet_v3_large*.onnx")):
            return d
    return None


def _onnxtr():
    d = onnxtr_model_dir()
    if d is None:
        raise RuntimeError("OnnxTR models not found - run scripts/fetch_ocr_models.py once (online)")
    os.environ["ONNXTR_CACHE_DIR"] = str(d)
    import numpy as np
    from onnxtr.models import ocr_predictor
    pred = ocr_predictor(det_arch="db_mobilenet_v3_large", reco_arch="crnn_mobilenet_v3_large", assume_straight_pages=True)

    def run(img):
        with _lock:
            page = pred([np.asarray(img.convert("RGB"))]).pages[0]
        items = []
        for b in page.blocks:
            for ln in b.lines:
                (x0, y0), (x1, y1) = ln.geometry
                items.append(((y0 + y1) / 2, y1 - y0, x0, " ".join(w.value for w in ln.words)))
        return _join_rows(items)
    return run


def _rapid():
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    eng = RapidOCR()

    def one(img):
        with _lock:
            res, _ = eng(np.asarray(img.convert("RGB")))
        if not res:
            return ""
        items = []
        for box, txt, _s in res:
            ys = [p[1] for p in box]; xs = [p[0] for p in box]
            items.append((sum(ys) / 4, max(ys) - min(ys), min(xs), txt))
        return _join_rows(items)

    def run(img):
        # RapidOCR's word spacing depends on image size, so read a few sizes and keep the best-scoring reading.
        w, h = img.size
        best, best_q = "", None
        for f in (1.0, 0.7, 1.3):
            im = img if f == 1.0 else img.resize((max(1, int(w * f)), max(1, int(h * f))))
            t = one(im); q = quality(t)
            if best_q is None or q > best_q:
                best, best_q = t, q
        return best
    return run


def _join_rows(items):
    """items = (y_centre, height, x_left, text) fragments -> text with one row per visual line, left to right."""
    items = sorted(items, key=lambda i: (i[0], i[2]))
    rows, cur, cur_y, cur_h = [], [], None, 0
    for cy, h, x0, txt in items:
        if cur and abs(cy - cur_y) <= 0.6 * max(cur_h, h):
            cur.append((x0, txt))
        else:
            if cur:
                rows.append(" ".join(t for _, t in sorted(cur)))
            cur, cur_y, cur_h = [(x0, txt)], cy, h
    if cur:
        rows.append(" ".join(t for _, t in sorted(cur)))
    return "\n".join(rows)


_MAKERS = {"tesseract": _tesseract, "onnxtr": _onnxtr, "rapidocr": _rapid}


def engine(name):
    """Return the engine callable or None (with the reason kept in status())."""
    with _lock:
        if name in _engines:
            return _engines[name]
        if name in _failed:
            return None
    try:
        e = _MAKERS[name]()
    except Exception as ex:                                   # not installed / program or models missing
        with _lock:
            _failed[name] = f"{type(ex).__name__}: {str(ex)[:120]}"
        return None
    with _lock:
        _engines[name] = e
    return e


def _wanted():
    forced = os.environ.get("CLINASSIST_OCR", "auto").strip().lower()
    return (forced,) if forced in _MAKERS else ORDER


def active_engines():
    """Names of the engines that will read pages. Auto mode: every working one among the two strongest, plus RapidOCR
    only when nothing else works (it is the slowest and weakest on spacing)."""
    names = [n for n in _wanted() if engine(n) is not None]
    if len(_wanted()) > 1 and any(n != "rapidocr" for n in names):
        names = [n for n in names if n != "rapidocr"]
    return names


def status():
    """For the self-check / UI: which engines work and why the others do not."""
    for n in _wanted():
        engine(n)
    return {"active": active_engines(), "unavailable": dict(_failed)}


def available() -> bool:
    return bool(active_engines())


def _no_engine_error():
    why = "; ".join(f"{k}: {v}" for k, v in _failed.items())
    return RuntimeError(
        "No offline OCR engine is ready. Install ONE of: (a) pip install onnxtr[cpu] then python scripts/fetch_ocr_models.py "
        "(online, once); (b) Tesseract + pip install pytesseract; (c) pip install rapidocr-onnxruntime. Then restart the app. "
        f"[{why}]")


# ----------------------------------------------------------------------------------------------------------------
# choosing the best reading
# ----------------------------------------------------------------------------------------------------------------
_EXTRA_WORDS = set("""a an and are as at be before by daily day days do each every for from give has have if in is it
may morning night noon of on once or per take the then three times to twice two up use when while with without after
food meals meal water bed bedtime only needed required pain fever tablet tablets capsule capsules syrup drops drop
injection cream ointment eye ear nose week weeks month months hour hours dose doses stop continue avoid rest review
follow visit doctor patient name age date ward bed sex male female diagnosis discharge advice rx""".split())
_vocab = None


def _vocabulary():
    global _vocab
    if _vocab is None:
        v = set(_EXTRA_WORDS)
        try:
            from .pipeline import get_dictionary
            d = get_dictionary()
            for sec in d.alias_map.values():
                v.update(a.lower().strip(".") for a in sec)
        except Exception:
            pass
        _vocab = v
    return _vocab


_NUM = re.compile(r"\d+(?:[.,]\d+)?|½")
_DOSE = re.compile(r"(?:\d+(?:\.\d+)?|½)(?:mg|ml|mcg|g|iu|%)", re.I)
_PLAIN = re.compile(r"[A-Za-z]{2,14}")


def quality(text: str) -> float:
    """Higher = more like clean prescription text. Rewards known abbreviations/doses/words and complete reads;
    punishes glued words (the RapidOCR failure), digit-letter soup and stray symbols."""
    vocab = _vocabulary()
    score = 0.0
    for tok in text.split():
        core = tok.strip(".,;:()[]-/\\|'\"")
        low = core.lower().replace(".", "")
        if not core:
            score -= 0.5
        elif len(core) == 1 and not core.isdigit() and low != "x":     # stray single letters are usually noise
            score -= 0.5
        elif low in vocab:
            score += 2.0
        elif _NUM.fullmatch(core) or _DOSE.fullmatch(core):
            score += 1.5
        elif _PLAIN.fullmatch(core):
            score += 1.0
        else:
            score -= 1.0 + len(core) / 6.0
        if len(core) > 16:
            score -= 3.0
    return score


def read_image(img):
    """-> (text, engine_name). Reads with every active engine and keeps the best-scoring reading."""
    names = active_engines()
    if not names:
        raise _no_engine_error()
    img = deskew(prepare(img))
    best, best_name, best_q = "", names[0], None
    for n in names:
        try:
            t = _clean(engine(n)(img))
        except Exception as ex:
            with _lock:
                _failed[n] = f"runtime: {type(ex).__name__}: {str(ex)[:100]}"
            continue
        q = quality(t)
        if best_q is None or q > best_q + 1e-9:
            best, best_name, best_q = t, n, q
    return best, best_name


def get_engine():
    """Backwards-compatible: a callable PIL image -> text."""
    if not available():
        raise _no_engine_error()
    return lambda img: read_image(img)[0]


def benchmark_engines():
    """name -> callable(img) for eval/ocr_bench.py: each working engine alone (same preparation) and the combined reader."""
    out = {}
    for n in active_engines():
        e = engine(n)
        if e is not None:
            out[n] = (lambda e: lambda im: _clean(e(deskew(prepare(im)))))(e)
    if len(out) > 1:
        out["auto (best of all)"] = lambda im: read_image(im)[0]
    return out


def _is_noise(line: str) -> bool:
    """Lines of stray dashes/dots/single marks that detectors invent from paper texture or JPEG noise."""
    s = line.replace(" ", "")
    if not s:
        return False
    alnum = sum(c.isalnum() for c in s)
    return alnum < 2 or alnum / len(s) < 0.4


def _clean(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = "\n".join(l.strip() for l in text.splitlines() if not _is_noise(l))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ----------------------------------------------------------------------------------------------------------------
# public entry points used by preprocess.py
# ----------------------------------------------------------------------------------------------------------------
def _open(data: bytes):
    try:
        from PIL import Image
    except ImportError as e:
        raise RuntimeError("Pillow is not installed (pip install pillow)") from e
    try:
        im = Image.open(io.BytesIO(data)); im.load()
        return im
    except Exception as e:
        raise RuntimeError("Could not open the image file") from e


def ocr_image_ex(data: bytes, mode="printed"):
    """-> (text, engine_name)"""
    img = _open(data)
    if mode == "handwritten":
        from .htr import recognize
        return _clean(recognize(img)), "trocr"
    t, n = read_image(img)
    return t, n


def ocr_image(data: bytes, mode="printed") -> str:
    return ocr_image_ex(data, mode)[0]


def ocr_pdf_pages_ex(data: bytes, mode="printed"):
    """-> (list of page texts, engine_name)"""
    try:
        import pypdfium2 as pdfium
    except ImportError as e:
        raise RuntimeError("pypdfium2 is not installed (pip install pypdfium2) - needed to read scanned PDFs") from e
    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as e:
        raise RuntimeError("Could not open the PDF (it may be damaged or password-protected)") from e
    if len(pdf) > MAX_PAGES:
        raise RuntimeError(f"PDF exceeds {MAX_PAGES} pages; split it first.")
    if mode == "handwritten":
        from .htr import recognize
        read, used = (lambda im: _clean(recognize(im))), "trocr"
    else:
        if not available():
            raise _no_engine_error()
        read, used = None, None
    out, names = [], []
    for i in range(len(pdf)):
        w, h = pdf[i].get_size()
        scale = max(1.0, min(4.0, TARGET_SIDE / max(w, h, 1)))
        img = pdf[i].render(scale=scale).to_pil()
        if read:
            out.append(read(img))
        else:
            t, n = read_image(img); out.append(t); names.append(n)
    if not used:
        used = max(set(names), key=names.count) if names else "none"
    return out, used


def ocr_pdf_pages(data: bytes, mode="printed") -> list:
    return ocr_pdf_pages_ex(data, mode)[0]


def ocr_pdf(data: bytes) -> str:
    return "\n".join(ocr_pdf_pages(data))
