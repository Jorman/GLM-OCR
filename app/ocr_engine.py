import base64
import time
import re
import json
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List, AsyncGenerator, Tuple
import httpx
from PIL import Image, ImageStat
import numpy as np

from app.config import OLLAMA_BASE_URL, DEFAULT_MODEL, DEFAULT_OPTIONS, DEFAULT_ENGINE, DATALAB_API_KEY

def is_blank_image(image_path: Path, dark_threshold: int = 210, noise_pct_threshold: float = 0.05) -> bool:
    """
    Rileva se un'immagine è vuota o priva di contenuto (es. foglio bianco puro o
    bianco scansionato con lieve rumore di fondo, come la pagina 18).
    Un'immagine è considerata vuota se:
    1. È completamente bianca (zero pixel scuri).
    2. I pixel non bianchi sono sotto la soglia di rumore (<= 0.05%) e sono sparsi su un'ampia
       area con densità minima (rumore di scansione distribuito), escludendo contenuti
       concentrati come numeri di pagina o note brevi.
    """
    try:
        if not image_path.exists():
            return False
        with Image.open(image_path) as img:
            gray = img.convert("L")
            arr = np.array(gray)
            total_pixels = arr.size
            if total_pixels == 0:
                return True

            coords = np.argwhere(arr < dark_threshold)
            dark_count = len(coords)
            if dark_count == 0:
                return True

            dark_pct = (dark_count / total_pixels) * 100
            if dark_pct > noise_pct_threshold:
                return False

            min_y, min_x = coords.min(axis=0)
            max_y, max_x = coords.max(axis=0)
            bbox_width = max_x - min_x + 1
            bbox_height = max_y - min_y + 1
            bbox_area = bbox_width * bbox_height
            density = dark_count / bbox_area

            # Se il rumore è distribuito su un'area vasta (>40% larghezza e altezza) con densità quasi nulla (< 0.002)
            if (bbox_width > img.width * 0.4 and bbox_height > img.height * 0.4) and density < 0.002:
                return True

            return False
    except Exception:
        return False

class OcrEngine:
    def __init__(
        self,
        base_url: str = OLLAMA_BASE_URL,
        model: str = DEFAULT_MODEL,
        transport: Optional[httpx.AsyncBaseTransport] = None
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.transport = transport

    async def check_health(self, base_url: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
        """Verifica se Ollama è raggiungibile e controlla la presenza del modello specificato."""
        target_url = (base_url or self.base_url).rstrip("/")
        target_model = model or self.model
        url = f"{target_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=5.0, transport=self.transport) as client:
                res = await client.get(url)
                if res.status_code == 200:
                    data = res.json()
                    models = [m.get("name", "") for m in data.get("models", [])]
                    has_model = any(target_model in m or m in target_model for m in models)
                    return {
                        "online": True,
                        "models": models,
                        "has_requested_model": has_model,
                        "current_model": target_model,
                        "base_url": target_url
                    }
                return {
                    "online": False,
                    "error": f"Ollama ha risposto con codice di stato {res.status_code}",
                    "base_url": target_url
                }
        except Exception as e:
            return {
                "online": False,
                "error": f"Connessione a Ollama fallita: {str(e)}",
                "base_url": target_url
            }

    async def pull_model_stream(self, model: str, base_url: Optional[str] = None) -> AsyncGenerator[str, None]:
        """Esegue il pull (download) di un modello da Ollama generando aggiornamenti SSE."""
        target_url = (base_url or self.base_url).rstrip("/")
        url = f"{target_url}/api/pull"
        payload = {"name": model, "stream": True}

        try:
            async with httpx.AsyncClient(timeout=None, transport=self.transport) as client:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code != 200:
                        err_text = await response.aread()
                        yield f"data: {json.dumps({'status': 'error', 'error': f'Codice HTTP {response.status_code}: {err_text.decode()}'})}\n\n"
                        return

                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                            yield f"data: {json.dumps(data)}\n\n"
                            if data.get("status") == "success":
                                break
                        except json.JSONDecodeError:
                            continue
        except Exception as e:
            yield f"data: {json.dumps({'status': 'error', 'error': str(e)})}\n\n"

    @staticmethod
    def encode_image(image_path: Path) -> str:
        """Codifica un file immagine in base64 string."""
        with open(image_path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")

    @staticmethod
    def clean_markdown_output(text: str) -> str:
        """
        Pulisce e normalizza il risultato OCR generato da GLM-OCR:
        - Rimuove eventuali blocchi ```markdown ... ``` esterni di wrapping
        - Rimuove token speciali (<|endoftext|>, etc.)
        Conformemente ad ADR 0001, non deduplica paragrafi e non filtra frasi
        arbitrarie per non rischiare di scartare testo estratto reale.
        """
        if not text:
            return ""

        cleaned = text.strip()

        # Se il testo intero è racchiuso da ```markdown ... ``` o ``` ... ```, estrai l'interno
        if cleaned.startswith("```markdown\n") or cleaned.startswith("```\n"):
            first_nl = cleaned.find("\n")
            cleaned = cleaned[first_nl + 1:].strip()
            cleaned = re.sub(r'(\s*```\s*)+$', '', cleaned).strip()
        elif cleaned.startswith("```") and cleaned.endswith("```"):
            cleaned = cleaned.strip("`").strip()

        # Rimuove tag di layout di Baidu Unlimited-OCR (es. <|det|>text [10, 20, 30, 40]<|/det|>)
        cleaned = re.sub(r'<\|det\|>.*?<\|/det\|>', '', cleaned)

        # Rimuove token speciali
        for special_tok in ["<|endoftext|>", "<|user|>", "<|observation|>", "<|system|>", "<|im_end|>", "<|im_start|>"]:
            cleaned = cleaned.replace(special_tok, "")

        return cleaned.strip()

    @staticmethod
    def apply_loop_guard(text: str, min_block_len: int = 200) -> Tuple[str, Optional[str]]:
        """
        Guardrail sicuro contro i loop autoregressivi (conforme ad ADR 0001):
        1. Non taglia MAI prima della prima copia; taglia sempre dopo.
        2. Non considera MAI loop sequenze fatte solo di punteggiatura e spazi (es. puntini di guida '. . .', linee '---').
        3. Rileva solo:
           - Unità corta (parola >=3 caratt.) ripetuta consecutivamente 5 o più volte (es. APPROVED APPROVED...)
           - Sequenza lunga (>=200 caratteri con almeno il 40% di caratteri alfanumerici) ripetuta identica.
        Ritorna (testo_pulito, reason). Se nessun loop viene rilevato, ritorna (text, None).
        """
        if not text:
            return "", None

        # 1. Loop di singola parola consecutiva (es. APPROVED ...)
        word_loop_match = re.search(r'(\b[A-Za-z0-9_]{3,}\b)(?:\s+\1){4,}', text, re.IGNORECASE)
        if word_loop_match:
            first_word = word_loop_match.group(1)
            cut_pos = word_loop_match.start() + len(first_word)
            trimmed = text[:cut_pos].rstrip()
            return trimmed, "repetition_guard"

        # 2. Ripetizione confermata di un blocco lungo (>= 200 caratteri)
        n = len(text)
        if n >= min_block_len * 2:
            tail = text[-min_block_len:]
            alnum_count = sum(1 for c in tail if c.isalnum())
            if alnum_count >= int(min_block_len * 0.40):
                earlier_pos = text.find(tail, 0, n - min_block_len)
                if earlier_pos != -1:
                    # Estendi all'indietro per trovare esattamente dove è iniziata la ripetizione
                    p_orig = earlier_pos
                    p_repeat = n - min_block_len
                    while p_repeat > 0 and p_orig > 0 and text[p_repeat - 1] == text[p_orig - 1]:
                        p_repeat -= 1
                        p_orig -= 1
                    trimmed = text[:p_repeat].rstrip()
                    return trimmed, "repetition_guard"

        return text, None

    async def recognize_datalab_stream(
        self,
        image_path: Path,
        api_key: Optional[str] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Esegue OCR tramite Datalab Cloud Engine (SDK datalab-python-sdk).
        Zero carico locale su VRAM/GPU. Ideale per compiti pesanti o grandi volumi.
        """
        t0 = time.time()
        if not image_path.exists():
            yield {"type": "error", "error": f"File immagine non trovato: {image_path}", "duration_seconds": 0.0}
            return

        if is_blank_image(image_path):
            yield {
                "type": "done",
                "raw_output": "<!-- Pagina vuota -->",
                "markdown": "<!-- Pagina vuota -->",
                "duration_seconds": 0.01,
                "done_reason": "blank_page"
            }
            return

        key = api_key if api_key is not None else (DATALAB_API_KEY or "").strip()
        if not key:
            yield {
                "type": "error",
                "error": (
                    "Chiave Datalab API non configurata. Ottieni la tua chiave su "
                    "https://www.datalab.to/app/keys e configurala nelle Impostazioni o nel file .env."
                ),
                "duration_seconds": round(time.time() - t0, 2)
            }
            return

        try:
            from datalab_sdk import DatalabClient
            client = DatalabClient(api_key=key)
            loop = asyncio.get_running_loop()
            res = await loop.run_in_executor(None, lambda: client.convert(str(image_path)))
            elapsed = round(time.time() - t0, 2)

            md = getattr(res, "markdown", None) or str(res)
            cleaned_md = self.clean_markdown_output(md)

            yield {
                "type": "done",
                "raw_output": md,
                "markdown": cleaned_md,
                "duration_seconds": elapsed,
                "done_reason": "stop"
            }
        except Exception as e:
            yield {
                "type": "error",
                "error": f"Errore Datalab API: {str(e)}",
                "duration_seconds": round(time.time() - t0, 2)
            }

    async def recognize_image(
        self,
        image_path: Path,
        prompt: str = "<image>document parsing.",
        model: Optional[str] = None,
        custom_options: Optional[Dict[str, Any]] = None,
        engine: str = DEFAULT_ENGINE,
        datalab_api_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Esegue inferenza OCR completa (non-streaming)."""
        raw_output = ""
        duration = 0.0
        done_reason = None
        
        async for chunk in self.recognize_image_stream(
            image_path=image_path,
            prompt=prompt,
            model=model,
            custom_options=custom_options,
            engine=engine,
            datalab_api_key=datalab_api_key
        ):
            if chunk["type"] == "token":
                raw_output += chunk.get("token", "")
            elif chunk["type"] == "done":
                return {
                    "success": True,
                    "error": None,
                    "status": chunk.get("status", "completed"),
                    "warning": chunk.get("warning"),
                    "raw_output": chunk.get("raw_output", raw_output),
                    "markdown": chunk.get("markdown", ""),
                    "duration_seconds": chunk.get("duration_seconds", 0.0),
                    "done_reason": chunk.get("done_reason")
                }
            elif chunk["type"] == "error":
                if raw_output.strip():
                    cleaned = self.clean_markdown_output(raw_output)
                    return {
                        "success": True,
                        "error": None,
                        "status": "completed_with_warning",
                        "warning": chunk.get("error"),
                        "raw_output": raw_output,
                        "markdown": cleaned,
                        "duration_seconds": chunk.get("duration_seconds", 0.0),
                        "done_reason": "aborted_with_warning"
                    }
                return {
                    "success": False,
                    "error": chunk.get("error"),
                    "status": "error",
                    "raw_output": "",
                    "markdown": "",
                    "duration_seconds": chunk.get("duration_seconds", 0.0)
                }
                
        cleaned = self.clean_markdown_output(raw_output)
        return {
            "success": True,
            "error": None,
            "raw_output": raw_output,
            "markdown": cleaned,
            "duration_seconds": duration,
            "done_reason": done_reason
        }

    async def recognize_image_stream(
        self,
        image_path: Path,
        prompt: str = "<image>document parsing.",
        model: Optional[str] = None,
        custom_options: Optional[Dict[str, Any]] = None,
        engine: str = DEFAULT_ENGINE,
        datalab_api_key: Optional[str] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Esegue l'inferenza OCR instradando la richiesta al motore selezionato:
        - engine="datalab": Datalab Cloud Engine (SDK datalab-python-sdk)
        - engine="baidu" (o altro): Baidu Unlimited-OCR locale (via Ollama o transport)
        """
        if not image_path.exists():
            yield {"type": "error", "error": f"File immagine non trovato: {image_path}", "duration_seconds": 0.0}
            return

        if is_blank_image(image_path):
            yield {
                "type": "done",
                "raw_output": "<!-- Pagina vuota -->",
                "markdown": "<!-- Pagina vuota -->",
                "duration_seconds": 0.01,
                "done_reason": "blank_page"
            }
            return

        if (engine or "").lower() == "datalab":
            async for chunk in self.recognize_datalab_stream(
                image_path=image_path,
                api_key=datalab_api_key
            ):
                yield chunk
            return

        target_model = model or self.model
        b64_image = self.encode_image(image_path)

        options = dict(DEFAULT_OPTIONS)
        if custom_options:
            options.update(custom_options)

        prompt_text = prompt if prompt and prompt.strip() else "<image>document parsing."
        if prompt_text == "Text Recognition:":
            prompt_text = "<image>document parsing."

        payload = {
            "model": target_model,
            "prompt": prompt_text,
            "images": [b64_image],
            "stream": True,
            "options": options
        }

        url = f"{self.base_url}/api/generate"
        t0 = time.time()
        raw_accumulated = []
        done_reason = None

        try:
            # Connessione streaming HTTP verso Ollama
            async with httpx.AsyncClient(timeout=180.0, transport=self.transport) as client:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code != 200:
                        err_body = await response.aread()
                        yield {
                            "type": "error",
                            "error": f"Ollama HTTP {response.status_code}: {err_body.decode('utf-8', errors='ignore')}",
                            "duration_seconds": time.time() - t0
                        }
                        return

                    async for line in response.aiter_lines():
                        if not line or not line.strip():
                            continue
                        try:
                            chunk_data = json.loads(line)
                            tok = chunk_data.get("response", "")
                            if tok:
                                raw_accumulated.append(tok)
                                yield {
                                    "type": "token",
                                    "token": tok,
                                    "elapsed": round(time.time() - t0, 2)
                                }
                                # Protezione loop durante streaming (ADR 0001): interrompe solo se confermato
                                if len(raw_accumulated) >= 6:
                                    current_full = "".join(raw_accumulated)
                                    _, guard_reason = self.apply_loop_guard(current_full)
                                    if guard_reason:
                                        done_reason = guard_reason
                                        break
                            if chunk_data.get("done", False):
                                done_reason = chunk_data.get("done_reason")
                                break
                            if chunk_data.get("error"):
                                err_msg = chunk_data["error"]
                                if raw_accumulated:
                                    elapsed = round(time.time() - t0, 2)
                                    full_raw = "".join(raw_accumulated)
                                    trimmed_raw, guard_reason = self.apply_loop_guard(full_raw)
                                    if guard_reason:
                                        full_raw = trimmed_raw
                                    cleaned_md = self.clean_markdown_output(full_raw)
                                    reason = "abort_repeat_limit" if "repeat" in err_msg.lower() else "aborted_with_warning"
                                    yield {
                                        "type": "done",
                                        "raw_output": full_raw,
                                        "markdown": cleaned_md,
                                        "duration_seconds": elapsed,
                                        "done_reason": reason,
                                        "warning": err_msg,
                                        "status": "completed_with_warning"
                                    }
                                    return
                                else:
                                    yield {
                                        "type": "error",
                                        "error": f"Errore generazione Ollama: {err_msg}",
                                        "duration_seconds": round(time.time() - t0, 2)
                                    }
                                    return
                        except json.JSONDecodeError:
                            continue

            elapsed = round(time.time() - t0, 2)
            full_raw = "".join(raw_accumulated)
            trimmed_raw, guard_reason = self.apply_loop_guard(full_raw)
            if guard_reason:
                done_reason = guard_reason
                full_raw = trimmed_raw

            cleaned_md = self.clean_markdown_output(full_raw)

            done_payload = {
                "type": "done",
                "raw_output": full_raw,
                "markdown": cleaned_md,
                "duration_seconds": elapsed,
                "done_reason": done_reason
            }
            if done_reason == "repetition_guard":
                done_payload["warning"] = "Ripetizione interrotta dal guardrail"
                done_payload["status"] = "completed_with_warning"

            yield done_payload

        except httpx.ConnectError:
            yield {
                "type": "error",
                "error": f"Impossibile connettersi a Ollama su {self.base_url}. Verifica che Ollama sia attivo.",
                "duration_seconds": time.time() - t0
            }
        except httpx.TimeoutException:
            yield {
                "type": "error",
                "error": "Timeout connessione a Ollama (>180s).",
                "duration_seconds": time.time() - t0
            }
        except Exception as e:
            yield {
                "type": "error",
                "error": f"Errore durante lo streaming OCR: {str(e)}",
                "duration_seconds": time.time() - t0
            }
