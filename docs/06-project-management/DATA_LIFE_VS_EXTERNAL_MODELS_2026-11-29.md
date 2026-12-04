<!--
  FILE_PATH: docs/06-project-management/DATA_LIFE_VS_EXTERNAL_MODELS_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 最新 Qwen+RMT 模型在「數據生命」三層上相對於外部 AI 模型有什麼、為此放棄什麼
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 數據生命：這個模型有什麼、相對於外部模型、為此放了什麼

> 「數據生命」在本專案有三層正式定義（`DATA_LIFE_AND_PROJECT_STATUS_REPORT`
> §3）：**資料生命週期 / 模型研究證據 / 系統生命狀態**。三者不能互相冒名。本文只講最新模型（Qwen3-0.6B +
> RMT，v2 adapter `adapter_fact_v2.pt`，封裝為
> `QwenRMTStep`）相對外部 AI 模型的位置，以及為此做的取捨。

## 1. 一句話

這個模型在數據生命上的**獨特之處**不是「比外部模型更會記」，而是**把跨回合 state 做成模型自己擁有、可持久化、可拒絕、可消融的一份張量**，且經過存/載/重啟驗證。代價是：通用語言能力、泛化、外部競賽分數都明顯落後。

## 2. 三層對照

| 層                  | 本模型                                                                                                                                                                                                                                                                            | 外部 AI 模型（Qwen2.5-1.5B / GPT 類）                                                                                                         |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| **1. 資料生命週期** | 有雛型：state 用 `CoreState.save/load` 原子寫入、per-session 目錄、`weights_hash` 不符拒絕、跨進程 restart 可由 core logits 重答（`qwen_rmt_contract.json` T4；`qwen_rmt_cross_turn.json` 8/12 vs 0/12）。**但** adapter/報告還不在 `data/artifact_manifest.json` critical list。 | 一般靠 KV cache／上下文／RAG／外部記憶庫；state 不必然是模型自己擁有、也不一定可消融與 hash 綁定。大語料與版本化資料平台成熟得多。            |
| **2. 模型研究證據** | 較強：真/零/隨機/no-state 四臂、no-state 對照 0–2/30、留出關係句式 28/30、 Tau 掃描有梯度、如實記「al_step 非學得」、核心分不偷偷改。                                                                                                                                             | 外部分數高（本地 LLM 同題 math 67.5／knowledge 73.3／code 90%），但**答案由誰產生**通常不看；本專案用 `provenance_census` 追到 `produced=0`。 |
| **3. 系統生命狀態** | **沒有連接**：`QwenRMTStep` 不在 `core/life/*`、`services/`、`api/` 任何路徑；沒接 HAM、DigitalLifeIntegrator、情緒/節律/生命週期。state 是模型記憶，不是 Angela 的控制狀態。                                                                                                     | 外部模型本身也沒有 Angela 這種生命狀態機；這一層是專案特有，不是模型間可比項。                                                                |

## 3. 相對於外部模型，真正「多出來」的東西

1. **state 在權重裡，不在 prompt、不是 KV cache**（R2）。
2. **因果可證**：拿掉 state 就答不出來（no-state 對照 0/12–2/30），不是靠語言先驗。
3. **持久化與拒絕**：R3 原子寫入、`weights_hash`
   綁定、kind/hash 不符拒絕，且有 T4 跨進程 restart 與 T5 時間維度（τ 校準 8/12→6/12）。
4. **誠實歸屬**：答案由 core logits 自己解碼，明確記
   `counted_in_intelligence_score=false`，不冒充表層或外部 LLM。

## 4. 為「數據生命」放棄了什麼（如實）

| 放棄                       | 原因                                                                                                                                          | 證據                                                             |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| 通用語言能力               | base 凍結、只訓 LoRA r=8 + mem；為了讓 state 可訓練、可消融                                                                                   | 答案重複（「巴黎巴黎」「紅紅色的」）；自然對話僅小集合           |
| 泛化／通用記憶             | 寫入監督只針對合成 fact 與有限關係族                                                                                                          | 留出關係句式 28/30，但仍非通用；tau 是設計不是學得               |
| 全域聊天路徑整合           | `stateful_runtime` 是 hash-bucket 佔位 tokenizer、故意不寫回覆；硬接會餵垃圾 token 並把表層答案冒名 core                                      | §10；`stateful_runtime.py` 模組說明                              |
| 對外核心分從 0.00 變成非零 | 要計入就須改 benchmark details 與量測定義，是人為決定                                                                                         | §10.1；`report_intelligence.py` 只認 details 的 backend+passed   |
| 大規模語料／參數           | 資源有限（15GB RAM、XPU 不穩）                                                                                                                | 477k sessions/206M tokens；0.6B base                             |
| 完整資料生命週期           | P0 缺口：HAM/checkpoint/benchmark 未進統一 manifest、retention trace 未暴露；新 adapter 已補進（見 §6）。**2026-12-04 更新：已補齊**，見下 §8 | `MODEL_AND_LLM_PROGRESS` §6；`gen_artifact_manifest.py` CRITICAL |

## 5. 因此不能說 / 可以說

- **不能說**：「這個模型比 GPT 更會記、數據生命更完整」——外部在大語料、版本化、記憶系統成熟得多。
- **不能說**：「核心分現在不是 0」——量測定義沒改，跨回合 probe 沒進 benchmark
  details。
- **可以說**：「在同一份權重裡，state 可持久化、可消融、可拒絕、可跨進程重啟後由模型自己講出答案；代價是通用能力明顯落後」。

## 6. 已補上的資料生命缺口（2026-11-29）

`scripts/gen_artifact_manifest.py` 的 CRITICAL 現在含：

- `data/artifacts/angela_qwen_rmt_fact_para_adapter/adapter.pt`（現行 v2）
- `data/intelligence_reports/qwen_rmt_fact_v2_paraphrase_verify.json`
- `data/intelligence_reports/qwen_rmt_contract.json`（T4/T5）
- `data/intelligence_reports/qwen_rmt_cross_turn.json`（跨回合 8/12 vs 0/12）

重建後：critical 12/12 present、manifest 267 筆、`--check` OK、
`check_fact_gates` 的 `data_lifecycle.*` 全 PASS，且「本地 v2
adapter」與「HF 上傳副本
`adapter_fact_v2.pt`」SHA-256 相同（`9a95b60c…bf48`）——本地等於已上傳，可被機械重驗。

這把新模型的資料生命從「文件雛型」升成「可機械守門」。仍剩下的 P0 缺口是 HAM/checkpoint/benchmark 全景統一 manifest 與 retention
trace（屬整個專案，不是這個模型專有）。

## 8. 資料生命 P0 補齊（2026-12-04）

本節更新 §4/§5 的 P0 缺口（原快照保留，以本節為準）：

| 原缺口                    | 補齊方式                                                                                                            | commit      |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------- | ----------- |
| benchmark/HAM 進 manifest | 統一 manifest 新增 `benchmark-result`（hash）與 `ham-memory-volatile`（可追溯、不 hash）namespace，附契約測試       | `09415093f` |
| 訓練入口 quarantine gate  | `_training_quarantine_pass()` 複用 GARDEN 單一守衛 definition，套到 ED3N continuous-learning；訓練紀錄帶 provenance | `9fc7aa1c3` |
| retention decision trace  | `HAMMemoryManager.get_retention_trace()`：metadata-only、bounded 200、`_prune_decision()` 單一來源                  | `fe2bfbd9f` |

checkpoint 本就以 `runtime-volatile` 條目收錄（hash 不門禁，但可追溯）。

**驗收**：`check_fact_gates` ALL PASS；CI 順序全量 11501 passed / 195 skipped /
0
failed。核心分 0.00/10 與研究 done_when 不變——以上屬工程可追溯性，不是能力宣稱。
