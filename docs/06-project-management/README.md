# Project Management

> **Version**: 7.5.0-dev | **Status**: Active Development (H5 complete, ~62%
> maturity)

This section covers project planning, status, and management for the **Angela AI
/ Unified AI Project** — a hybrid AGI ecosystem with closed-loop learning
architecture.

## Active Plan Files

All plans live in `docs/06-project-management/plans/`:

| Plan File                              | Focus                                                                               |
| -------------------------------------- | ----------------------------------------------------------------------------------- |
| `MASTER_CONSOLIDATED_PLAN.md`          | Consolidated master plan — version governance, security, modularization             |
| `MASTER_FINALIZATION_PLAN.md`          | Finalization roadmap                                                                |
| `ED3N_MATURITY_PLAN.md`                | ED3N external dictionary decoupling neural network — Phase 1-4 production-readiness |
| `GARDEN_MODEL_PLAN.md`                 | GARDEN-1G lightweight local model architecture                                      |
| `CARD_IMPORT_PIPELINE_PLAN.md`         | Card import pipeline (222+ cards from G-slot)                                       |
| `CARD_INTEGRATION_PLAN_REVIEW.md`      | Card integration audit/review                                                       |
| `ANGELA_CARD_INTEGRATION_PLAN.md`      | Angela card system integration                                                      |
| `ANGELA_LLM_SNN_ARCHITECTURE_PLAN.md`  | LLM + SNN hybrid architecture                                                       |
| `ANGELA_TRANSLATION_LEARNING_PLAN.md`  | Translation learning layer                                                          |
| `REPAIR_PLAN.md`                       | Systematic debt/security repair                                                     |
| `REMAINING_ISSUES_PLAN.md`             | Outstanding issues tracking                                                         |
| `TEST_RESTRUCTURE_PLAN.md`             | Test suite restructure                                                              |
| `PHASE6_NEXT_PLAN.md`                  | Phase 6 / next sprint planning                                                      |
| `PHASE_REVIEW.md` — `PHASE_REVIEW5.md` | Phase review reports (PR1-PR5)                                                      |
| `COMPREHENSIVE_AUDIT_REPORT.md`        | Full codebase audit (V1-V3)                                                         |
| `PLAN_REVIEW.md`                       | Cross-plan review                                                                   |

> 註：上表是歷史計畫索引；實際檔案位於
> `docs/09-archive/auto-archived-2026-08-11/`，不是 `plans/`。

## Model Shell / Continuous State Research

主入口：[MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)
（研究方向、術語、實驗設計與停止條件；**proposal，未實作、未驗證**）

- R0 證據盤點：[MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md](MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md)
- R1A 結果：[MODEL-SHELL-R1A-REPORT-2026-12-16.md](MODEL-SHELL-R1A-REPORT-2026-12-16.md)
- R1A2 結果（pilot）：[MODEL-SHELL-R1A2-PILOT-2026-12-16.md](MODEL-SHELL-R1A2-PILOT-2026-12-16.md)
- SSCE 研究章程：[SSCE_RESEARCH_CHARTER_2026-11-30.md](SSCE_RESEARCH_CHARTER_2026-11-30.md)

## Development Roadmap (H1-H9)

The project uses **H-level milestones** (not phases). Current status per
H-level:

| Level     | Focus                                                  | Status      | Score Target |
| --------- | ------------------------------------------------------ | ----------- | :----------: |
| **H1-H4** | HIGH vulnerability repair + test fixes                 | ✅ Complete |  51% → 55%   |
| **H5**    | Stub implementation (0 strict stubs left; 8,597 tests = 2026-10-20 snapshot) | ✅ Complete |  55% → 62%   |
| **H6**    | (Combined into H5/H7)                                  | —           |      —       |
| **H7**    | Long file refactoring (327 files >200 lines remain)    | 🔴 Active   |  62% → 68%   |
| **H7.1**  | Core documentation alignment (5 docs)                  | 🔴 Active   |  68% → 72%   |
| **H7.2**  | Deprecated archive cleanup                             | 🟡 Planned  |  72% → 73%   |
| **H8**    | Test quality (boundary/perf/coverage)                  | 🟡 Active   |  73% → 78%   |
| **H9**    | ANGELA-MATRIX annotation (435/743 files) + plugin docs | 🟡 Active   |  78% → 82%   |

> 2026-10-20 進度：H8 的「品質門」已補——CI 的五個門（black／isort／mypy／複雜度／type-ignore）本來全紅，已復綠；`apps/backend/tests/`
> 納入 lint 範圍；hold-out 一般化量測修正後成為 CI 常態門（`validate_holdout_gap.py --gate`）；測試數量有單一權威機制（`scripts/check_test_count.py`）。H9 的註解覆蓋 435/743。

> The numbers above were re-measured on 2026-10-20 (they used to be a 2026-08
> snapshot: 2,837 tests, 564 files, 204 stubs, 138 long files — every one of
> them stale by a wide margin).

## Active AI Systems

| System                   | Description                                                                                             | Status         |
| ------------------------ | ------------------------------------------------------------------------------------------------------- | -------------- |
| **ED3N**                 | External Dictionary Decoupling Neural Network — trie-based reflex + SNN spiking core, 4 phases complete | ✅ Phase 1-4   |
| **GARDEN-1G**            | Giant Associative Relation Decoupled Evolutionary Network — lightweight ~1GB local model                | ✅ Implemented |
| **Model Bus**            | Capability-based routing (greeting→ED3N, math→ED3N, knowledge→GARDEN, creative→cloud)                   | ✅ Wired       |
| **Query Classifier**     | 22 rules → 8 domains (REFLEX/GREETING/MATH/LOGIC/KNOWLEDGE/CREATIVE/COMMAND/UNKNOWN)                    | ✅ Active      |
| **Training Coordinator** | Domain ownership, deconfliction, reflex pattern sync                                                    | ✅ Active      |

## Current State

- **Version**: 7.5.0-dev — all version locations synchronized (enforced by
  `tests/test_version_consistency.py`)
- **Tests**: 8,597 passed / 112 skipped, 0 failed (full testpaths) — **2026-10-20
  historical snapshot, not current**
- **HIGH vulnerabilities**: 0 remaining (all repaired in H1-H4)
- **Modules**: 743 Python files (~211K lines), 0 stub modules
- **CI**: 7 workflows, `tests/unit/` integrated
- **Architecture**: ModuleManager hotplug system, HSP protocol, HAM memory,
  5-tier model scaling (ED3N→ECOSYSTEM)

## Key Metrics Dashboard

| Metric                   | Value                                           |
| ------------------------ | ----------------------------------------------- |
| Test count               | 8,597 passed / 112 skipped (2026-10-20 historical snapshot, not current) |
| Stub modules             | 0 remaining (0 STUB markers)                    |
| Empty except blocks      | 0 (remainder are intentional)                   |
| Files >200 lines         | 327 (target: 50 in H7)                          |
| Type annotation coverage | mypy budget 0 (locked, CI gate)                 |
| Version consistency      | enforced by `tests/test_version_consistency.py` |
| `import core` time       | ~0.5s (lazy imports)                            |

## Risk Management

Key technical risks currently tracked:

- **327 files >200 lines** — H7 refactoring in progress (neuroplasticity,
  endocrine, state_matrix, router)
- **Coverage ~64%** (measured 2026-10-08 by the gap-closure plan) — H8 adds
  boundary/perf/coverage gates
- **ANGELA-MATRIX annotation 435/743 files** — H9 continues the sweep
- **Test coverage gaps** — 309/504 source files still lack a dedicated test file
  (H8)

For detailed risk register see `MASTER_CONSOLIDATED_PLAN.md` (S/A/B/C/D/E task
hierarchy).


## Cross-repository research coordination

- [Three-repository research program and gated schedule](THREE_REPO_RESEARCH_PROGRAM_2026-12-14.md) — coordinates Unified-AI-Project, ACQJ and Mainspace while keeping their hypotheses, evidence and acceptance gates independent. This is a coordination document, not a replacement for each repository's authoritative plan.
