import re
import difflib
from typing import Dict, Any, Optional, List

def words(text: str) -> List[str]:
    """Estrae parole di almeno 3 caratteri alfanumerici in minuscolo."""
    if not text:
        return []
    return re.findall(r"[A-Za-z0-9]{3,}", text.lower())

def calculate_coverage(truth: str, output: str) -> Optional[float]:
    """
    Quota delle parole della verità presenti nell'output.
    Ritorna None se la verità non ha parole (es. pagina bianca).
    """
    tw = words(truth)
    if not tw:
        return None
    ow_set = set(words(output))
    return round(sum(1 for w in tw if w in ow_set) / len(tw), 4)

def calculate_excess(truth: str, output: str) -> float:
    """
    Quota delle parole dell'output assenti nella verità (proxy del testo inventato).
    Ritorna 0.0 se l'output non ha parole.
    """
    ow = words(output)
    if not ow:
        return 0.0
    tw_set = set(words(truth))
    return round(sum(1 for w in ow if w not in tw_set) / len(ow), 4)

def detect_residual_loop(output: str) -> bool:
    """
    Rileva la presenza nell'output di un loop residuo confermato:
    1. Unità corta (parola di >=3 caratteri) ripetuta consecutivamente 5 o più volte.
    2. Sequenza lunga (>=150 caratteri con almeno il 40% di caratteri alfabetici)
       ripetuta identica nel testo (es. intera pagina o paragrafo riletto).
    Punteggiatura e spazi non sono mai loop (ADR 0001).
    """
    if not output:
        return False
    
    # 1. Parola corta ripetuta >= 5 volte di fila
    if re.search(r'(\b[A-Za-z0-9_]{3,}\b)(?:\s+\1){4,}', output, re.IGNORECASE):
        return True

    # 2. Sequenza lunga ripetuta (ricerca di blocchi di 150+ caratteri con lettere)
    # Cerchiamo blocchi di testo significativo ripetuti
    cleaned = re.sub(r'[\r\n\t]+', ' ', output).strip()
    n = len(cleaned)
    if n >= 300:
        chunk_size = 150
        for i in range(0, n - chunk_size * 2 + 1, 50):
            candidate = cleaned[i:i + chunk_size]
            # Assicurati che contenga lettere significative (non solo puntini o simboli)
            alpha_count = sum(1 for c in candidate if c.isalpha())
            if alpha_count >= 60:
                rest = cleaned[i + chunk_size:]
                if candidate in rest:
                    return True
                    
    return False

def calculate_reading_order(truth: str, output: str) -> Optional[float]:
    """
    Similarità di sequenza (LCS) tra l'ordine delle parole della verità e quello dell'output.
    Ritorna None se la verità è vuota.
    """
    tw = words(truth)
    if not tw:
        return None
    ow = words(output)
    if not ow:
        return 0.0
    matcher = difflib.SequenceMatcher(None, tw, ow)
    return round(matcher.ratio(), 4)

def score_page(
    truth: str,
    output: str,
    duration_seconds: float = 0.0,
    is_manual_review: bool = False,
    min_coverage: float = 0.97,
    max_excess: float = 0.05
) -> Dict[str, Any]:
    """Calcola tutte le metriche definite dalla spec per una pagina."""
    cov = calculate_coverage(truth, output)
    exc = calculate_excess(truth, output)
    loop = detect_residual_loop(output)
    ro = calculate_reading_order(truth, output)
    is_blank_truth = not bool(words(truth))
    is_blank_output = output.strip() == "<!-- Pagina vuota -->"
    if is_blank_truth and is_blank_output:
        exc = 0.0

    # Valutazione soglie
    if is_manual_review:
        passed = True # escluso dalle soglie automatiche
        status = "manual_review"
    elif is_blank_truth:
        passed = is_blank_output
        status = "pass" if passed else "fail_blank_not_detected"
    else:
        # Soglie per pagine affidabili:
        # copertura >= min_coverage (default 0.97)
        # eccedenza <= max_excess (default 0.05)
        # loop == False
        passed = (cov is not None and cov >= min_coverage) and (exc <= max_excess) and (not loop)
        status = "pass" if passed else "fail"

    return {
        "coverage": cov,
        "excess": exc,
        "residual_loop": loop,
        "reading_order": ro,
        "seconds": round(duration_seconds, 2),
        "passed": passed,
        "status": status,
        "manual_review": is_manual_review
    }
