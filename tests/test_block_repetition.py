import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ocr_engine import OcrEngine
import pytest

def test_clean_markdown_preserves_duplicate_paragraphs():
    """Verifica che se un paragrafo di testo si ripete legittimamente (es. titoli o intestazioni), clean_markdown_output non lo scarti (ADR 0001)."""
    block = "Industrial Ventilation: A Manual of Recommended Practice\n23rd Edition\n1998\nAmerican Conference"
    filler = "\n\nSection Break\n\n"
    raw_repeated = block + filler + block + filler + block

    cleaned = OcrEngine.clean_markdown_output(raw_repeated)
    assert cleaned.count("Industrial Ventilation: A Manual of Recommended Practice") == 3
    assert "Section Break" in cleaned

def test_clean_markdown_does_not_censor_text_content():
    """Verifica che frasi nel testo originale non vengano censurate o scartate da filtri conversazionali arbitrari (ADR 0001)."""
    text_content = "Title Page\nWait, let me re-read the last line.\nSome Content\nI will output this as requested."
    cleaned = OcrEngine.clean_markdown_output(text_content)
    assert "Wait, let me re-read the last line." in cleaned
    assert "I will output this as requested." in cleaned
    assert "Title Page" in cleaned
    assert "Some Content" in cleaned
