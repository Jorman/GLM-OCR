import os
import sys
import json
import tempfile
from enum import Enum
from pathlib import Path
from typing import Optional

class PageStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNING = "completed_with_warning"
    ERROR = "error"

# Paths
if getattr(sys, 'frozen', False):
    # Se impacchettato con PyInstaller, i file statici risiedono in sys._MEIPASS
    BASE_DIR = Path(sys._MEIPASS)
    # La directory dell'eseguibile reale (dove si trova .exe)
    EXE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    EXE_DIR = BASE_DIR

# Usa la cartella temporanea di sistema (es. C:\Users\<user>\AppData\Local\Temp\Baidu-Unlimited-OCR)
SYSTEM_TEMP_ROOT = Path(tempfile.gettempdir())
TEMP_DIR = Path(os.getenv("OCR_TEMP_DIR", os.getenv("GLM_OCR_TEMP_DIR", SYSTEM_TEMP_ROOT / "Baidu-Unlimited-OCR")))
TEMP_DIR.mkdir(parents=True, exist_ok=True)
STORAGE_DIR = TEMP_DIR

# File di configurazione persistente su disco
APPDATA_DIR = Path(os.getenv("APPDATA", str(EXE_DIR))) / "Baidu-Unlimited-OCR"
legacy_dir = Path(os.getenv("APPDATA", str(EXE_DIR))) / "GLM-OCR"
if not APPDATA_DIR.exists() and legacy_dir.exists():
    APPDATA_DIR = legacy_dir
APPDATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = APPDATA_DIR / "config.json"

def get_masked_api_key(key: Optional[str]) -> str:
    """Restituisce una versione mascherata e sicura della chiave API (es. dl-***a1b2)."""
    if not key:
        return ""
    key = key.strip()
    if len(key) <= 8:
        return "***"
    return f"{key[:3]}***{key[-4:]}"

def _read_env_datalab_key() -> str:
    """Legge in modo sicuro DATALAB_API_KEY da .env se presente."""
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("DATALAB_API_KEY=") or line.startswith("DATALAB_API_KEY ="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""

DEFAULT_CONFIG = {
    "ollama_base_url": "http://localhost:11434",
    "default_model": "frob/unlimited-ocr:latest",
    "default_engine": "baidu",
    "datalab_api_key": _read_env_datalab_key(),
    "default_dpi": 200,
    "temperature": 0.0
}

def load_user_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                cfg = {**DEFAULT_CONFIG, **data}
                # Se la configurazione ha il vecchio modello GLM, migra a Baidu
                if "glm-ocr" in cfg.get("default_model", "").lower():
                    cfg["default_model"] = "frob/unlimited-ocr:latest"
                if not cfg.get("datalab_api_key"):
                    cfg["datalab_api_key"] = _read_env_datalab_key()
                if not cfg.get("default_engine"):
                    cfg["default_engine"] = "baidu"
                return cfg
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def save_user_config(new_config: dict) -> bool:
    try:
        current = load_user_config()
        current.update(new_config)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False

# Caricamento configurazioni iniziali
_cfg = load_user_config()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", _cfg.get("ollama_base_url", "http://localhost:11434"))
DEFAULT_MODEL = os.getenv("OCR_MODEL", _cfg.get("default_model", "frob/unlimited-ocr:latest"))
DEFAULT_ENGINE = os.getenv("OCR_ENGINE", _cfg.get("default_engine", "baidu"))
DATALAB_API_KEY = os.getenv("DATALAB_API_KEY", _cfg.get("datalab_api_key", ""))
DEFAULT_DPI = int(os.getenv("PDF_DPI", str(_cfg.get("default_dpi", 200))))
DEFAULT_TEMPERATURE = float(_cfg.get("temperature", 0.0))
MAX_UPLOAD_SIZE_MB = 100

# OCR Task Prompts per Baidu Unlimited-OCR
PROMPT_PRESETS = {
    "text": {
        "label": "Document Parsing Generale",
        "prompt": "<image>document parsing."
    },
    "table": {
        "label": "Riconoscimento Tabelle Strutturate",
        "prompt": "<image>document parsing."
    },
    "formula": {
        "label": "Riconoscimento Formule Matematiche",
        "prompt": "<image>document parsing."
    },
    "custom": {
        "label": "Prompt Personalizzato",
        "prompt": ""
    }
}

# Inference Defaults (verified for GLM-OCR on Ollama)
DEFAULT_OPTIONS = {
    "temperature": 0.0,
    "repeat_penalty": 1.0,
    "num_ctx": 8192,
    "num_predict": 4096,
    "stop": ["<|endoftext|>", "<|user|>", "<|observation|>"]
}
