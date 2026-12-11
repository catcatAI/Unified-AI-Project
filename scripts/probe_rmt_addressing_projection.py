#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Read-only projection arms for RMT addressing (pre-registered 2026-12-10).

The question: is the query-side gap of Qwen RMT addressing closable by a
LINEAR map fitted on frozen hidden states, without touching the base model?

Three arms, all evaluated leave-one-session-out (LOSO):

  H1  query centering   subtract the other sessions' mean centred query key
  H2  query whitening   shrinkage PCA whitening of the same query keys
                        (rank 16/64/256, all reported -- no cherry-picking)
  H3  joint projection  learn P_w, P_q = I + AB^T (rank 16) with a symmetric
                        InfoNCE over the 4 facts of a session
  H4  MLP arms          the same objective with a residual 2-layer MLP
                        (hidden 64/256); the last layer starts at zero

The gates are the ones already registered in
CONTENT_ADDRESS_PREREG_2026-12-01.md §2.2 and are NOT relaxed:
  retell top-1 >= 0.90, mean cross-fact cos <= 0.50, query top-1 >= 0.75.

A shuffle control re-trains H3 with the fact labels permuted inside each
session; an arm whose shuffle reaches 0.50 is void.

Input is the raw unit key dump from
`probe_rmt_addressing.py --dump-features`; nothing here loads the model.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import torch
import torch.nn.functional as F

REPO = Path(__file__).resolve().parent.parent


def _normalize(x: torch.Tensor) -> torch.Tensor:
    return F.normalize(x, dim=-1)


def _loo_write_center(keys: torch.Tensor, held: int) -> torch.Tensor:
    """Mean of the OTHER sessions' w1 keys (same μ as probe_rmt_addressing)."""
    others = [keys[j] for j in range(keys.shape[0]) if j != held]
    return torch.cat(others, dim=0).mean(dim=0)


def _score(w1: torch.Tensor, w2: torch.Tensor, q: torch.Tensor) -> dict:
    """Top-1 retell / query and cross-fact cosine for one session."""
    facts = w1.shape[0]
    idx = torch.arange(facts)
    sim = w1 @ w2.T
    retell = int((sim.argmax(dim=1) == idx).sum())
    query = int(((q @ w1.T).argmax(dim=1) == idx).sum())
    cross = sim[~torch.eye(facts, dtype=torch.bool)]
    return {
        "retell": retell,
        "query": query,
        "n": facts,
        "cross_cos": float(cross.mean()),
    }


def _bootstrap_ci(values: list, *, n_boot: int = 10000, seed: int = 0) -> list:
    """95% percentile interval of the mean, resampling SESSIONS with replacement."""
    if not values:
        return []
    gen = torch.Generator().manual_seed(seed)
    x = torch.tensor(values, dtype=torch.float64)
    idx = torch.randint(0, len(values), (n_boot, len(values)), generator=gen)
    means = x[idx].mean(dim=1)
    lo, hi = torch.quantile(means, torch.tensor([0.025, 0.975], dtype=means.dtype))
    return [round(float(lo), 4), round(float(hi), 4)]


def _whiten_fit(x: torch.Tensor, lam: float, rank: int) -> tuple:
    """Shrinkage PCA whitening matrix from centred rows x [N, d]."""
    cov = x.T @ x / max(1, x.shape[0])
    vals, vecs = torch.linalg.eigh(cov)  # ascending
    vals = vals.flip(0)[:rank]
    vecs = vecs.flip(1)[:, :rank]
    mean = vals.mean().clamp_min(1e-8)
    vals = (1.0 - lam) * vals + lam * mean
    return vecs, (1.0 / vals.sqrt()).unsqueeze(0)


def _apply(x: torch.Tensor, a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    """x @ (I + a b^T)^T without materialising the d x d matrix."""
    return x + (x @ b.T) @ a.T


def _train_projection(
    w1: torch.Tensor, w2: torch.Tensor, q: torch.Tensor, *, rank: int, steps: int, shuffle: bool
) -> tuple:
    """Fit P_w, P_q = I + AB^T on one training set; returns (aw, bw, aq, bq).

    Negatives are the other facts of the SAME session, as pre-registered.
    """
    d = w1.shape[-1]
    sessions = w1.shape[0] // 4
    facts = 4
    torch.manual_seed(0)
    # A small in A and zero in B: P = I + AB^T is still ~identity at step 0,
    # but dB is non-zero (with A = B = 0 both gradients vanish and nothing
    # trains). Pre-registration carries the dated correction.
    aw = torch.randn(d, rank) * 0.01
    bw = torch.zeros(rank, d)
    aq = torch.randn(d, rank) * 0.01
    bq = torch.zeros(rank, d)
    for t in (aw, bw, aq, bq):
        t.requires_grad_(True)
    opt = torch.optim.Adam([aw, bw, aq, bq], lr=1e-3, weight_decay=1e-2)

    targets = torch.arange(facts).expand(sessions, facts)
    if shuffle:
        targets = torch.stack([torch.randperm(facts) for _ in range(sessions)])

    for _ in range(steps):
        opt.zero_grad()
        zw1 = _normalize(_apply(w1, aw, bw)).view(sessions, facts, d)
        zw2 = _normalize(_apply(w2, aw, bw)).view(sessions, facts, d)
        zq = _normalize(_apply(q, aq, bq)).view(sessions, facts, d)
        loss = 0.0
        for a, b in ((zq, zw1), (zq, zw2), (zw1, zw2)):
            logits = a @ b.transpose(1, 2) / 0.1
            loss = loss + F.cross_entropy(logits.reshape(-1, facts), targets.reshape(-1))
        loss.backward()
        opt.step()
    with torch.no_grad():
        return aw.detach(), bw.detach(), aq.detach(), bq.detach()


class _ResidualMLP(torch.nn.Module):
    """x + fc2(gelu(fc1(x))); fc2 starts at zero, so the arm starts at identity."""

    def __init__(self, d: int, hidden: int) -> None:
        super().__init__()
        self.fc1 = torch.nn.Linear(d, hidden)
        self.fc2 = torch.nn.Linear(hidden, d)
        torch.nn.init.zeros_(self.fc2.weight)
        torch.nn.init.zeros_(self.fc2.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.fc2(F.gelu(self.fc1(x)))


def _train_mlp(
    w1: torch.Tensor,
    w2: torch.Tensor,
    q: torch.Tensor,
    *,
    hidden: int,
    steps: int,
    shuffle: bool,
) -> tuple:
    """Same objective as _train_projection, but a 2-layer residual MLP."""
    d = w1.shape[-1]
    sessions = w1.shape[0] // 4
    facts = 4
    torch.manual_seed(0)
    mw, mq = _ResidualMLP(d, hidden), _ResidualMLP(d, hidden)
    opt = torch.optim.Adam(
        list(mw.parameters()) + list(mq.parameters()), lr=1e-3, weight_decay=1e-2
    )
    targets = torch.arange(facts).expand(sessions, facts)
    if shuffle:
        targets = torch.stack([torch.randperm(facts) for _ in range(sessions)])
    for _ in range(steps):
        opt.zero_grad()
        zw1 = _normalize(mw(w1)).view(sessions, facts, d)
        zw2 = _normalize(mw(w2)).view(sessions, facts, d)
        zq = _normalize(mq(q)).view(sessions, facts, d)
        loss = 0.0
        for a, b in ((zq, zw1), (zq, zw2), (zw1, zw2)):
            logits = a @ b.transpose(1, 2) / 0.1
            loss = loss + F.cross_entropy(logits.reshape(-1, facts), targets.reshape(-1))
        loss.backward()
        opt.step()
    mw.eval()
    mq.eval()
    return mw, mq


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", default="/tmp/opencode/rmt_keys.pt")
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--steps", type=int, default=400)
    p.add_argument("--whiten-lam", type=float, default=0.5)
    p.add_argument("--mlp-hidden", default="64,256", help="comma-separated hidden sizes")
    p.add_argument(
        "--mlp-shuffle",
        action="store_true",
        help="also run the shuffle control for every MLP arm (only needed when one passes)",
    )
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "rmt_addressing_projection.json"),
    )
    args = p.parse_args()

    began = time.time()
    dump = torch.load(args.features, map_location="cpu", weights_only=False)
    w1_all = dump["keys"]["w1_mean"]
    w2_all = dump["keys"]["w2_mean"]
    q_all = dump["keys"]["q_mean"]
    sessions = w1_all.shape[0]

    arms = {
        "identity": [],
        "H1_query_center": [],
        "H2_whiten_16": [],
        "H2_whiten_64": [],
        "H2_whiten_256": [],
        "H3_joint": [],
        "H3_joint_shuffle": [],
    }
    mlp_sizes = [int(x) for x in args.mlp_hidden.split(",") if x.strip()]
    for h in mlp_sizes:
        arms[f"MLP{h}_joint"] = []
        if args.mlp_shuffle:
            arms[f"MLP{h}_joint_shuffle"] = []

    for held in range(sessions):
        mu = _loo_write_center(w1_all, held)
        w1 = _normalize(w1_all[held] - mu)
        w2 = _normalize(w2_all[held] - mu)
        q = _normalize(q_all[held] - mu)
        arms["identity"].append(_score(w1, w2, q))

        # H1: query-side centering on top of the write centering.
        other_q = torch.cat([q_all[j] - mu for j in range(sessions) if j != held], dim=0)
        mu_q = _normalize(other_q).mean(dim=0)
        q_h1 = _normalize(q - mu_q)
        arms["H1_query_center"].append(_score(w1, w2, q_h1))

        # H2: whitening fitted on the other sessions' centred query keys.
        xq = torch.cat([_normalize(q_all[j] - mu) for j in range(sessions) if j != held], dim=0)
        xq = xq - xq.mean(dim=0)
        for rank in (16, 64, 256):
            vecs, scale = _whiten_fit(xq, args.whiten_lam, rank)
            q_h2 = _normalize(((q - xq.mean(dim=0)) @ vecs) * scale @ vecs.T)
            arms[f"H2_whiten_{rank}"].append(_score(w1, w2, q_h2))

        # H3: joint projection trained on the other sessions only.
        train_w1 = torch.cat([_normalize(w1_all[j] - mu) for j in range(sessions) if j != held])
        train_w2 = torch.cat([_normalize(w2_all[j] - mu) for j in range(sessions) if j != held])
        train_q = torch.cat([_normalize(q_all[j] - mu) for j in range(sessions) if j != held])
        for name, shuffle in (("H3_joint", False), ("H3_joint_shuffle", True)):
            aw, bw, aq, bq = _train_projection(
                train_w1, train_w2, train_q, rank=args.rank, steps=args.steps, shuffle=shuffle
            )
            with torch.no_grad():
                arms[name].append(
                    _score(
                        _normalize(_apply(w1, aw, bw)),
                        _normalize(_apply(w2, aw, bw)),
                        _normalize(_apply(q, aq, bq)),
                    )
                )

        for h in mlp_sizes:
            for shuffle in ([False, True] if args.mlp_shuffle else [False]):
                name = f"MLP{h}_joint" + ("_shuffle" if shuffle else "")
                mw, mq = _train_mlp(
                    train_w1, train_w2, train_q, hidden=h, steps=args.steps, shuffle=shuffle
                )
                with torch.no_grad():
                    arms[name].append(
                        _score(_normalize(mw(w1)), _normalize(mw(w2)), _normalize(mq(q)))
                    )

    report = {}
    for name, rows in arms.items():
        n = sum(r["n"] for r in rows)
        retell = sum(r["retell"] for r in rows) / n
        query = sum(r["query"] for r in rows) / n
        cross = sum(r["cross_cos"] for r in rows) / len(rows)
        per_session_retell = [r["retell"] / r["n"] for r in rows]
        per_session_query = [r["query"] / r["n"] for r in rows]
        report[name] = {
            "retell_top1": round(retell, 4),
            "query_top1": round(query, 4),
            "mean_cross_cos": round(cross, 4),
            "gates": {
                "retell_ge_0_90": retell >= 0.90,
                "cross_le_0_50": cross <= 0.50,
                "query_ge_0_75": query >= 0.75,
            },
            "passed": bool(retell >= 0.90 and cross <= 0.50 and query >= 0.75),
            # Session-level bootstrap: how much of the pass could be luck from
            # 60 sessions of 4 items each. A gate inside the interval is fragile.
            "bootstrap_95": {
                "retell": _bootstrap_ci(per_session_retell),
                "query": _bootstrap_ci(per_session_query),
            },
            "query_per_session_min": round(min(per_session_query), 4),
            "query_per_session_max": round(max(per_session_query), 4),
        }

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "features": args.features,
        "adapter": dump.get("adapter"),
        "seed": dump.get("seed"),
        "sessions": sessions,
        "facts_per_session": int(w1_all.shape[1]),
        "chance_top1": round(1.0 / w1_all.shape[1], 4),
        "split": "leave-one-session-out",
        "pre_registered": "docs/06-project-management/plans/RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md",
        "hyperparameters": {
            "rank": args.rank,
            "steps": args.steps,
            "whiten_lam": args.whiten_lam,
            "mlp_hidden": mlp_sizes,
            "loss": "symmetric InfoNCE, temperature 0.1",
            "optimizer": "Adam lr=1e-3 wd=1e-2",
        },
        "arms": report,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0 if any(v["passed"] for k, v in report.items() if not k.endswith("_shuffle")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
