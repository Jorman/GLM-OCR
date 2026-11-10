import pytest
import asyncio
from pathlib import Path
import httpx
from app.ocr_engine import OcrEngine
from app.config import PageStatus
from tests.fake_ollama import MockByteStream

class AbortStreamTransport(httpx.AsyncBaseTransport):
    """Simula uno stream che invia token e poi un chunk di errore prediction aborted."""
    def __init__(self, token_count: int = 10, with_tokens: bool = True):
        self.token_count = token_count
        self.with_tokens = with_tokens

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        lines = []
        if self.with_tokens:
            for i in range(self.token_count):
                lines.append(f'{{"model": "glm-ocr:latest", "response": "Token {i} ", "done": false}}\n'.encode("utf-8"))
        lines.append(b'{"error": "prediction aborted, token repeat limit reached"}\n')
        return httpx.Response(status_code=200, stream=MockByteStream(lines))

def test_stream_abort_with_tokens_keeps_text_and_sets_warning(tmp_path):
    """Quando lo stream riceve un errore dopo alcuni token, il testo accumulato viene conservato."""
    dummy_img = tmp_path / "dummy.png"
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (100, 100), color=(200, 200, 200))
    d = ImageDraw.Draw(img)
    d.text((10, 10), "x", fill=(0, 0, 0))
    img.save(dummy_img)

    transport = AbortStreamTransport(token_count=8, with_tokens=True)
    engine = OcrEngine(transport=transport)

    res = asyncio.run(engine.recognize_image(dummy_img))
    assert res["success"] is True, "Dovrebbe essere considerata completata con successo parziale/avviso"
    assert res.get("status") == "completed_with_warning" or res.get("warning") is not None
    assert "Token 0" in res["markdown"]
    assert "Token 7" in res["markdown"]
    assert res.get("done_reason") in ("abort_repeat_limit", "aborted_with_warning", "token_repeat_limit_reached")

def test_stream_abort_without_tokens_returns_error(tmp_path):
    """Quando lo stream fallisce senza aver inviato alcun token, la pagina fallisce con errore chiaro."""
    dummy_img = tmp_path / "dummy.png"
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (100, 100), color=(200, 200, 200))
    d = ImageDraw.Draw(img)
    d.text((10, 10), "x", fill=(0, 0, 0))
    img.save(dummy_img)

    transport = AbortStreamTransport(token_count=0, with_tokens=False)
    engine = OcrEngine(transport=transport)

    res = asyncio.run(engine.recognize_image(dummy_img))
    assert res["success"] is False
    assert res.get("markdown") == ""
    assert "prediction aborted" in res["error"] or "repeat limit" in res["error"]

def test_resolve_page_status_helper():
    """Verifica che resolve_page_status in app/main.py risolva correttamente lo stato con PageStatus enum."""
    from app.main import resolve_page_status
    assert resolve_page_status({"status": "completed"}) == "completed"
    assert resolve_page_status({"warning": "Token repeat limit"}) == "completed_with_warning"
    assert resolve_page_status({"status": "completed_with_warning"}) == "completed_with_warning"
    assert resolve_page_status({}) == "completed"
