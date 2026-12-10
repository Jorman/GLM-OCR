import pytest
import asyncio
from pathlib import Path
from app.ocr_engine import OcrEngine
from tests.fake_ollama import FakeOllamaTransport
from tests.benchmark_metrics import calculate_coverage

def test_safe_guard_cuts_consecutive_word_loop():
    """Parola ripetuta molte volte di fila (es. pag. 1 APPROVED...): taglia dopo la prima copia."""
    engine = OcrEngine()
    raw = "THE UNITED STATES OF AMERICA\nAPPROVED " + ("APPROVED " * 25)
    trimmed, reason = engine.apply_loop_guard(raw)
    assert reason == "repetition_guard"
    assert trimmed.strip().endswith("APPROVED")
    assert trimmed.count("APPROVED") == 1
    assert "THE UNITED STATES OF AMERICA" in trimmed

def test_safe_guard_cuts_long_block_repetition_after_first_copy():
    """Pagina o blocco lungo riletto da capo (>= 200 caratteri): taglia dopo la prima copia."""
    engine = OcrEngine()
    long_page = (
        "Industrial Ventilation: A Manual of Recommended Practice for Design, 23rd Edition.\n"
        "Copyright 1998 by American Conference of Governmental Industrial Hygienists, Inc.\n"
        "All rights reserved. This book or parts thereof may not be reproduced in any form without written permission.\n"
        "ISBN: 1-882417-22-4. Printed in the United States of America.\n"
    )
    assert len(long_page) >= 200
    repeated_output = long_page + "\n" + long_page[:250]
    trimmed, reason = engine.apply_loop_guard(repeated_output)
    assert reason == "repetition_guard"
    # Il testo originale prima della ripetizione resta byte per byte invariato
    assert trimmed == long_page.rstrip()

def test_safe_guard_never_cuts_dotted_leaders_or_lines():
    """Puntini di guida e linee (pag. 19): sequenze di sola punteggiatura non sono mai loop."""
    engine = OcrEngine()
    text = (
        "1.1 INTRODUCTION . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . 1-1\n"
        "1.2 GENERAL PRINCIPLES . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . 1-2\n"
        "----------------------------------------------------------------------------------------------------\n"
    )
    trimmed, reason = engine.apply_loop_guard(text)
    assert reason is None
    assert trimmed == text

def test_safe_guard_never_cuts_legitimate_repeated_names():
    """Nomi di istituzioni o frasi ripetute legittimamente (< 200 caratteri, es. pag. 4) non vengono tagliate."""
    engine = OcrEngine()
    text = (
        "Copyright 1998 by American Conference of Governmental Industrial Hygienists, Inc.\n"
        "Previous Editions: 1951, 1952, 1954, 1956, 1958.\n"
        "Published by American Conference of Governmental Industrial Hygienists, Inc., Cincinnati, Ohio.\n"
    )
    trimmed, reason = engine.apply_loop_guard(text)
    assert reason is None
    assert trimmed == text

def test_benchmark_replay_page4_coverage_restored():
    """
    Sul benchmark replay, Pagina 4 non viene più troncata prematuramente dal guardrail:
    la copertura deve salire da 0.39 a >= 0.97.
    """
    fixtures_dir = Path("tests/fixtures/golden_pages")
    required = [
        fixtures_dir / "p4.png",
        fixtures_dir / "p4_truth.txt",
        fixtures_dir / "p4_stream.json",
    ]
    if not all(p.exists() for p in required):
        pytest.skip("Fixture golden_pages locali per pag. 4 non presenti")

    transport = FakeOllamaTransport(fixtures_dir)
    engine = OcrEngine(transport=transport)

    truth = (fixtures_dir / "p4_truth.txt").read_text(encoding="utf-8")
    res = asyncio.run(engine.recognize_image(fixtures_dir / "p4.png"))

    cov = calculate_coverage(truth, res["markdown"])
    assert cov is not None
    assert cov >= 0.97, f"Copertura pag. 4 attesa >= 0.97, ottenuta {cov}"

def test_loop_guard_emits_warning_status_when_cut_occurs(tmp_path):
    """ADR 0001 §5: ogni taglio per loop emette status completed_with_warning e messaggio di avviso."""
    from tests.fake_ollama import MockByteStream
    import httpx
    from PIL import Image

    dummy_img = tmp_path / "dummy.png"
    Image.new("RGB", (100, 100), color=(200, 200, 200)).save(dummy_img)

    lines = [
        b'{"model": "glm-ocr:latest", "response": "TITLE\\nAPPROVED ", "done": false}\n'
    ]
    for _ in range(8):
        lines.append(b'{"model": "glm-ocr:latest", "response": "APPROVED ", "done": false}\n')

    class RepeatingTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=200, stream=MockByteStream(lines))

    engine = OcrEngine(transport=RepeatingTransport())
    res = asyncio.run(engine.recognize_image(dummy_img))

    assert res["success"] is True
    assert res.get("status") == "completed_with_warning"
    assert res.get("warning") == "Ripetizione interrotta dal guardrail"
    assert res.get("done_reason") == "repetition_guard"
    assert res["markdown"].count("APPROVED") == 1
