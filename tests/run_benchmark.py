import sys
import argparse
import asyncio
import time
from pathlib import Path
from typing import Dict, Any, List

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

from app.ocr_engine import OcrEngine
from tests.fake_ollama import FakeOllamaTransport
from tests.benchmark_metrics import score_page, words

GOLDEN_PAGES = [
    {"num": 1, "label": "Timbro APPROVED (loop)", "manual_review": False, "min_cov": 0.97},
    {"num": 3, "label": "Titolo ripetuto (layer inaffidabile)", "manual_review": True},
    {"num": 4, "label": "Copyright (tagliata da guardrail)", "manual_review": False, "min_cov": 0.97},
    {"num": 9, "label": "Due colonne, dedica", "manual_review": True},
    {"num": 18, "label": "Bianca con rumore", "manual_review": False},
    {"num": 19, "label": "Indice con puntini (abort Ollama)", "manual_review": True},
    {"num": 25, "label": "Due colonne, testo tecnico", "manual_review": True},
    {"num": 26, "label": "Tabella TABLE 1-1", "manual_review": True},
    {"num": 33, "label": "Formule matematiche", "manual_review": True},
]

async def run_golden_benchmark(mode: str = "replay") -> List[Dict[str, Any]]:
    fixtures_dir = Path(__file__).parent / "fixtures" / "golden_pages"
    
    if mode == "replay":
        transport = FakeOllamaTransport(fixtures_dir)
        engine = OcrEngine(transport=transport)
    else:
        # Live mode: usa Ollama reale
        engine = OcrEngine()
        health = await engine.check_health()
        if not health.get("online"):
            raise RuntimeError(f"Ollama offline su {engine.base_url}")

    results = []
    for item in GOLDEN_PAGES:
        pn = item["num"]
        png_path = fixtures_dir / f"p{pn}.png"
        truth_path = fixtures_dir / f"p{pn}_truth.txt"
        
        if not png_path.exists():
            raise FileNotFoundError(f"Immagine golden fixture mancante: {png_path}")
        if not truth_path.exists():
            raise FileNotFoundError(f"Verità golden fixture mancante: {truth_path}")

        truth = truth_path.read_text(encoding="utf-8")
        
        t0 = time.time()
        res = await engine.recognize_image(png_path)
        dur = time.time() - t0
        
        score = score_page(
            truth=truth,
            output=res["markdown"],
            duration_seconds=dur,
            is_manual_review=item["manual_review"],
            min_coverage=item.get("min_cov", 0.97),
            max_excess=item.get("max_exc", 0.05)
        )
        score["num"] = pn
        score["label"] = item["label"]
        score["chars"] = len(res.get("markdown", ""))
        score["done_reason"] = res.get("done_reason")
        score["output_preview"] = res.get("markdown", "")[:120].replace("\n", " ")
        results.append(score)

    return results

def print_benchmark_table(results: List[Dict[str, Any]], mode: str):
    header = (
        f"{'Pag':<4} | {'Tipo / Descrizione':<36} | {'Esito':<7} | "
        f"{'Caratt':<6} | {'Copert':<7} | {'Ecced':<6} | {'Loop':<5} | {'LCS':<6} | {'Motivo':<22} | {'Sec':<5}"
    )
    separator = "-" * len(header)
    print("\n" + "=" * len(header))
    print(f" GLM-OCR GOLDEN BENCHMARK (Modalità: {mode.upper()})")
    print("=" * len(header))
    print(header)
    print(separator)

    all_passed = True
    total_sec = 0.0

    for r in results:
        status_str = "MANUAL" if r["manual_review"] else ("PASS" if r["passed"] else "FAIL")
        if not r["passed"] and not r["manual_review"]:
            all_passed = False
            
        cov_str = f"{r['coverage']:.3f}" if r["coverage"] is not None else "N/A"
        exc_str = f"{r['excess']:.3f}"
        loop_str = "SÌ" if r["residual_loop"] else "NO"
        lcs_str = f"{r['reading_order']:.3f}" if r["reading_order"] is not None else "N/A"
        reason_str = str(r["done_reason"] or "-")
        sec_str = f"{r['seconds']:.2f}"
        total_sec += r["seconds"]

        print(
            f"{r['num']:<4} | {r['label']:<36} | {status_str:<7} | "
            f"{r['chars']:<6} | {cov_str:<7} | {exc_str:<6} | {loop_str:<5} | {lcs_str:<6} | {reason_str:<22} | {sec_str:<5}"
        )

    print(separator)
    print(f"Tempo totale: {total_sec:.2f}s | Verdetto globale: {'TUTTO VERDE' if all_passed else 'FALLITO (ROSSO)'}")
    print("=" * len(header) + "\n")
    return all_passed

def main():
    parser = argparse.ArgumentParser(description="Esegue il benchmark sulle golden pages di GLM-OCR.")
    parser.add_argument("--mode", choices=["replay", "live"], default="replay", help="Modalità di esecuzione (default: replay)")
    args = parser.parse_args()

    results = asyncio.run(run_golden_benchmark(mode=args.mode))
    success = print_benchmark_table(results, mode=args.mode)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
