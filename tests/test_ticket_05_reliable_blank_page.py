import pytest
import asyncio
from pathlib import Path
from PIL import Image, ImageDraw
import httpx
from app.ocr_engine import OcrEngine, is_blank_image

class ExplodingTransport(httpx.AsyncBaseTransport):
    """Solleva eccezione se Ollama viene invocato (per verificare che le pagine vuote non facciano chiamate)."""
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise AssertionError("Ollama non deve essere invocato per pagine vuote!")

def test_pure_white_is_detected_blank(tmp_path):
    img_path = tmp_path / "white.png"
    Image.new("RGB", (300, 300), color=(255, 255, 255)).save(img_path)
    assert is_blank_image(img_path) is True

def test_page18_scan_noise_is_detected_blank():
    p18 = Path("tests/fixtures/golden_pages/p18.png")
    if not p18.exists():
        pytest.skip("Fixture locale p18.png non presente")
    assert is_blank_image(p18) is True

def test_small_page_number_is_not_blank(tmp_path):
    img_path = tmp_path / "pagenum.png"
    img = Image.new("RGB", (1000, 1000), color=(255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((900, 950), "12", fill=(0, 0, 0))
    img.save(img_path)
    assert is_blank_image(img_path) is False

def test_light_text_is_not_blank(tmp_path):
    img_path = tmp_path / "light.png"
    img = Image.new("RGB", (1000, 1000), color=(255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((200, 200), "Confidential Draft Notice", fill=(180, 180, 180))
    img.save(img_path)
    assert is_blank_image(img_path) is False

def test_no_false_positives_on_golden_pages():
    pages = [Path("tests/fixtures/golden_pages") / f"p{pn}.png" for pn in [1, 3, 4, 9, 19, 25, 26, 33]]
    if not all(p.exists() for p in pages):
        pytest.skip("Fixture locali golden_pages/*.png non presenti")
    for pn, p in zip([1, 3, 4, 9, 19, 25, 26, 33], pages):
        assert is_blank_image(p) is False, f"Pagina {pn} scambiata erroneamente per vuota"

def test_blank_page_recognize_does_not_call_ollama(tmp_path):
    img_path = tmp_path / "blank.png"
    Image.new("RGB", (300, 300), color=(255, 255, 255)).save(img_path)
    
    engine = OcrEngine(transport=ExplodingTransport())
    res = asyncio.run(engine.recognize_image(img_path))
    assert res["success"] is True
    assert res["markdown"] == "<!-- Pagina vuota -->"
    assert res["done_reason"] == "blank_page"
