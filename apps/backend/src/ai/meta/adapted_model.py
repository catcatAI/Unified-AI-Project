# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Adapted-model score — a SIBLING of the intelligence core, never the core.

Why this exists
---------------
The project's ONLY intelligence definition (`ai.meta.intelligence`) has a
口径 split that made "core score" permanently 0 for a misleading reason:

* ``CORE_BACKENDS`` already contains ``qwen`` (an LLM counts as a core backend);
* but ``report_intelligence._core_from_census`` credits only
  ``{neural, snn, llm}`` and ``_core_from_probe`` only ``{snn, ed3n, tok}``;
* so a Qwen-based, locally *modified* model is a "core backend" by name but
  never credited in the number. The 0 then reads as "nothing was done", which
  is wrong: it is a definition mismatch, not an absence of work.

This module defines a SEPARATE score class for "take a pretrained model and
modify it" (LoRA + RMT memory, etc.). It reuses the SAME external anchors and
the SAME integrity gate as the core definition, so the pass lines are still
derived from published benchmarks, never hand-set. It is reported next to the
core score, never substituted for it.

Red lines
---------
* An adapted-model score is NOT intelligence-core credit. It must never be
  written into ``core_scores`` or used to raise the published core score.
* A correct answer from routing/template/retrieval does not count here either.
* The measurement must pass the same integrity gate as the core definition.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ai.meta.intelligence import DIMENSIONS, Anchor, Integrity, pass_line

SCORE_CLASS = "adapted-model"
CORE_CLASS = "core"
SYSTEM_CLASS = "system"

#: Measurement provenance that is NOT core-produced answer generation.
NON_ADAPTED_SOURCES = frozenset(
    {"template", "rule", "retrieval", "lookup", "deterministic", "memory", "route"}
)


@dataclass(frozen=True)
class AdaptedDimension:
    """One capability of a locally modified pretrained model."""

    id: str
    name: str
    #: The command that produces the measured value (0-1).
    command: str
    #: External anchor; the pass line is derived via the core definition's
    #: ``pass_line`` (R1/R2/R3), never typed here.
    anchor: Anchor
    #: What the measurement must show to be admissible.
    admissibility: str
    #: Honest caveat (e.g. small fixed value set, fabricated entities).
    caveat: str = ""

    @property
    def threshold(self) -> Tuple[float, str]:
        return pass_line(self.anchor)


#: The three suites the gate adapter was actually measured on. These reuse
#: the SAME anchors as the core definition (facts=MMLU, math=GSM8K, tools=BFCL)
#: so the pass lines are comparable in kind, not hand-picked to be passable.
DIMENSIONS_ADAPTED: Tuple[AdaptedDimension, ...] = (
    AdaptedDimension(
        id="facts_adapted",
        name="事實（改裝模型）",
        command="python scripts/verify_qwen_rmt_gate.py --device cpu",
        anchor=next(d.anchor for d in DIMENSIONS if d.id == "facts" and d.anchor is not None),
        admissibility="答案由改裝後核心的 logits 解碼，非模板/檢索/查表",
        caveat="知識題 15 題；answers 由 Qwen base + LoRA + RMT state 產生",
    ),
    AdaptedDimension(
        id="math_adapted",
        name="數理（改裝模型）",
        command="python scripts/verify_qwen_rmt_gate.py --device cpu",
        anchor=next(d.anchor for d in DIMENSIONS if d.id == "math" and d.anchor is not None),
        admissibility="答案由改裝後核心的 logits 解碼，非確定性計算器",
        caveat="math 40 題；score_item 用與核心相同的評分函式",
    ),
    AdaptedDimension(
        id="tools_adapted",
        name="工具（改裝模型）",
        command="python scripts/verify_qwen_rmt_gate.py --device cpu",
        anchor=next(d.anchor for d in DIMENSIONS if d.id == "tools" and d.anchor is not None),
        admissibility="答案由改裝後核心的 logits 解碼，非外部工具",
        caveat="code 10 題；改裝模型無代碼生成能力時如實記 0",
    ),
)


def adapted_composite(measured: Dict[str, float], integrity: Integrity) -> Dict[str, object]:
    """Score the adapted-model class (0-10), undefined when integrity fails.

    ``measured`` maps dimension id to its 0-1 value. Only dimensions with a
    measured value contribute; a value is admitted only when the producer is
    the adapted core (caller guarantees this via ``admissible_source``).
    """
    counted: List[Tuple[str, float, float]] = []
    skipped: List[str] = []
    for dim in DIMENSIONS_ADAPTED:
        value = measured.get(dim.id)
        if value is None:
            skipped.append(f"{dim.id}(未量)")
            continue
        counted.append((dim.id, min(max(float(value), 0.0), 1.0), 1.0))
    if not counted:
        return {
            "score": None,
            "status": "undefined",
            "reason": "no adapted dimension was measured",
            "counted": [],
            "skipped": skipped,
            "class": SCORE_CLASS,
        }
    total_weight = sum(w for _id, _v, w in counted)
    weighted = sum(v * w for _id, v, w in counted) / (total_weight or 1.0)
    score = round(weighted * 10, 2)
    if not integrity.ok:
        return {
            "score": None,
            "status": "undefined",
            "reason": integrity.describe(),
            "counted": [(i, round(v, 4)) for i, v, _w in counted],
            "skipped": skipped,
            "class": SCORE_CLASS,
        }
    return {
        "score": score,
        "status": "defined",
        "counted": [(i, round(v, 4)) for i, v, _w in counted],
        "skipped": skipped,
        "class": SCORE_CLASS,
        "integrity": integrity.describe(),
        "is_core_score": False,
        "note": "改裝模型分數；不得冒充智能核心分或寫入 core_scores",
    }


__all__ = [
    "SCORE_CLASS",
    "CORE_CLASS",
    "SYSTEM_CLASS",
    "NON_ADAPTED_SOURCES",
    "DIMENSIONS_ADAPTED",
    "AdaptedDimension",
    "adapted_composite",
]
