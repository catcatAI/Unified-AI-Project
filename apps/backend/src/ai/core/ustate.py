# =============================================================================
# ANGELA-MATRIX: [L3] [βγδ] [B] [L2-L3]
# LAYER: state-container
# =============================================================================
"""Canonical (model-independent) state for SSCE experiment B.

This is NOT memory (it does not answer "what did the user say") and NOT
knowledge (it does not answer "what is true"). It is the durable, model-
independent description of WHO the individual is and WHAT it carries, so a
different cognitive engine can map it into its own Native State.

Schema follows Always-On Agents' six governance axes plus the SSCE charter:
  authority, scope, mutability, provenance, recoverability, actionability.
Every item carries source / confidence / timestamp / user_confirmed vs
model_inferred / contradiction / superseded -- so persistence can amplify
correct experience WITHOUT silently cementing errors (GPT's warning).

Pure stdlib + json: no import from ai.* model/memory/knowledge layers (the
layer-separation gate requires this).
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class UItem:
    """One durable item of the individual's canonical state."""

    key: str
    value: str
    source: str  # where it came from (authority)
    confidence: float = 1.0  # 0..1 (mutability / uncertainty)
    user_confirmed: bool = False
    model_inferred: bool = False
    contradiction: bool = False
    superseded: bool = False
    scope: str = "self"  # self | duty | user | environment
    actionability: str = "read"  # read | act | delegate
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    revision: int = 1

    def supersede(self, new_value: str, source: str, confidence: float = 1.0) -> "UItem":
        """Later value overrides earlier one; old item kept for audit."""
        self.superseded = True
        return UItem(
            key=self.key,
            value=new_value,
            source=source,
            confidence=confidence,
            user_confirmed=self.user_confirmed,
            scope=self.scope,
            actionability=self.actionability,
            revision=self.revision + 1,
        )


@dataclass
class UState:
    """The individual's canonical state, independent of any model."""

    identity: Dict[str, str] = field(default_factory=dict)  # who am I
    duties: List[UItem] = field(default_factory=list)  # what I am responsible for
    commitments: List[UItem] = field(default_factory=list)  # promises / standing intents
    recall: List[UItem] = field(default_factory=list)  # durable experience (not answers)
    schema_version: int = 1

    def put(self, bucket: str, item: UItem) -> None:
        target = getattr(self, bucket)
        # replace an existing non-superseded item with the same key
        for i, old in enumerate(target):
            if old.key == item.key and not old.superseded:
                target[i] = item
                return
        target.append(item)

    def active(self, bucket: str) -> List[UItem]:
        return [i for i in getattr(self, bucket) if not i.superseded]

    def contradict(self, bucket: str, key: str) -> bool:
        for i in self.active(bucket):
            if i.key == key:
                i.contradiction = True
                i.updated_at = time.time()
                return True
        return False

    def recoverable_items(self) -> List[UItem]:
        """Items with enough provenance to be mapped into a new engine."""
        out = []
        for bucket in ("duties", "commitments", "recall"):
            for i in self.active(bucket):
                if i.source and i.confidence > 0.0:
                    out.append(i)
        return out

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "identity": dict(self.identity),
            "duties": [asdict(i) for i in self.duties],
            "commitments": [asdict(i) for i in self.commitments],
            "recall": [asdict(i) for i in self.recall],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "UState":
        return cls(
            identity=dict(data.get("identity") or {}),
            duties=[UItem(**d) for d in data.get("duties", [])],
            commitments=[UItem(**d) for d in data.get("commitments", [])],
            recall=[UItem(**d) for d in data.get("recall", [])],
            schema_version=int(data.get("schema_version", 1)),
        )

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return path

    @classmethod
    def load(cls, path: Path) -> "UState":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


__all__ = ["UItem", "UState"]
