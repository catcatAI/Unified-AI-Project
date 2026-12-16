<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-R1A2-PREREG-2026-12-16.md
  FILE_TYPE: research preregistration (R1-A2)
  PURPOSE: freeze the corrected text/schema baseline design after the R1-A ceiling, non-binding budget, candidate-order and length-bias findings
  STATUS: frozen before pilot
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
-->

# Model-Shell R1-A2 預註冊：修正後的 Text／Schema 受控基線（2026-12-16）

> **R1-A2／PROMPT-CONDITIONED TEXT EXPERIMENT／NO LATENT ARM**
>
> 前置：[MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)、
> [MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md](MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md)、
> [MODEL-SHELL-R1A-PREREG-2026-12-16.md](MODEL-SHELL-R1A-PREREG-2026-12-16.md)、
> [MODEL-SHELL-R1A-REPORT-2026-12-16.md](MODEL-SHELL-R1A-REPORT-2026-12-16.md)。
>
> 本輪修正 R1-A 的五個量測缺陷：天花板、候選位置不平衡、預算非約束、候選長度偏差、負控制先驗未量化。
> 這是同一個狹義研究問題（外部狀態表示能否被模型有效使用）的下一輪，不是持續性、跨 session 或 latent/native 的宣稱。

## 1. 研究問題

在相同事實集合、相同模型、相同 instruction、相同候選集、相同 ask 模板與相同評估器下：

1. 當任務難度提高到資訊臂不再全滿分時，text summary 與 schema 的候選排序是否有可重現差異？
2. 當 token budget 真正造成截斷時，utility 如何隨保留資訊量改變？
3. 在候選值長度固定的設計下，mean logprob 與 sum logprob 是否給出相同排名？

## 2. 從歷史證據沿用的修正

| R1-A 問題 | 歷史方法／證據 | 本輪修正 |
| --- | --- | --- |
| 三臂 8/8 天花板 | RMT／LRT 的單一 probe 常只報一個難度；R0 已要求 pilot 確認不全滿分也不全崩潰 | 7 個同 relation、相似 subject 的事實；target 在第 4 個位置；pilot 檢查 `1/4 ≤ T-full top1 ≤ 3/4` |
| gold index `[0,0,2,6,0]` | P5-F 與位置審計把 slot／位置當獨立因子；`probe_emergence_boundary.py` 有 rotation 控制；`train_pantry_selection.py` 有 row rotation | 分層排列：第 i 個 sample 的 gold 固定在 `i % 5`；同 sample 所有臂／預算共用同一順序；每個 seed 10 samples → 每個位置 2 次 |
| 64／128 都未觸頂 | RMT 容器審計量的是容量，不是有效資訊；P5-E 固定 slot 0 | 依實測長度選 **96／128**：96 會截斷 schema 與 full，128 只截斷 schema（summary 兩檔都完整） |
| mean logprob 與長度相關 +0.73～+0.89 | DUTY_CONTINUITY_PROBE_V2_PREREG 已用「長度正規化，避免短選項佔便宜」；RMT P3 用 mean logprob | **候選值固定長度**（同一 relation 的五個值 token 數相同）；mean 與 sum 同時報告，並要求兩者排名一致 |
| T-zero rank 2.25 非 chance | RMT 的 zero state 仍有 base prior；P2 的 zero_memory 也是 −15.89 而非均勻 | 增加 **T-mismatched**（同 7 事實、值錯置）與 T-irrelevant；三個負控制一起報告；T-zero 只當「語言先驗」估計，不當均勻 chance |
| 單 seed n=8 | RMT P2/P3 都是單 seed；R0 標為 D 類 | Pilot 另用 seed 20261220；正式 **3 seeds × 10 samples**，每 seed 獨立事實集 |
| 單一事實只寫 slot 0／控制退化 | P5-A 已定位為槽位佔用 | 本輪不接 RMT state；不涉及 slot。RC-12 標 N/A |

## 3. 固定條件

| 項目 | 固定值 |
| --- | --- |
| Repo | `/home/cxuo/文件/GitHub/Unified-AI-Project` |
| 模型 | `data/models/qwen3-0.6b`（Qwen3-0.6B base，不接 RMT adapter） |
| dtype／device | `bfloat16`／CPU |
| Instruction | `只根據下列事實回答，不要使用其他知識。` |
| Ask | `{target_subject} 的{target_relation}是什麼？` |
| Answer prefix | `答案：` |
| 事實數 | 7（1 目標＋6 干擾）；全部同一個 relation；目標在事實序列 index 3 |
| Subject | 同一 sample 內為相似字串（同 stem、不同尾），跨 sample 不重複 |
| 候選集 | 該 relation 的 5 個值；**同一 relation 內五個值的 token 數相同** |
| 干擾值 | 不含 gold；可重複使用非 gold 候選值 |
| Seed | Pilot 20261220；正式 20261216、20261217、20261218 |
| 生成 | greedy、`max_new_tokens=8`、EOS 停止；只診斷 |

### 3.1 Relation 與固定長度候選集（以專案 tokenizer 先量）

| Relation | 候選值（全部同長度） | 每個值的 token 數 |
| --- | --- | ---: |
| 最喜歡的顏色 | 紅色、藍色、綠色、黃色、橙色 | 2 |
| 出生的城市 | 東京、倫敦、羅馬、臺北、首爾 | 2 |
| 最喜歡的水果 | 香蕉、葡萄、芒果、西瓜、草莓 | 1 |

執行時仍會逐筆記錄實際 token IDs 與長度；若實測不符，該 sample 無效，不事後改候選集。

## 4. 六個研究臂

| 臂 | 狀態區塊 | 目的 |
| --- | --- | --- |
| **T-full** | 7 個事實的完整句子 | 正控制／主要文本臂 |
| **T-summary** | 同一組事實的短摘要 | 主要壓縮文本臂 |
| **S-schema** | 同一組事實的 JSON `s/r/v` | 主要 schema 臂 |
| **T-zero** | `事實：無。` | 語言先驗估計 |
| **T-irrelevant** | 7 個無關事實（不同 subject、relation 不等於目標） | 非空無關文本控制 |
| **T-mismatched** | 同 7 個事實的句子，但值在 subjects 間錯置（derangement；目標 subject 不得拿到 gold） | 綁定控制：有 gold 值但錯誤配對 |

- 所有臂共用同一 sample 的候選順序與 ask。
- T-irrelevant 與 T-full 使用相同模板與事實數；長度差照實報告。
- T-mismatched 保持同一組 subject 與值，只改配對；記錄 permutation。

## 5. 預算與截斷

- 預算定義在**狀態區塊**（事實表示）的 token 上限：**96、128**。
- 依 §3.1 的 7 事實實測：full 約 113、summary 約 93、schema 約 138 tokens。
- 超限處理：**整個事實從尾端刪除**，不切 token、不改模板；重建表示後再量。
- 記錄 `original_tokens`、`actual_tokens`、`retained_fact_ids`、`dropped_fact_ids`、`target_retained`。
- 若目標事實被刪除 → 該 record 的 utility 無效（仍保存，標 `target_lost=true`）。
- 截斷後各臂保留的事實數不同；因此預算比較是「固定上限下的效用」，**不是 matched information**。另做 `retained_count` 分層的敏感性分析。

## 6. 樣本與 seeds

| 階段 | Seed | Sample IDs | n | 用途 |
| --- | ---: | --- | ---: | --- |
| Pilot | 20261220 | 200–203 | 4 | 只校準任務難度與管線；不進正式分析 |
| 正式 | 20261216 | 0–9 | 10 | 正式探索 |
| 正式 | 20261217 | 0–9 | 10 | 正式探索 |
| 正式 | 20261218 | 0–9 | 10 | 正式探索 |

- 每個 sample 是獨立 fact／session；不同 seed 使用不同 subject 池與事實集。
- Pilot 與正式資料分開存放，不混合。
- 同一 sample 的重複推論不增加 n。

## 7. 指標

### 7.1 主要終點

- **Gold mean rank**（1 最好；chance 3），在 budget 128、資訊臂之間比較，並與 T-zero 對照。

### 7.2 次要終點

- Top-1 accuracy（chance 20%）。
- MRR、gold margin。
- Gold sum logprob（與 mean 排名一致性）。
- 在 budget 96 的重複分析。
- Retained fact count 與 utility 的關係。
- 自由生成 exact／contains／empty（只診斷）。
- 第一步 EOS 機率與 rank（只診斷）。

### 7.3 計分

- 只累積候選 value tokens，不含 EOS、不含 prompt。
- 同一 relation 的候選值 token 數固定，因此 mean 與 sum 只差一個常數；**若排名不一致，該 sample 無效**。
- Ties 用 competition rank；記錄 tie 數。

## 8. Pilot gates（n=4，必須全部通過才進正式）

| Gate | 條件 |
| --- | --- |
| **P1 正控制** | T-full top-1 ≥ 3/4、平均 rank ≤ 2.0、平均 gold score > T-zero |
| **P2 難度** | T-full top-1 在 1/4–3/4 之間（不是 4/4 天花板，也不是 0/4 崩潰） |
| **P3 負控制** | T-zero、T-irrelevant、T-mismatched 各自平均 rank ≥ 2.5 |
| **P4 預算真實** | 每個預算至少一臂被截斷、至少一臂未截斷；actual tokens ≤ budget |
| **P5 目標保留** | 所有 utility records 的 `target_retained=true` |
| **P6 長度校準** | 每個 sample 的候選 token 數相同；mean／sum rank 全部一致 |
| **P7 Manifest／重算** | 必要欄位完整；rank、margin 可由候選分數重算 |
| **P8 洩漏** | instruction＋question 不含 gold；ask prefix 不含 teach 句子 |

- 若 P2 因天花板失敗（4/4）：把事實數 7→9（增加同 relation 相似干擾），重跑 pilot；最多一次。
- 若 P2 因崩潰失敗（0/4）：把事實數 7→5，重跑 pilot；最多一次。
- 若 P1 失敗：先檢查 prompt／chat 格式／候選 continuation；最多一次。
- 最多兩輪 pilot；仍失敗 → 停止，定位問題，不硬跑正式。

## 9. 正式 gates（n=30）

| Gate | 條件 |
| --- | --- |
| **F1 Pilot 有效性** | Pilot gates 在正式配置上仍成立 |
| **F2 正控制** | T-full top-1 ≥ 21/30（70%）、平均 rank ≤ 2.0 |
| **F3 負控制** | T-zero、T-irrelevant、T-mismatched 平均 rank ≥ 2.5 |
| **F4 配對分離** | T-full − T-zero 與 T-full − T-mismatched 的 paired bootstrap 95% 區間下界 > 0（依 session 重抽） |
| **F5 Seed 一致性** | 三個 seed 的 T-full − T-zero 方向都為正 |
| **F6 預算效應** | 96 至少一臂截斷；報告 96 vs 128 的 utility 差與 retained count |
| **F7 Manifest** | 每筆欄位完整、可重算 |
| **F8 洩漏／身份** | 無 prompt 洩漏；模型／tokenizer／權重 hash 可核對 |

- F2 不過且負控制有效 → 任務太難或管線無效，標 INVALID，不判表示失敗。
- F3 不過 → 先解釋先驗，不判表示失敗。
- 只有 F1–F8 全過才做主要分析。

## 10. 分析

- 逐題表：sample × seed × arm × budget 的 rank、top1、margin、gold mean／sum。
- 每個 seed 的分臂摘要與 pooled 30-session 摘要。
- Paired bootstrap：依 session 重抽 10,000 次，seed 20261216；報告 95% 區間。
- 不做事後改主要終點、不挑最好 seed／arm。
- 天花板或地板出現時，如實報告「不可區分」，不排序。
- 所有 n=30 結果是探索性，不宣稱泛化。

## 11. 能回答與不能回答

**能回答**

- 在 7 事實、相似干擾、固定候選長度的任務上，text／schema 的讀取是否仍有差異。
- 真正截斷時，保留事實數與 utility 的關係。
- 負控制（zero／irrelevant／mismatched）各自的先驗大小。
- Mean vs sum 在固定長度候選下是否一致。

**不能回答**

- Latent／native injection（N/A）。
- 跨 session、跨程序、跨模型 continuity。
- 模型是否理解或具有一般記憶。
- RMT adapter 的能力。
- 任何「持續狀態」宣稱。

## 12. 停止規則

- 兩輪 pilot 後仍無效 → 停止並報告。
- 模型不可用、權重身份不可核對、資源不足 → 停止，不用替代模型。
- 正式執行中 device 錯誤、manifest 不完整、洩漏 → 停止或作廢該批。
- 完成 n=30 → 寫報告並停止；不升級到 n≥30 以外的規模，不進 R1-B。

## 13. 輸出

- Harness：`scripts/research/r1a2_representation_baseline.py`
- 測試：`tests/research/r1a2/test_r1a2_scoring.py`
- Pilot 資料：`data/intelligence_reports/r1a2/pilot/`
- 正式資料：`data/intelligence_reports/r1a2/formal/seed_<seed>/`
- Pilot 報告：`docs/06-project-management/MODEL-SHELL-R1A2-PILOT-2026-12-16.md`
- 正式報告：`docs/06-project-management/MODEL-SHELL-R1A2-REPORT-2026-12-16.md`

## 14. RC-12 與 latent 的明確狀態

- 本輪是無狀態 base model forward，不建立 RMT session，不使用 `slot_keys`／`slot_lru`／`_write_count`，所以 RC-12 不影響本輪；不修它。
- 本輪沒有 latent／native 注入。這是 **N/A**，不是負結果。R1-B gate 需要：真實 runtime tensor 注入、decoder 在 held-out 高於 random／zero、可審計注入路徑；三項都未具備。
