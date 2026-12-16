# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L4-L5]
# =============================================================================
"""One-model state core: frozen Qwen3-0.6B + RMT memory, loaded from an adapter.

Implements the contract's ``CoreStep`` (ai_step / al_step / init_state /
weights_hash) on top of the trained ``QwenRMT`` wrapper. The state is the
written memory tensor; it is never put in the prompt and there is no second
model. ``al_step`` advances the SAME recurrence without external tokens by a
dt-conditioned decay toward the initial memory anchors (this is a designed
mechanism, not a learned one — recorded honestly).

Model kind ``qwen_rmt`` is shared by both entry points; ``weights_hash`` is the
sha256 of the adapter file, so a state saved by these weights is refused by a
different adapter (contract R1/R3/R5).
"""

from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, cast

from ai.core.core_state import CoreState, CoreStateInvalid


class QwenRMTStep:
    """CoreStep implementation backed by a single Qwen+RMT weights file."""

    model_kind = "qwen_rmt"
    #: ai_step returns a NEW CoreState instead of mutating the input.
    state_update_mode = "replacement"

    def __init__(
        self,
        adapter_path: os.PathLike[str] | str,
        base_path: os.PathLike[str] | str,
        *,
        device: str = "cpu",
        al_tau_s: float = 10800.0,  # 3h: T5 8/12 -> 6/12 (measured, not learned)
        scripts_dir: Optional[os.PathLike[str] | str] = None,
    ) -> None:
        adapter = Path(adapter_path)
        if not adapter.is_file():
            raise FileNotFoundError(f"adapter not found: {adapter}")
        if not (al_tau_s > 0 and math.isfinite(al_tau_s)):
            raise ValueError("al_tau_s must be finite and > 0")

        import torch

        torch.manual_seed(0)
        from peft import LoraConfig, get_peft_model
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if scripts_dir is None:
            scripts = Path(__file__).resolve().parents[3] / "scripts"
        else:
            scripts = Path(scripts_dir)
        import sys

        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        from train_qwen_rmt import QwenRMT  # noqa: WPS433

        base = AutoModelForCausalLM.from_pretrained(  # nosec B615 - local base path, not a Hub download
            str(base_path), dtype=torch.float32, trust_remote_code=True
        )
        base = cast(
            Any,
            get_peft_model(
                base,
                LoraConfig(
                    r=8,
                    lora_alpha=16,
                    target_modules=["q_proj", "v_proj"],
                    task_type="CAUSAL_LM",
                ),
            ),
        )
        payload = torch.load(adapter, map_location="cpu", weights_only=True)
        model = QwenRMT(base, int(payload.get("memory", 32)))
        model.load_state_dict(payload["state_dict"], strict=False)
        model = model.to(torch.device(device))
        model.eval()

        self._torch = torch
        self._model = model
        self._tok = AutoTokenizer.from_pretrained(  # nosec B615 - local base path
            str(base_path), trust_remote_code=True
        )
        self.memory = int(payload.get("memory", 32))
        self.hidden = int(base.config.hidden_size)
        self.device = str(device)
        self.al_tau_s = float(al_tau_s)
        self._hash = "sha256:" + hashlib.sha256(adapter.read_bytes()).hexdigest()
        self._anchors = (
            model.mem.detach().to(torch.device(device)).clone()
        )  # initial state (R5 reset target)

    def weights_hash(self) -> str:
        return self._hash

    # -- tokenizer helpers --------------------------------------------------

    def encode(self, text: str):
        return self._tok.encode(text, add_special_tokens=False)

    @property
    def start_id(self) -> int:
        token_id = self._tok.convert_tokens_to_ids("<|im_start|>")
        return int(token_id[0]) if isinstance(token_id, list) else int(token_id)

    @property
    def eos_id(self) -> int:
        token_id = self._tok.convert_tokens_to_ids("<|im_end|>")
        return int(token_id[0]) if isinstance(token_id, list) else int(token_id)

    def decode(self, ids, **kwargs) -> str:
        decoded = self._tok.decode(ids, skip_special_tokens=True, **kwargs)
        return decoded if isinstance(decoded, str) else "".join(decoded)

    # -- state --------------------------------------------------------------

    def state_tensors(self, batch_size: int) -> Dict[str, Any]:
        torch = self._torch
        return {"h": self._anchors.unsqueeze(0).expand(batch_size, -1, -1).contiguous().clone()}

    def init_state(
        self,
        batch_size: int = 1,
        *,
        user_id: str = "",
        session_id: str = "",
        born_at: Optional[str] = None,
    ) -> CoreState:
        return CoreState.create(
            model_kind=self.model_kind,
            weights_hash=self.weights_hash(),
            user_id=user_id,
            session_id=session_id,
            tensors=self.state_tensors(batch_size),
            now=born_at,
        )

    def export_state(self, state: CoreState) -> CoreState:
        """Detached numpy copy safe for ``CoreState.save`` (no autograd graph)."""
        tensors: Dict[str, Any] = {}
        for name, value in state.tensors.items():
            array = value
            if hasattr(array, "detach"):
                array = array.detach().to("cpu").numpy()
            tensors[name] = __import__("numpy").array(array, copy=True)
        return CoreState(
            schema_version=state.schema_version,
            model_kind=state.model_kind,
            weights_hash=state.weights_hash,
            user_id=state.user_id,
            session_id=state.session_id,
            born_at=state.born_at,
            last_update=state.last_update,
            ticks=state.ticks,
            last_dt_s=state.last_dt_s,
            state_version=state.state_version,
            tensors=tensors,
        )

    def attach_state(self, state: CoreState) -> CoreState:
        """Refuse a foreign state, then restore torch tensors for this core."""
        if state.model_kind != self.model_kind:
            raise CoreStateInvalid(f"state is {state.model_kind!r}, core is {self.model_kind!r}")
        if state.weights_hash != self.weights_hash():
            raise CoreStateInvalid(
                "state weights_hash does not match this adapter "
                f"({state.weights_hash[:19]}… != {self.weights_hash()[:19]}…)"
            )
        tensors: Dict[str, Any] = {}
        for name, value in state.tensors.items():
            tensors[name] = self._torch.as_tensor(
                __import__("numpy").asarray(value),
                dtype=self._torch.float32,
                device=self._torch.device(self.device),
            )
        return CoreState(
            schema_version=state.schema_version,
            model_kind=state.model_kind,
            weights_hash=state.weights_hash,
            user_id=state.user_id,
            session_id=state.session_id,
            born_at=state.born_at,
            last_update=state.last_update,
            ticks=state.ticks,
            last_dt_s=state.last_dt_s,
            state_version=state.state_version,
            tensors=tensors,
        )

    # -- the two contract entry points -------------------------------------

    def ai_step(self, tokens, state: CoreState) -> Tuple[Any, CoreState]:
        """External tokens present: ``(logits, updated_state)``."""
        torch = self._torch
        attached = self.attach_state(state)
        ids = torch.as_tensor(tokens, dtype=torch.long, device=self.device)
        if ids.dim() == 1:
            ids = ids.unsqueeze(0)
        with torch.no_grad():
            logits, new_h = self._model(ids[:, :-1], attached.tensors["h"])
        out = CoreState(
            schema_version=attached.schema_version,
            model_kind=attached.model_kind,
            weights_hash=attached.weights_hash,
            user_id=attached.user_id,
            session_id=attached.session_id,
            born_at=attached.born_at,
            last_update=attached.last_update,
            ticks=attached.ticks,
            last_dt_s=attached.last_dt_s,
            state_version=attached.state_version + 1,
            tensors={**attached.tensors, "h": new_h},
        )
        return logits, out

    def al_step(self, dt_s: float, state: CoreState) -> CoreState:
        """No external token: advance the SAME recurrence by ``dt_s``.

        Designed mechanism (not learned): the written memory relaxes toward
        the initial anchors with factor ``exp(-dt/tau)``. Zero/negative dt is
        the bitwise identity, as the contract requires.
        """
        torch = self._torch
        if not math.isfinite(dt_s):
            raise ValueError(f"dt_s must be finite, got {dt_s!r}")
        if dt_s <= 0:
            return state
        attached = self.attach_state(state)
        factor = math.exp(-float(dt_s) / self.al_tau_s)
        relaxed = factor * attached.tensors["h"] + (1.0 - factor) * self._anchors
        from datetime import datetime, timezone

        return CoreState(
            schema_version=attached.schema_version,
            model_kind=attached.model_kind,
            weights_hash=attached.weights_hash,
            user_id=attached.user_id,
            session_id=attached.session_id,
            born_at=attached.born_at,
            last_update=datetime.now(timezone.utc).isoformat(),
            ticks=attached.ticks + 1,
            last_dt_s=float(dt_s),
            state_version=attached.state_version + 1,
            tensors={**attached.tensors, "h": relaxed},
        )
