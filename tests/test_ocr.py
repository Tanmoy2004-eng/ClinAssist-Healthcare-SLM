"""Scanned PDFs / prescription photos are read with offline OCR (multi-engine, best reading kept)."""
import io
import pytest
from fastapi.testclient import TestClient

pytest.importorskip("PIL")
pytest.importorskip("pypdfium2")
from PIL import Image, ImageDraw, ImageFont

from clinassist import ocr
from clinassist.api import app

pytestmark = pytest.mark.skipif(not ocr.available(), reason="no offline OCR engine installed")
LINE = "Tab Paracetol 500 mg BD for 5 days"


def _font(n=34):
    try:
        return ImageFont.load_default(size=n)
    except TypeError:
        return ImageFont.load_default()


def _scan(fmt, w=1240, h=400, size=34, text=LINE):
    img = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(img).text((60, 60), text, fill="black", font=_font(size))
    b = io.BytesIO(); img.save(b, fmt); return b.getvalue()


@pytest.mark.parametrize("name,fmt", [("rx.pdf", "PDF"), ("rx.png", "PNG"), ("rx.jpg", "JPEG")])
def test_scanned_files_are_read(name, fmt):
    r = TestClient(app).post("/api/explain-file", files={"file": (name, _scan(fmt))})
    assert r.status_code == 200, r.text
    assert "twice a day" in r.json()["results"][0]["simple_english"]


@pytest.mark.parametrize("w,h,size", [(1240, 400, 34), (700, 200, 22), (2400, 700, 60)])
def test_words_keep_their_spaces_at_any_scale(w, h, size):
    """Regression: the old RapidOCR-only reader returned 'TabParacetol500mgBDfor5days' at some sizes."""
    if size < 30 and "tesseract" not in ocr.active_engines():
        pytest.skip("very small text is only read reliably when Tesseract is installed (see README)")
    for fmt, name in (("PNG", "a.png"), ("PDF", "a.pdf")):
        pages, source, engine = __import__("clinassist.preprocess", fromlist=["x"]).read_pages_ex(name, _scan(fmt, w, h, size), "printed")
        assert source == "ocr" and engine in ("tesseract", "onnxtr", "rapidocr")
        assert " ".join(pages[0].lower().split()) == LINE.lower(), (fmt, pages[0])


def test_extract_file_is_page_wise_and_names_engine():
    imgs = [Image.new("RGB", (900, 300), "white") for _ in range(2)]
    for im, t in zip(imgs, (LINE, "Syp Zedex 5 ml TDS for 3 days")):
        ImageDraw.Draw(im).text((40, 60), t, fill="black", font=_font())
    b = io.BytesIO(); imgs[0].save(b, "PDF", save_all=True, append_images=imgs[1:])
    r = TestClient(app).post("/api/extract-file", files={"file": ("rx.pdf", b.getvalue())})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["source"] == "ocr" and [p["page"] for p in j["pages"]] == [1, 2] and j["engine"]


def test_skewed_photo_is_straightened():
    img = Image.new("RGB", (1300, 500), "white"); d = ImageDraw.Draw(img)
    for i in range(4):
        d.text((60, 60 + i * 100), LINE, fill="black", font=_font(40))
    tilted = img.rotate(4, expand=True, fillcolor="white")
    assert abs(abs(ocr.skew_angle(tilted)) - 4) <= 1.0
    assert ocr.skew_angle(img) == 0.0


def test_quality_prefers_spaced_text_and_ignores_noise_lines():
    assert ocr.quality(LINE) > ocr.quality("TabParacetol500mgBDfor5days")
    assert ocr._clean("- -\n" + LINE + "\n. a") == LINE


def test_transparent_png_is_not_read_as_black():
    img = Image.new("RGBA", (1240, 400), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((60, 60), LINE, fill=(0, 0, 0, 255), font=_font())
    b = io.BytesIO(); img.save(b, "PNG")
    assert LINE.lower() in " ".join(ocr.ocr_image(b.getvalue()).lower().split())
