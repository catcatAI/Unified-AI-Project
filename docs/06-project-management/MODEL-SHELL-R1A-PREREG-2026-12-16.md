<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-R1A-PREREG-2026-12-16.md
  FILE_TYPE: research preregistration (R1-A)
  PURPOSE: freeze the R1-A measurement-pipeline positive control and text/schema matched-budget baseline before execution
  STATUS: frozen before execution
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
-->

# Model-Shell R1-A 預註冊：量測管線正控制與 Text／Schema 基線（2026-12-16）

> **R1-A ONLY／PROMPT-CONDITIONED TEXT EXPERIMENT／NO LATENT ARM**
>
> 本預註冊依 [MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)
> 與 [MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md](MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md) 的 R1-A 建議。
> 本輪只測「已提供狀態資訊後的讀取／候選排序」，不是 latent 注入，也不是跨 session／跨模型。

## 1. 研究問題

在相同事實集合、相同模型、相同 instruction、相同候選集、相同 ask 模板與相同評估器下：

1. text summary 與 schema 的候選值排序是否有可重現差異？
2. 量測管線的正控制（T-full 明顯優於 T-zero）是否成立？

第二題是放行條件：若正控制失敗，本輪判 **INVALID**，先修任務／評估器，不得判任何表示失敗。

## 2. 固定條件

| 項目 | 固定值 |
| --- | --- |
| Repo | `/home/cxuo/文件/GitHub/Unified-AI-Project` |
| 模型 | 本地 `data/models/qwen3-0.6b`（Qwen3-0.6B，base，不接 RMT adapter） |
| dtype／device | `bfloat16`，CPU（本機 project `.venv`；本輪不使用 XPU） |
| 權重／config／tokenizer | 執行時記錄 SHA-256；權重身分以 checkpoint 檔案為準 |
| Instruction | `只根據下列事實回答，不要使用其他知識。` |
| Ask 模板 | `{target_subject} 的{target_relation}是什麼？` |
| Answer prefix | `答案：` |
| 候選集 | 目標 relation 的全部 5 個值（固定值池），gold 一定在內 |
| 事實數 | 1 個目標事實＋2 個干擾事實＝3 個事實 |
| 干擾事實 | 不同 subject，且 relation 與目標 relation 不同 |
| Seed | `20261216` |
| 生成 | greedy，`max_new_tokens=8`，遇 EOS 停止；僅診斷 |

**為何是 3 個事實**：以本專案的 Qwen tokenizer 實測，4 個事實的 schema 為 70 tokens，超過 64 的預算；3 個事實的 full／summary／schema 分別約 41／31／52 tokens，全部能進 64 與 128 兩個預算檔。事實數在 64 與 128 之間保持一致，避免改變資訊內容。

**預算定義**：64／128 是**狀態區塊**（事實表示）的 token 上限，不是整個 prompt。Instruction、問題與 answer prefix 在五臂完全相同，不計入狀態預算，但會另外記錄總 token 數。

## 3. 五個研究臂

| 臂 | 狀態區塊 | 目的 |
| --- | --- | --- |
| **T-full** | 3 個事實的完整自然語言句子 | 正控制 |
| **T-summary** | 同一組事實的短摘要（`subject/relation=value`） | 主要文本臂 |
| **S-schema** | 同一組事實的 JSON（`s/r/v` 短欄位） | 主要 schema 臂 |
| **T-zero** | `事實：無。` | 負控制 |
| **T-irrelevant** | 3 個無關事實，使用與 T-full 相同模板 | 長度／非空文本控制 |

**資訊等價檢查**：T-full、T-summary、S-schema 必須都能重建同一組 `(subject, relation, value)`；S-schema 必須能 `json.loads` 並逐項比對。T-irrelevant 的三個事實不得與目標事實的 subject 或 relation 相同。

**長度匹配規則**：五臂都受同一個狀態預算上限；不截斷、不補白。實際 state-block token 數與 UTF-8 byte 數逐筆記錄。T-irrelevant 的長度若與 T-full 不同，照實報告差值，不用差值當效果解釋。

## 4. 樣本

- **乾跑**：n=4，sample IDs `100–103`（只判管線有效性）。
- **探索**：n=8，sample IDs `0–7`（與乾跑不重疊），單 seed。
- 每個 sample 是獨立的 fact／session：不同的目標 subject、relation、gold、干擾事實與候選順序。
- 同一 sample 的重複推論不增加 n；本輪每臂只跑一次。
- 候選順序以 `random.Random(seed + 1000 + sample_id)` 隨機化並記錄；gold index 逐題記錄。
- n=8 只作探索性描述，不報 p 值、不宣稱泛化。

## 5. 指標

### 5.1 主要終點

- **Gold mean rank**（1＝最好；chance 3）。
- **Top-1 accuracy**（chance 20%）。

計分方式：對每個候選值做 teacher-forced forward，只累積候選 value token 的 log-probability，**不含 EOS、不含 prompt tokens**。主要分數是候選 token 的**平均 log-probability**（length-normalized）。理由：候選值長度不同（1–3 tokens），平均可降低長度偏差；所有臂共用同一候選集與同一規則。

### 5.2 次要終點

- **Gold margin**：gold mean logprob − 最佳非 gold mean logprob。
- **MRR**：`1/rank`。
- **Sum log-probability**：與主要分數併報，避免平均把長候選低估。

### 5.3 診斷（不得替代主要終點）

- Free generation：exact、contains、empty、token 數、停止原因。
- 第一步 EOS 機率與 rank、分布熵。
- 每個候選的 token 數、總分、平均分。
- Candidate length 與分數／rank 的關係。
- Gold index（候選順序）與 top-1 的關係。

## 6. 有效性 gate（乾跑 n=4 必須全部通過）

| Gate | 條件 | 不通過時的判定 |
| --- | --- | --- |
| **V1 預算** | 五臂的 state-block tokens ≤ 該預算（64／128） | 該預算比較無效 |
| **V2 可評分** | 所有候選都有合法 continuation token IDs；無 NaN／Inf | 該 sample 無效 |
| **V3 正控制** | T-full：top-1 ≥ 3/4、平均 rank ≤ 2.0、gold mean logprob > T-zero 的 gold mean logprob | **INVALID**；修任務／評估器 |
| **V4 負控制** | T-zero 與 T-irrelevant：top-1 ≤ 1/4、平均 rank ≥ 2.5 | 控制不純或太難；先定位 |
| **V5 洩漏** | 問題＋instruction 不含 gold；ask prompt 不含 teach 句子 | 該輪作廢 |
| **V6 Manifest** | 每筆 sample×arm×budget 都有 §7 的必要欄位 | 該筆無效 |
| **V7 手算核對** | sample 0 的候選分數、gold rank、margin 能由 manifest 重算一致 | 評分器有 bug |

- 若 V1–V7 全過 → 自動進 n=8。
- 若乾跑暴露問題 → 只修 isolated harness，最多兩輪；不碰受保護檔案。仍失敗則停在 INVALID，精確定位問題與修復建議，不包裝成研究否定。

## 7. 每筆 manifest 的必要欄位

`run_id`、`sample_id`、`seed`、`arm`、`budget`、`target_fact`、`distractor_facts`、`fact_key`、`candidate_list`、`candidate_order_seed`、`gold_index`、`prompt`、`prompt_sha256`、`prompt_token_count`、`state_block_token_count`、`state_bytes`、`model_identity`、`tokenizer_identity`、`scoring_method`、每個候選的 `text/token_ids/token_count/sum_logprob/mean_logprob/rank`、`gold_rank`、`top1`、`margin`、`mrr`、`eos_diagnostics`、`free_generation`、`timestamp`。

## 8. 分析

- 逐題表：每個 sample × arm × budget 的 gold rank、top-1、margin、gold mean logprob。
- 分臂 × 預算摘要：n、top-1 x/n、平均 rank、MRR、平均 margin、平均 gold score。
- Chance baseline：top-1 20%、平均 rank 3、MRR 約 0.4567。
- 配對差值：T-full−T-zero、T-summary−T-zero、S-schema−T-zero、T-irrelevant−T-zero、T-summary−T-full、S-schema−T-full；n=8 用 paired bootstrap 95% 區間（10,000 次、seed 20261216），n=4 只列差值。
- 失敗個案逐題列出。
- 資源成本：wall time、peak RSS（若可取得）、每臂 forward 次數、平均序列長度。
- 限制：單一模型、單一 dtype／device、單 seed、合成事實、5 候選、3 事實。

## 9. 能回答與不能回答

**能回答**

- 在固定預算與固定資訊下，text summary 與 schema 的候選排序是否不同。
- 評估器是否有正控制；負控制是否接近 chance。
- 同一候選集下，teacher-forced value-token likelihood 的實作是否正確。

**不能回答**

- latent／native injection 是否較好（本輪 N/A，不是負結果）。
- 跨模型、跨 session、跨程序的功能連續性。
- 模型是否「理解」或是否具有一般記憶能力。
- 任何 RMT state 的能力（本輪不接 RMT adapter）。

## 10. 停止規則

- 正控制 V3 失敗 → 停止，修 harness；最多兩輪。
- 任何預算下 V1 失敗 → 該預算比較標「未完成」，不刪除條件、不換模型。
- 資源不足或模型不可用 → 停在明確阻塞，不用假模型。
- n=8 完成且資料完整 → 寫報告並停止，不升級 n≥30，不進 R1-B。

## 11. 輸出

- Harness：`scripts/research/r1a_representation_baseline.py`
- 單元測試：`tests/research/r1a/test_r1a_scoring.py`
- 原始 manifest／摘要：`data/intelligence_reports/r1a/`（gitignored）
- 報告：`docs/06-project-management/MODEL-SHELL-R1A-REPORT-2026-12-16.md`

## 12. 與 RC-12 的關係

本輪不建立 RMT session、不使用 `slot_keys`／`slot_lru`／`_write_count`，每次 forward 都是無狀態的 base model。因此 RC-12 的多-session metadata 共享**不影響**本輪；本輪不修它，也不把它當成 R1-A 的阻塞。
