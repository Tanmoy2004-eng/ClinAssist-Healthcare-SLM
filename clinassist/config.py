import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
STATIC_DIR = ROOT / "static"
STATE_DIR = Path(os.environ.get("CLINASSIST_STATE", ROOT / "state"))
USER_DICT_PATH = STATE_DIR / "dictionary_user.json"
DB_PATH = STATE_DIR / "clinassist.sqlite"
OCR_MODEL_DIR = Path(os.environ.get("CLINASSIST_OCR_MODELS", ROOT / "models" / "onnxtr"))   # OnnxTR model files (scripts/fetch_ocr_models.py)

CONF_THRESHOLD = 0.90
QUEUE_ENABLED = os.environ.get("CLINASSIST_QUEUE", "0") == "1"   # review queue (needs passphrase)
LLM_ENABLED = os.environ.get("CLINASSIST_LLM", "0") == "1"       # optional local polish
OLLAMA_URL = os.environ.get("CLINASSIST_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("CLINASSIST_OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")
PASSPHRASE = os.environ.get("CLINASSIST_PASSPHRASE")
REQUIRE_LOGIN_FOR_EXPLAIN = os.environ.get("CLINASSIST_REQUIRE_LOGIN", "0") == "1"
NER_ENABLED = os.environ.get("CLINASSIST_NER", "0") == "1"       # optional spaCy PERSON masking
