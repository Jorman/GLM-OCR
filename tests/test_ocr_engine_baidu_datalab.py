import pytest
import asyncio
from pathlib import Path
from app.ocr_engine import OcrEngine

def test_clean_markdown_removes_baidu_detection_tags():
    engine = OcrEngine()
    raw_baidu = (
        "<|det|>header [22, 10, 979, 48]<|/det|>General Principles\n"
        "<|det|>title [333, 136, 658, 183]<|/det|>SECTION 1\n"
        "<|det|>table [283, 363, 770, 589]<|/det|>| Col1 | Col2 |\n|---|---|\n| A | B |\n"
        "<|det|>equation [124, 95, 504, 123]<|/det|>\\[ Q = \\frac{G}{C} \\]\n"
        "<|det|>image [184, 784, 495, 999]<|/det|>\n"
        "Some remaining clean text."
    )
    cleaned = engine.clean_markdown_output(raw_baidu)
    assert "<|det|>" not in cleaned
    assert "<|/det|>" not in cleaned
    assert "General Principles" in cleaned
    assert "SECTION 1" in cleaned
    assert "| Col1 | Col2 |" in cleaned
    assert "\\[ Q = \\frac{G}{C} \\]" in cleaned
    assert "Some remaining clean text." in cleaned

def test_datalab_without_api_key_yields_helpful_error(tmp_path, monkeypatch):
    dummy_img = tmp_path / "dummy.png"
    from PIL import Image
    Image.new("RGB", (100, 100), color=(100, 100, 100)).save(dummy_img)

    monkeypatch.setattr("app.config.DATALAB_API_KEY", "")
    monkeypatch.setenv("DATALAB_API_KEY", "")
    engine = OcrEngine()
    res = asyncio.run(engine.recognize_image(dummy_img, engine="datalab", datalab_api_key=""))
    assert res["success"] is False
    assert "https://www.datalab.to/app/keys" in res["error"]

def test_datalab_on_blank_page_returns_immediate_marker(tmp_path):
    dummy_img = tmp_path / "blank.png"
    from PIL import Image
    Image.new("RGB", (100, 100), color=(255, 255, 255)).save(dummy_img)

    engine = OcrEngine()
    # Anche senza chiave API, una pagina bianca non deve consumare crediti né chiamare Datalab
    res = asyncio.run(engine.recognize_image(dummy_img, engine="datalab", datalab_api_key=""))
    assert res["success"] is True
    assert res["markdown"].strip() == "<!-- Pagina vuota -->"
    assert res["done_reason"] == "blank_page"
