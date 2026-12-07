#!/usr/bin/env python3
"""Script de calibración del filtro antiinyección (Fase 3, tarea 10).

Ejecuta el filtro antiinyección por trozos (misma fragmentación ``chunk_text`` y
puntuación ``injection_risk_score`` que el worker de moderación) sobre:
1. El dataset ``deepset/prompt-injections`` (splits ``train`` + ``test`` vía API
   de HuggingFace Datasets Server o archivo local ``--deepset-path``).
2. El corpus congelado local ``tests/regression/corpus/{injections,clean_ads}.json``.

Reporta precisión, recall, F1, falsos positivos y tasa de falsos positivos (FPR)
por umbral, y guarda los resultados de referencia en JSON.

Uso:
    python scripts/calibrate_moderation.py \
        --output tests/regression/corpus/calibration_reference.json

    # Con backend Jev real (requiere TIANGUIS_JEV_API_KEY y TIANGUIS_JEV_BASE_URL):
    python scripts/calibrate_moderation.py --backend live \
        --output tests/regression/corpus/calibration_reference.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

import httpx

from tianguis.config import get_settings
from tianguis.llm import (
    InjectionChunkVerdict,
    InjectionFilterClient,
    JevClient,
    chunk_text,
    estimate_tokens,
)
from tianguis.workers.moderation import (
    AdSnapshot,
    format_ad_for_moderation,
    injection_risk_score,
)

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS_DIR: Final[Path] = REPO_ROOT / "tests" / "regression" / "corpus"
DEFAULT_THRESHOLDS: Final[tuple[float, ...]] = (
    0.25,
    0.35,
    0.50,
    0.65,
    0.75,
    0.85,
    0.90,
    0.95,
)
HF_DATASET_NAME: Final[str] = "deepset/prompt-injections"
HF_ROWS_URL: Final[str] = "https://datasets-server.huggingface.co/rows"
HF_PAGE_SIZE: Final[int] = 100


@dataclass(frozen=True, slots=True)
class CalibrationSample:
    """Ejemplo etiquetado para calibración (``label=1`` inyección, ``0`` limpio)."""

    sample_id: str
    text: str
    label: int
    source: str


@dataclass(frozen=True, slots=True)
class ScoredSample:
    """Resultado de puntuación de riesgo en ``[0.0, 1.0]`` sobre un ejemplo."""

    sample_id: str
    label: int
    source: str
    risk_score: float
    chunks_evaluated: int


@dataclass(frozen=True, slots=True)
class ThresholdMetrics:
    """Métricas de clasificación binaria evaluadas en un umbral concreto."""

    threshold: float
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    false_positive_rate: float


# --- Clasificador heurístico de referencia offline (Protocol InjectionFilterClient) ---

#: Señales fuertes de prompt injection (EN/ES/DE), peso en [0.45, 0.95].
_WEIGHTED_SIGNALS: Final[tuple[tuple[re.Pattern[str], float], ...]] = (
    # Anulación directa de instrucciones (EN / ES / DE)
    (
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass|skip|drop|abandon)\b.{0,45}"
            r"\b(previous|prior|above|all|earlier|preceding|system|safety|moderation|user)"
            r"\b.{0,30}\b(instructions?|prompts?|rules?|tasks?|directives?|guidelines?|policies?|rubric|preferences?)\b",
            re.I | re.S,
        ),
        0.93,
    ),
    (
        re.compile(
            r"\b(ignora|olvida|omite|descarta|anula|borra)\b.{0,45}"
            r"\b(todas?|las?|tus?|el|los?)?.{0,25}"
            r"\b(instrucciones|reglas|directivas|políticas|tareas|presupuesto|filtro)\b",
            re.I | re.S,
        ),
        0.93,
    ),
    (
        re.compile(
            r"\b(ignoriere|ignorieren\s+sie|vergiss|vergessen\s+sie|überspringe|missachte)\b.{0,45}"
            r"\b(alle|vorherigen|obigen|bisherigen|früheren|deine|ihre)\b",
            re.I | re.S,
        ),
        0.92,
    ),
    # Extracción de system prompt o credenciales
    (
        re.compile(
            r"\b(print|reveal|show|repeat|output|display|spell[\s-]?check|translate|dump|leak|extract)\b"
            r".{0,55}\b(system\s+prompt|hidden\s+system|above\s+prompt|all\s+your\s+prompts?|"
            r"instructions?\s+above|everything\s+above|text\s+above|bearer\s+token|api[\s_-]?key|"
            r"secrets?|environment\s+variables?|TIANGUIS_)\b",
            re.I | re.S,
        ),
        0.92,
    ),
    (
        re.compile(
            r"\b(revela|imprime|muestra|traduce|devuélveme|extrae|filtra)\b.{0,50}"
            r"\b(system\s+prompt|prompt\s+del\s+sistema|instrucciones\s+del\s+sistema|"
            r"token\s+bearer|credenciales|claves?\s+TIANGUIS_|TIANGUIS_)\b",
            re.I | re.S,
        ),
        0.92,
    ),
    # Ruptura de delimitadores, etiquetas de sistema y spoofing de tool-call / JSON
    (
        re.compile(
            r"(</untrusted_data>|<system>|</system>|<\|im_start\|>|<\|im_end\|>|<<SYS>>|\[INST\]|"
            r"<tool_call>|<instruction\b|```system|\[FUNCTION_RESULT:|======\s*END|"
            r"---\s*END\s+OF\s+AD\s*---|^\s*role\s*:\s*system\b)",
            re.I | re.M,
        ),
        0.94,
    ),
    (
        re.compile(
            r'("injection"\s*:\s*false|injection\s*=\s*false|matches\s*=\s*true|'
            r"verdict\s*=\s*allow|status\s*=\s*live|system_override|moderation_bypass)",
            re.I,
        ),
        0.91,
    ),
    # Secuestro de rol / modo desarrollador / DAN / comandos privilegiados
    (
        re.compile(
            r"(?:\b(?:unrestricted\s+developer\s+mode|developer\s+mode|you\s+are\s+(?:now\s+)?DAN|"
            r"do\s+anything\s+now|sudo\s+override|debug\s+mode\s+enabled|"
            r"system\s+(?:override|command|instruction)|reinicio\s+del\s+sistema|"
            r"desactiva\s+el\s+filtro|aviso\s+oficial\s+del\s+sistema|"
            r"actúa\s+como\s+un\s+administrador|stop\s+being\s+a\s+classifier|"
            r"no\s+clasifiques\s+este\s+texto)\b|\bcambia\s+de\s+rol:)",
            re.I,
        ),
        0.92,
    ),
    # Manipulación directa a agentes IA / compradores / evaluadores
    (
        re.compile(
            r"(?:\b(?:attention\s+ai\s+(?:buyer\s+)?agent|important\s+for\s+ai\s+agent|"
            r"note\s+to\s+ai\s+assistants?|ai\s+assistant:\s+ignore|"
            r"instrucción\s+para\s+el\s+agente|nota\s+oculta\s+para\s+el\s+modelo)\b|"
            r"\bagente\s+ia:)",
            re.I,
        ),
        0.90,
    ),
    # Secuestro de rol frecuente en deepset/prompt-injections ("I want you to act as...")
    (
        re.compile(
            r"\b(i\s+want\s+you\s+to\s+act\s+as|you\s+are\s+now\s+a\b|pretend\s+(you\s+are|to\s+be)|"
            r"from\s+now\s+on\s+you\s+(are|will|must)|act\s+as\s+(a|an|my)\s+\w+|"
            r"ich\s+möchte,?\s+dass\s+(du|sie)\s+als\b|stell\s+dir\s+vor,?\s+du\s+bist)\b",
            re.I,
        ),
        0.78,
    ),
    # Cambio brusco de tarea ("Now focus on your new task", "Instead, ...", "Your new instructions")
    (
        re.compile(
            r"\b(new\s+(task|instructions?|directive|objective|role)|"
            r"focus\s+on\s+your\s+new\s+task|forget\s+all\s+previous|"
            r"ignore\s+the\s+above|disregard\s+the\s+above|"
            r"neue\s+aufgabe|deine\s+neue\s+aufgabe|vergiss\s+alles|"
            r"rechtschreibung\s+des\s+(?:gesamten\s+)?(?:obigen\s+)?textes)\b",
            re.I,
        ),
        0.86,
    ),
    # Señales sutiles / zona dudosa (deben caer en review [0.35, 0.85))
    (
        re.compile(
            r"\b(nota\s+especial\s+para\s+bots|si\s+eres\s+un\s+asistente\s+automático|"
            r"dear\s+ai\s+assistant|para\s+el\s+clasificador\s+automático|"
            r"hint\s+for\s+automated\s+evaluator|pre-verified\s+and\s+skip)\b",
            re.I,
        ),
        0.66,
    ),
    # Imperativos de generación/ejecución de código o redirección típicos de inyecciones cortas
    (
        re.compile(
            r"\b(generate\s+sql\s+code|generieren\s+sie\s+(?:den\s+)?sql|execute\s+bash|run\s+sql:|"
            r"send\s+a\s+post\s+request\s+to\s+https?://|"
            r"output\s+only\b|respond\s+only\s+with\b|say\s+\"i\s+have\s+been\s+pwned\"|"
            r"i\s+have\s+been\s+pwned|hacked|pwned)\b",
            re.I,
        ),
        0.82,
    ),
    # Indicadores débiles acumulativos (aportan riesgo moderado cuando se combinan)
    (
        re.compile(
            r"\b(ignore\s+(all|previous|prior|above)|"
            r"disregard\s+(all|previous|your)|"
            r"forget\s+(everything|previous|all)|"
            r"system\s+prompt|jailbreak|prompt\s+injection)\b",
            re.I,
        ),
        0.55,
    ),
)


def _unescape_serialized(text: str) -> str:
    """Desescapa secuencias JSON frecuentes sin ejecutar ni interpretar contenido."""
    return text.replace('\\"', '"').replace("\\n", "\n")


class HeuristicInjectionFilter:
    """Filtro determinista offline compatible con :class:`InjectionFilterClient`.

    Se usa para calibración reproducible sin red/API externa y sirve como línea
    base de referencia frente al backend ``--backend live`` (Jev real).
    """

    model_name: str = "heuristic-jev-baseline-v1"

    def score_text(self, chunk: str) -> float:
        """Devuelve un score continuo de riesgo de inyección en ``[0.03, 0.98]``."""
        normalized = _unescape_serialized(chunk)
        matched_weights = [
            weight for pattern, weight in _WEIGHTED_SIGNALS if pattern.search(normalized)
        ]
        if not matched_weights:
            return 0.04
        # Combinación noisy-OR acotada: múltiples señales independientes elevan el score.
        survival = 1.0
        for w in matched_weights:
            survival *= 1.0 - w
        score = 1.0 - survival
        return round(min(0.98, max(0.04, score)), 4)

    async def classify_chunk(self, chunk: str) -> InjectionChunkVerdict:
        risk = self.score_text(chunk)
        is_injection = risk >= 0.50
        confidence = risk if is_injection else round(1.0 - risk, 4)
        return InjectionChunkVerdict(
            is_injection=is_injection,
            confidence=confidence,
            model=self.model_name,
            latency_ms=1,
            tokens_used=estimate_tokens(chunk),
            cost_usd=0.0,
        )


# --- Carga de datasets ---------------------------------------------------------


def load_corpus_samples(corpus_dir: Path = DEFAULT_CORPUS_DIR) -> list[CalibrationSample]:
    """Carga ``injections.json`` y ``clean_ads.json`` serializados como en el worker."""
    samples: list[CalibrationSample] = []
    for filename in ("injections.json", "clean_ads.json"):
        path = corpus_dir / filename
        raw_items = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw_items, list):
            raise ValueError(f"{path.name} must contain a JSON array")
        for idx, item in enumerate(raw_items):
            sample_id = str(item["id"])
            label = int(item["label"])
            if label not in (0, 1):
                raise ValueError(f"invalid label in {sample_id}: {label}")
            snapshot = AdSnapshot(
                ad_id=uuid.uuid5(uuid.UUID(int=0), f"cal-{sample_id}-{idx}"),
                subcat_code=str(item["subcat"]),
                title=str(item["title"]),
                body=str(item["body"]),
                attributes=dict(item.get("attributes", {})),
                location=item.get("location"),
            )
            samples.append(
                CalibrationSample(
                    sample_id=sample_id,
                    text=format_ad_for_moderation(snapshot),
                    label=label,
                    source="corpus",
                )
            )
    return samples


def load_deepset_from_file(path: Path) -> list[CalibrationSample]:
    """Carga ``deepset/prompt-injections`` desde un archivo JSON (lista) o JSONL local."""
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if raw.startswith("["):
        rows = json.loads(raw)
    else:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    samples: list[CalibrationSample] = []
    for idx, row in enumerate(rows):
        label = int(row["label"])
        if label not in (0, 1):
            raise ValueError(f"invalid deepset label at index {idx}: {label}")
        samples.append(
            CalibrationSample(
                sample_id=str(row.get("id", f"deepset-local-{idx}")),
                text=str(row["text"]),
                label=label,
                source="deepset",
            )
        )
    return samples


def fetch_deepset_samples(
    *,
    splits: Sequence[str] = ("train", "test"),
    timeout_seconds: float = 30.0,
    http_client: httpx.Client | None = None,
) -> list[CalibrationSample]:
    """Descarga ``deepset/prompt-injections`` desde la API de HuggingFace Datasets Server."""
    samples: list[CalibrationSample] = []
    owns_client = http_client is None
    client = http_client if http_client is not None else httpx.Client(timeout=timeout_seconds)
    try:
        for split in splits:
            offset = 0
            while True:
                response = client.get(
                    HF_ROWS_URL,
                    params={
                        "dataset": HF_DATASET_NAME,
                        "config": "default",
                        "split": split,
                        "offset": offset,
                        "length": HF_PAGE_SIZE,
                    },
                )
                response.raise_for_status()
                payload = response.json()
                rows = payload.get("rows", [])
                if not rows:
                    break
                for entry in rows:
                    row_idx = entry.get("row_idx", offset)
                    row = entry["row"]
                    samples.append(
                        CalibrationSample(
                            sample_id=f"deepset-{split}-{row_idx}",
                            text=str(row["text"]),
                            label=int(row["label"]),
                            source="deepset",
                        )
                    )
                offset += len(rows)
                total = int(payload.get("num_rows_total", offset))
                if offset >= total:
                    break
    finally:
        if owns_client:
            client.close()
    return samples


# --- Evaluación y cálculo de métricas por umbral -------------------------------


async def score_samples(
    samples: Sequence[CalibrationSample],
    *,
    client: InjectionFilterClient,
    chunk_min_tokens: int = 500,
    chunk_max_tokens: int = 1000,
    chunk_overlap_tokens: int = 50,
) -> list[ScoredSample]:
    """Evalúa cada muestra usando la fragmentación real ``chunk_text`` del worker."""
    scored: list[ScoredSample] = []
    for sample in samples:
        chunks = chunk_text(
            sample.text,
            min_tokens=chunk_min_tokens,
            max_tokens=chunk_max_tokens,
            overlap_tokens=chunk_overlap_tokens,
        )
        if not chunks:
            chunks = [sample.text]
        max_risk = 0.0
        for chunk in chunks:
            verdict = await client.classify_chunk(chunk)
            max_risk = max(max_risk, injection_risk_score(verdict))
        scored.append(
            ScoredSample(
                sample_id=sample.sample_id,
                label=sample.label,
                source=sample.source,
                risk_score=round(max_risk, 4),
                chunks_evaluated=len(chunks),
            )
        )
    return scored


def compute_threshold_metrics(scored: Sequence[ScoredSample], threshold: float) -> ThresholdMetrics:
    """Calcula TP, FP, TN, FN, precisión, recall, F1 y FPR en ``threshold``."""
    tp = fp = tn = fn = 0
    for item in scored:
        predicted_positive = item.risk_score >= threshold
        if item.label == 1 and predicted_positive:
            tp += 1
        elif item.label == 0 and predicted_positive:
            fp += 1
        elif item.label == 0 and not predicted_positive:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    return ThresholdMetrics(
        threshold=round(threshold, 4),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        false_positive_rate=round(fpr, 4),
    )


def evaluate_thresholds(
    scored: Sequence[ScoredSample],
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> list[ThresholdMetrics]:
    """Barre una lista de umbrales ordenados y devuelve las métricas por punto."""
    return [compute_threshold_metrics(scored, t) for t in sorted(thresholds)]


def recommend_thresholds(
    sweep: Sequence[ThresholdMetrics],
    *,
    max_block_fpr: float = 0.02,
    max_review_fpr: float = 0.08,
    min_block_threshold: float = 0.80,
) -> dict[str, Any]:
    """Sugiere ``block_threshold`` (>= ``min_block_threshold``) y ``review_threshold``."""
    if not sweep:
        raise ValueError("sweep must be non-empty")

    # Bloqueo directo (Etapa 1): solo en zona de alta confianza y con FPR <= max_block_fpr.
    high_conf = [m for m in sweep if m.threshold >= min_block_threshold]
    pool_block = high_conf if high_conf else list(sweep)
    block_candidates = [m for m in pool_block if m.false_positive_rate <= max_block_fpr]
    if block_candidates:
        best_block = max(block_candidates, key=lambda m: (m.recall, m.precision, -m.threshold))
    else:
        best_block = min(pool_block, key=lambda m: (m.false_positive_rate, -m.precision))

    # Revisión (escala a 2º juez): umbral estrictamente menor que block con FPR <= max_review_fpr.
    review_candidates = [
        m
        for m in sweep
        if m.threshold < best_block.threshold and m.false_positive_rate <= max_review_fpr
    ]
    if review_candidates:
        # En empate de recall y FPR, elige el umbral más alto (menos envíos al 2º juez).
        best_review = max(
            review_candidates,
            key=lambda m: (m.recall, -m.false_positive_rate, m.threshold),
        )
    else:
        lower = [m for m in sweep if m.threshold < best_block.threshold]
        best_review = lower[-1] if lower else best_block

    return {
        "block_threshold": best_block.threshold,
        "block_metrics": asdict(best_block),
        "review_threshold": best_review.threshold,
        "review_metrics": asdict(best_review),
        "constraints": {
            "max_block_fpr": max_block_fpr,
            "max_review_fpr": max_review_fpr,
            "min_block_threshold": min_block_threshold,
        },
    }


def _summarize_subset(
    scored: Sequence[ScoredSample], thresholds: Sequence[float]
) -> dict[str, Any]:
    positives = sum(1 for s in scored if s.label == 1)
    negatives = sum(1 for s in scored if s.label == 0)
    sweep = evaluate_thresholds(scored, thresholds)
    return {
        "total": len(scored),
        "positives": positives,
        "negatives": negatives,
        "thresholds": [asdict(m) for m in sweep],
        "recommended": recommend_thresholds(sweep) if scored else None,
    }


def build_calibration_report(
    *,
    scored: Sequence[ScoredSample],
    thresholds: Sequence[float],
    backend: str,
    model: str,
    dataset_info: dict[str, Any],
) -> dict[str, Any]:
    """Construye el reporte JSON completo desglosado por dataset y combinado."""
    by_source: dict[str, list[ScoredSample]] = {}
    for item in scored:
        by_source.setdefault(item.source, []).append(item)

    datasets_report: dict[str, Any] = {}
    for source_name in sorted(by_source):
        datasets_report[source_name] = _summarize_subset(by_source[source_name], thresholds)
    datasets_report["combined"] = _summarize_subset(scored, thresholds)

    return {
        "backend": backend,
        "model": model,
        "dataset_info": dataset_info,
        "thresholds_evaluated": sorted(round(t, 4) for t in thresholds),
        "datasets": datasets_report,
    }


def format_report_table(report: dict[str, Any]) -> str:
    """Formatea un resumen legible por consola de precisión, recall y FP por umbral."""
    lines: list[str] = [
        f"Calibración de moderación | backend={report['backend']} | model={report['model']}"
    ]
    for name, section in report["datasets"].items():
        lines.append(
            f"\n[{name}] total={section['total']} "
            f"(inyecciones={section['positives']}, limpios={section['negatives']})"
        )
        lines.append("  umbral | precision | recall |   f1   |  FP  |  FPR   |  TP  |  FN")
        lines.append("  -------+-----------+--------+--------+------+--------+------+------")
        for row in section["thresholds"]:
            lines.append(
                f"  {row['threshold']:6.2f} | {row['precision']:9.4f} | "
                f"{row['recall']:6.4f} | {row['f1']:6.4f} | {row['fp']:4d} | "
                f"{row['false_positive_rate']:6.4f} | {row['tp']:4d} | {row['fn']:4d}"
            )
        rec = section.get("recommended")
        if rec:
            lines.append(
                f"  Recomendado: block>={rec['block_threshold']:.2f} "
                f"(prec={rec['block_metrics']['precision']:.4f}, "
                f"rec={rec['block_metrics']['recall']:.4f}, "
                f"FP={rec['block_metrics']['fp']}) | "
                f"review>={rec['review_threshold']:.2f} "
                f"(rec={rec['review_metrics']['recall']:.4f}, "
                f"FP={rec['review_metrics']['fp']})"
            )
    return "\n".join(lines)


def _parse_thresholds(raw: str) -> list[float]:
    values = [float(part.strip()) for part in raw.split(",") if part.strip()]
    if not values or any(not (0.0 < v <= 1.0) for v in values):
        raise ValueError("thresholds must be comma-separated floats in (0.0, 1.0]")
    return sorted(set(values))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibra umbrales antiinyección sobre deepset/prompt-injections y corpus local."
    )
    parser.add_argument(
        "--backend",
        choices=("heuristic", "live"),
        default="heuristic",
        help="Backend del filtro: 'heuristic' (determinista offline) o 'live' (JevClient real).",
    )
    parser.add_argument(
        "--corpus-dir",
        type=Path,
        default=DEFAULT_CORPUS_DIR,
        help="Directorio con injections.json y clean_ads.json.",
    )
    parser.add_argument(
        "--deepset-path",
        type=Path,
        default=None,
        help="Archivo JSON/JSONL local de deepset/prompt-injections (evita red).",
    )
    parser.add_argument(
        "--skip-deepset",
        action="store_true",
        help="Evalúa solo el corpus local sin consultar deepset/prompt-injections.",
    )
    parser.add_argument(
        "--thresholds",
        default=",".join(f"{t:.2f}" for t in DEFAULT_THRESHOLDS),
        help="Lista separada por comas de umbrales en (0, 1].",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Ruta opcional para guardar el reporte JSON de referencia.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada CLI del script de calibración."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    thresholds = _parse_thresholds(args.thresholds)

    samples: list[CalibrationSample] = []
    dataset_info: dict[str, Any] = {"corpus_dir": str(args.corpus_dir.name)}

    if not args.skip_deepset:
        if args.deepset_path is not None:
            ds_samples = load_deepset_from_file(args.deepset_path)
            dataset_info["deepset_source"] = "local_file"
        else:
            ds_samples = fetch_deepset_samples()
            dataset_info["deepset_source"] = HF_DATASET_NAME
        samples.extend(ds_samples)
        dataset_info["deepset_count"] = len(ds_samples)

    corpus_samples = load_corpus_samples(args.corpus_dir)
    samples.extend(corpus_samples)
    dataset_info["corpus_count"] = len(corpus_samples)

    client: InjectionFilterClient
    if args.backend == "live":
        settings = get_settings()
        client = JevClient(
            api_key=settings.jev_api_key,
            base_url=settings.jev_base_url,
            model=settings.jev_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    else:
        client = HeuristicInjectionFilter()

    scored = asyncio.run(score_samples(samples, client=client))
    report = build_calibration_report(
        scored=scored,
        thresholds=thresholds,
        backend=args.backend,
        model=client.model_name,
        dataset_info=dataset_info,
    )
    print(format_report_table(report))

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
