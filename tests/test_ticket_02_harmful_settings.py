import pytest
from app.config import DEFAULT_OPTIONS
from app.ocr_engine import OcrEngine

def test_default_options_neutral_repeat_penalty():
    """Penalità di ripetizione a valore neutro 1.0 (senza distorsioni)."""
    assert DEFAULT_OPTIONS.get("repeat_penalty") == 1.0

def test_stop_sequences_contain_no_backticks():
    """Nessuna stop sequence contiene apici inversi (```) o testo di pagina."""
    stops = DEFAULT_OPTIONS.get("stop", [])
    for s in stops:
        assert "```" not in s, f"Stop sequence contains backticks: {s}"
        assert "`" not in s, f"Stop sequence contains backticks: {s}"

def test_clean_markdown_preserves_paragraphs_and_text():
    """
    clean_markdown_output conserva solo:
    - rimozione token speciali
    - rimozione recinto esterno di codice Markdown
    NON deduplica paragrafi e NON filtra frasi arbitrarie (ADR 0001).
    """
    text_with_repeats = (
        "```markdown\n"
        "Paragraph One\n\n"
        "Paragraph One\n\n"
        "Wait, let me re-read the last line.\n"
        "<|endoftext|>\n"
        "```"
    )
    cleaned = OcrEngine.clean_markdown_output(text_with_repeats)
    assert not cleaned.startswith("```")
    assert not cleaned.endswith("```")
    assert "<|endoftext|>" not in cleaned
    # Verifichiamo che i paragrafi ripetuti NON vengano rimossi
    assert cleaned.count("Paragraph One") == 2
    # Verifichiamo che la frase NON venga censurata
    assert "Wait, let me re-read the last line." in cleaned
