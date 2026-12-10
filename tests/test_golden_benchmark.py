import pytest
import asyncio
import time
from pathlib import Path

from tests.benchmark_metrics import (
    words,
    calculate_coverage,
    calculate_excess,
    detect_residual_loop,
    calculate_reading_order,
    score_page
)
from tests.fake_ollama import FakeOllamaTransport
from tests.run_benchmark import GOLDEN_PAGES, run_golden_benchmark
from app.ocr_engine import OcrEngine


def _require_golden_fixtures(require_streams: bool = True) -> None:
    fixtures_dir = Path(__file__).parent / "fixtures" / "golden_pages"
    missing = []
    for item in GOLDEN_PAGES:
        pn = item["num"]
        required = [fixtures_dir / f"p{pn}.png", fixtures_dir / f"p{pn}_truth.txt"]
        if require_streams:
            required.append(fixtures_dir / f"p{pn}_stream.json")
        for path in required:
            if not path.exists():
                missing.append(path.name)
    if missing:
        pytest.skip(f"Fixture golden_pages locali mancanti ({len(missing)} file): {', '.join(missing[:3])}...")

def test_metrics_calculation():
    truth = "This is a clean test document with some important numbers 12345."
    # Perfect match
    out_perfect = "This is a clean test document with some important numbers 12345."
    assert calculate_coverage(truth, out_perfect) == 1.0
    assert calculate_excess(truth, out_perfect) == 0.0
    assert calculate_reading_order(truth, out_perfect) == 1.0
    assert not detect_residual_loop(out_perfect)

    # Missing words (low coverage)
    out_partial = "This is a clean document."
    assert calculate_coverage(truth, out_partial) < 0.60
    assert calculate_excess(truth, out_partial) == 0.0

    # Invented words (high excess)
    out_hallucinated = "This is a completely different strange story alien spaceship."
    assert calculate_excess(truth, out_hallucinated) > 0.60

    # Residual loop (short unit repeated >= 5 times)
    out_loop = "APPROVED APPROVED APPROVED APPROVED APPROVED"
    assert detect_residual_loop(out_loop) is True

    # Punctuation / dotted leaders should never be detected as loop
    out_dots = "Chapter 1 . . . . . . . . . . . . . . . . . . . . . . . 1-1"
    assert detect_residual_loop(out_dots) is False

def test_fake_ollama_replay_speed_and_determinism():
    _require_golden_fixtures(require_streams=True)
    t0 = time.time()
    results = asyncio.run(run_golden_benchmark(mode="replay"))
    duration = time.time() - t0

    assert duration < 5.0, f"Il benchmark replay ha impiegato {duration:.2f}s, superando i 5s"
    assert len(results) == 9, f"Attese 9 pagine golden, ottenute {len(results)}"
    
    # Verifica che sia deterministico ripetendo l'esecuzione
    results_repeat = asyncio.run(run_golden_benchmark(mode="replay"))
    for r1, r2 in zip(results, results_repeat):
        assert r1["chars"] == r2["chars"]
        assert r1["coverage"] == r2["coverage"]
        assert r1["done_reason"] == r2["done_reason"]

def test_golden_benchmark_page4_and_page1_pass():
    """
    Verifica che il guardrail sicuro permetta a Pag. 1 e Pag. 4 di passare:
    - Pag. 1: copertura 1.0, loop rimosso, motivo stop
    - Pag. 4: copertura >= 0.97 (1298 caratteri), motivo stop
    """
    _require_golden_fixtures(require_streams=True)
    results = {r["num"]: r for r in asyncio.run(run_golden_benchmark(mode="replay"))}

    # Pag. 1
    p1 = results[1]
    assert p1["passed"] is True
    assert p1["coverage"] == 1.0
    assert not p1["residual_loop"]

    # Pag. 4
    p4 = results[4]
    assert p4["passed"] is True
    assert p4["coverage"] >= 0.97
    assert p4["chars"] >= 1200
    assert not p4["residual_loop"]

@pytest.mark.live
def test_live_benchmark():
    """Esegue il benchmark su Ollama live (opt-in via -m live)."""
    _require_golden_fixtures(require_streams=False)
    results = asyncio.run(run_golden_benchmark(mode="live"))
    assert len(results) == 9
