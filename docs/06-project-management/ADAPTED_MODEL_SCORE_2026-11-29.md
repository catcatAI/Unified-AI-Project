<!--
  FILE_PATH: docs/06-project-management/ADAPTED_MODEL_SCORE_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 新增「改裝模型分」類別、修正核心分口徑分裂缺陷、E1 smoke 結果
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 改裝模型分：修正「一堆 0」的口徑缺陷（2026-11-29）

## 1. 問題：核心分 0.00 的原因是口徑分裂，不是沒做事

查證 `ai/meta/intelligence.py` 與 `report_intelligence.py`：

| 定義                                 | 內容                                     | 結果                        |
| ------------------------------------ | ---------------------------------------- | --------------------------- |
| `CORE_BACKENDS`                      | **已含 `qwen`**                          | Qwen 在「後端歸屬」上算核心 |
| `_core_from_census` 的 `core_credit` | `{neural, snn, llm}`，**無 qwen**        | census 不算改裝模型         |
| `_core_from_probe`                   | 只認 `snn/ed3n/tok`                      | probe 不算改裝模型          |
| `report_intelligence` 核心分         | 只認 benchmark details 的 backend+passed | 改裝 adapter 不在 path → 0  |

所以「核心 0.00」同時被兩件事造成：(a) 答案確實由表層／verifier 產生（真實缺口），(b) 改裝模型在 census/probe 的計分口的徑分裂（定義缺陷）。過去把兩者混為一談，才會讓一堆 0 看起來像「做不完」。

## 2. 修正：新增改裝模型分（sibling，不是核心分）

新檔 `apps/backend/src/ai/meta/adapted_model.py`：

- **不改既有六維、不寫入 `core_scores`**（既有 gate 會擋，且不能冒名智能）。
- 復用核心定義的 `pass_line()`：外部錨點不變，門檻由 R1/R2/R3 推導，
  **沒有手訂**（facts 45%／math 61.1%／tools 54.2%）。
- 自己的誠實度門：65 題非空（non_vacuous）、真/零/隨機對照（sample_valid）、不同種子（consistent）——**不复用對話探針的 integrity**。
- 明確標 `is_core_score=False`、`class=adapted-model`。

`report_intelligence.py` 現在並列印：

```
=> 智能總分（核心）0.0/10
=> 改裝模型分（sibling，非核心）4.31/10
系統分 6.41/10 = 核心 0.0 + 表現層 — 系統分只供對照，不是智能
```

## 3. 改裝模型分怎麼算（2026-11-29 初始快照，**已被 §7 取代**）

> ⚠️ 本節是建立第三類分數時的歷史快照（4.31/10、gate adapter）。
> **現行值為 §7 的 4.94/10（sweet adapter）**，保留本節只為記錄方法由來。

資料來源（歷史）`qwen_rmt_gate_verify.json`（gate
adapter，不同種子、讀已存 adapter）：

| suite | 正確          | pass line | 判定 |
| ----- | ------------- | --------- | ---- |
| facts | 10/15 = 66.7% | 45%       | PASS |
| math  | 13/40 = 32.5% | 61.1%     | FAIL |
| tools | 3/10 = 30%    | 54.2%     | FAIL |

改裝模型分 **4.31/10**（平均 0.6667/0.325/0.3
×10）。這不是核心分、不是系統分，是第三個可量、可重跑、門檻来自外部基準的數字。核心分仍 0.00，定義沒動。

## 4. 既有缺陷修正清單

| 缺陷                                                  | 修正                                                                              |
| ----------------------------------------------------- | --------------------------------------------------------------------------------- |
| qwen 在 `CORE_BACKENDS` 但 census/probe 不計          | 新增改裝模型分，明確並列，不再讓它「在定義裡算核心、在分數裡消失」                |
| 門檻可能被手訂                                        | 復用 `pass_line()`，外部錨點推導，`check_intelligence_definition.py` violations=0 |
| 改裝分复用對話 integrity                              | 改用自有 integrity（65 題 + 對照 + 不同種子）                                     |
| 改寫 `intelligence_report.json` 讓 manifest hash 失效 | 重跑 `gen_artifact_manifest.py`（既有流程，非 bug）；`check_fact_gates` ALL PASS  |

## 5. E1 smoke（三種記憶機制）— 誠實結果

`scripts/probe_memory_mechanisms.py`（3 題 smoke）：

| 機制              | input tokens | latency  | 正確 |
| ----------------- | ------------ | -------- | ---- |
| A 完整歷史上下文  | 27.3         | 3.4s     | 3/3  |
| B 外部摘要（RAG） | 24.3         | 5.3s     | 3/3  |
| C 內部 RMT state  | **8.3**      | **8.6s** | 2/3  |

跑前登記：`C tokens < 60% A 且 C 正確 ≥ 70% A` →
**`supported: False`**。C 的 token 降到 30%（符合省上下文），但**延遲反而變高、正確率下降**。所以「內部狀態省下大半資源」目前**不成立**，如實記，不調門檻、不硬拗。

設計修正：原計畫用凍結 knowledge 題比記憶機制是錯的——那些題不需要記憶；改為 teach→recall 題（留出句式）才量得到。已寫在腳本 docstring。

## 6. 誠實限制

- 改裝模型分 4.31 仍低，且只 3 個 suite、小樣本。
- 核心分仍 0.00，**沒有被改裝分稀釋或取代**。
- E1 只是 3 題 smoke；放大前不宣稱任何「省資源」結論。
- 一律不改門檻、不自己出題冒充外部基準。

## 7. 2026-11-30 更新：甜蜜點 adapter 升為現行，改裝分 4.31→4.94

8 格甜蜜點掃描（DUTY_LIFE_PLAN §24）的跑前勝者 `f3_packed`
又通過完整兩面 gate，且**每一項都贏過前現行 `adapter_gate.pt`**：

|           | gate adapter | f3_packed（現行） |
| --------- | ------------ | ----------------- |
| fact 留出 | 26/30        | **29/30**         |
| 正式題    | 26/65        | **32/65**         |
| knowledge | 10/15        | 11/15             |
| math      | 13/40        | 18/40             |
| code      | 3/10         | 3/10              |

HF 現行改為 `adapter_sweet.pt`（SHA-256
`852066b4…eb8`，下載比對一致）；gate/fact_v2/fact/代號版皆 superseded。`report_intelligence`
的 `--adapted-report` 預設改指 `f3_packed_verify.json`。

改裝模型分 **4.31 → 4.94/10**（facts 0.733 / math 0.45 / tools
0.3）。核心分仍 0.00、系統分 6.41。R4 多筆共存仍 6/30（甜蜜點相對最佳，非已解決）。
