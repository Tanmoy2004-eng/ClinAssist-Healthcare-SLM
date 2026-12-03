"""OCR benchmark on SYNTHETIC prescription lines (invented drug names, no patient data).
Renders lines in several fonts / sizes / degradations and reports character error rate per engine.
Usage: python eval/ocr_bench.py [n_lines]
"""
import io, json, pathlib, random, sys, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
random.seed(3)

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/google-fonts/ofl"]


def find_fonts():
    names = ["DejaVuSans.ttf", "LiberationSerif-Regular.ttf", "LiberationMono-Regular.ttf", "LiberationSans-Regular.ttf"]
    out = []
    for d in FONT_DIRS:
        for n in names:
            p = pathlib.Path(d) / n
            if p.exists():
                out.append(str(p))
    return out


def lines(n):
    rows = [json.loads(l) for l in (ROOT / "data" / "synthetic_cases.jsonl").read_text("utf-8").splitlines() if l.strip()]
    texts = [r["input"] for r in rows]
    random.shuffle(texts)
    return texts[:n]


def render(text, font_path, size, noise=0, rot=0.0, blur=0.0, jpeg=False, handwriting=False, shadow=False):
    f = ImageFont.truetype(font_path, size)
    w = int(size * 0.62 * len(text)) + 120
    img = Image.new("L", (w, size * 3), 255)
    d = ImageDraw.Draw(img)
    if handwriting:                                  # crude proxy: jittered baseline/size per character
        x = 50
        for ch in text:
            dy = random.randint(-size // 8, size // 8)
            d.text((x, size + dy), ch, fill=random.randint(20, 90), font=f)
            x += d.textlength(ch, font=f) + random.randint(-1, 3)
    else:
        d.text((50, size), text, fill=0, font=f)
    if rot:
        img = img.rotate(rot, expand=True, fillcolor=255, resample=Image.BICUBIC)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    a = np.array(img).astype(np.int16)
    if shadow:                                       # uneven phone-camera lighting: dark on the left, bright on the right
        a = (a * np.linspace(0.45, 1.0, a.shape[1])[None, :]).astype(np.int16)
    if noise:
        a = a + np.random.normal(0, noise, a.shape)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGB")
    if jpeg:
        b = io.BytesIO(); img.save(b, "JPEG", quality=40); img = Image.open(io.BytesIO(b.getvalue())).convert("RGB")
    return img


def cer(ref, hyp):
    import difflib
    ref, hyp = " ".join(ref.split()).lower(), " ".join(hyp.split()).lower()
    if not ref:
        return 0.0
    # Levenshtein
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        cur = [i]
        for j, hc in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / len(ref)


CONDITIONS = {
    "clean_30px": dict(size=30),
    "small_20px": dict(size=20),
    "large_60px": dict(size=60),
    "noisy_jpeg": dict(size=30, noise=18, jpeg=True),
    "rotated_2deg": dict(size=30, rot=2.0, noise=6),
    "blurry": dict(size=30, blur=1.2, noise=8),
    "shadow_photo": dict(size=30, shadow=True, noise=10, jpeg=True, rot=1.5),
    "hand_proxy": dict(size=38, handwriting=True, noise=5),
}


def run(engines, n=14):
    fonts = find_fonts()
    texts = lines(n)
    table = {e: {} for e in engines}
    exact = {e: {} for e in engines}
    secs = {e: 0.0 for e in engines}
    for cname, kw in CONDITIONS.items():
        imgs = [(t, render(t, fonts[i % len(fonts)], **kw)) for i, t in enumerate(texts)]
        for ename, fn in engines.items():
            errs, ok = [], 0
            t0 = time.time()
            for t, im in imgs:
                try:
                    h = fn(im)
                except Exception as e:
                    h = ""
                errs.append(cer(t, h)); ok += (" ".join(h.split()).lower() == " ".join(t.split()).lower())
            secs[ename] += time.time() - t0
            table[ename][cname] = sum(errs) / len(errs); exact[ename][cname] = ok / len(imgs)
    return table, exact, secs


if __name__ == "__main__":
    from clinassist import ocr
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 14
    engines = ocr.benchmark_engines()
    table, exact, secs = run(engines, n)
    names = list(CONDITIONS)
    print(f"{'engine':<22}" + "".join(f"{c:>14}" for c in names) + f"{'mean CER':>10}{'exact%':>8}{'sec':>7}")
    for e in engines:
        mc = sum(table[e].values()) / len(names); ex = sum(exact[e].values()) / len(names)
        print(f"{e:<22}" + "".join(f"{table[e][c]*100:>13.1f}%" for c in names) + f"{mc*100:>9.1f}%{ex*100:>7.0f}%{secs[e]:>7.0f}")
