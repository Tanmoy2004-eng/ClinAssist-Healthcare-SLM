"""RUN ONCE ON AN INTERNET-CONNECTED MACHINE, before moving to the air-gapped computer.
Downloads the OnnxTR text-detection and text-recognition models (about 35 MB) into models/onnxtr/.
The app itself never downloads anything (netguard blocks it); it only reads these local files.

Also prints what to install for Tesseract (optional second engine - the app uses whichever engines are present).
"""
import os
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parents[1]
dest = root / "models" / "onnxtr"
dest.mkdir(parents=True, exist_ok=True)
os.environ["ONNXTR_CACHE_DIR"] = str(dest)

try:
    from onnxtr.models import ocr_predictor
except ImportError:
    sys.exit("onnxtr is not installed. Run:  pip install \"onnxtr[cpu]\"   and try again.")

print("Downloading OCR models into", dest)
ocr_predictor(det_arch="db_mobilenet_v3_large", reco_arch="crnn_mobilenet_v3_large")
files = sorted(p.name for p in (dest / "models").glob("*.onnx"))
print("Done:", ", ".join(files))
print("""
Optional - Tesseract as a second engine (the app picks the better reading per page):
  Windows : install from https://github.com/UB-Mannheim/tesseract/wiki  (tick English), then  pip install pytesseract
  Linux   : sudo apt install tesseract-ocr                                 , then  pip install pytesseract
  Offline : copy the installer / .deb to the target machine together with your wheels folder.
""")
