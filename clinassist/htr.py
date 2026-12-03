"""Offline English handwriting recognition (TrOCR). Output is an UNVERIFIED transcription - the UI forces a human check.

Line finding is the fragile part of handwriting OCR, so it is done carefully here:
  * ruled-paper lines / table borders are erased first (otherwise a whole page looks like one giant text line),
  * the page is de-skewed,
  * text lines are found as valleys in a smoothed ink profile (works when ascenders/descenders touch),
  * every crop is padded with white so the model sees margins, as in its training data.
"""
from functools import lru_cache

from .config import ROOT

MODEL = ROOT / "models" / "trocr-base-handwritten"
MAX_LINES = 60


@lru_cache(maxsize=1)
def load():
    if not MODEL.is_dir():
        raise RuntimeError("Handwriting model missing. Run py scripts/fetch_handwriting.py online once, then restart.")
    import torch
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel
    p = TrOCRProcessor.from_pretrained(str(MODEL), local_files_only=True)
    m = VisionEncoderDecoderModel.from_pretrained(str(MODEL), local_files_only=True).eval()
    return torch, p, m


def _ink_mask(gray):
    import cv2
    import numpy as np
    bs = max(31, (min(gray.shape) // 15) | 1)
    mask = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, bs, 15)
    # erase long horizontal ruling and long vertical borders; handwriting strokes are much shorter
    h = max(40, gray.shape[1] // 6)
    for kern, axis in ((cv2.getStructuringElement(cv2.MORPH_RECT, (h, 1)), "h"), (cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, gray.shape[0] // 6))), "v")):
        lines = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kern)
        lines = cv2.dilate(lines, np.ones((3, 3) if axis == "h" else (3, 3), np.uint8))
        mask = cv2.bitwise_and(mask, cv2.bitwise_not(lines))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))       # drop speckle
    return mask


def _deskew(img):
    from . import ocr
    return ocr.deskew(img)


def _smooth(v, k):
    import numpy as np
    k = max(3, k | 1)
    return np.convolve(v, np.ones(k) / k, mode="same")


def lines(img):
    """Return a list of PIL crops, one per handwritten text line, top to bottom."""
    import numpy as np
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((2400, 2400))
    img = _deskew(img)
    gray = np.array(ImageOps.autocontrast(img.convert("L")))
    mask = _ink_mask(gray)
    H, W = mask.shape
    prof = _smooth(np.count_nonzero(mask, axis=1).astype("float64"), max(5, H // 90))
    if prof.max() <= 0:
        return []
    peak = np.percentile(prof[prof > 0], 90)
    on = prof > max(2.0, 0.12 * peak, W * 0.003)          # rows that are inside a text line (valleys fall below this)
    rows = np.flatnonzero(on)
    if not len(rows):
        return []
    groups = np.split(rows, np.where(np.diff(rows) > max(2, H // 400))[0] + 1)
    heights = np.array([len(g) for g in groups])
    med = float(np.median(heights)) if len(heights) else 0
    crops = []
    for g in groups:
        if len(g) < max(6, 0.35 * med):                  # specks, stray marks, ruled-line remnants
            continue
        a, b = max(0, int(g[0]) - 6), min(H, int(g[-1]) + 7)
        cols = np.flatnonzero(mask[a:b].sum(axis=0) > 0)
        if len(cols) < 12:
            continue
        x0, x1 = max(0, int(cols[0]) - 10), min(W, int(cols[-1]) + 11)
        crop = img.crop((x0, a, x1, b))
        pad = max(8, crop.height // 4)
        canvas = Image.new("RGB", (crop.width + 2 * pad, crop.height + 2 * pad), (255, 255, 255))
        canvas.paste(crop, (pad, pad))
        crops.append(canvas)
    return crops[:MAX_LINES]


def recognize(img):
    crops = lines(img)
    if not crops:
        return ""
    torch, p, m = load()
    out = []
    for i in range(0, len(crops), 4):                    # small batches: faster than one by one, still light on RAM
        batch = crops[i:i + 4]
        pixels = p(images=batch, return_tensors="pt").pixel_values
        with torch.inference_mode():
            ids = m.generate(pixels, max_new_tokens=128, num_beams=4)
        out.extend(t.strip() for t in p.batch_decode(ids, skip_special_tokens=True))
    return "\n".join(t for t in out if t)
