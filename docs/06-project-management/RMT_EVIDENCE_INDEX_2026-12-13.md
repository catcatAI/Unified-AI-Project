<!--
  FILE_PATH: docs/06-project-management/RMT_EVIDENCE_INDEX_2026-12-13.md
  FILE_TYPE: documentation (evidence index)
  PURPOSE: V0：RMT 相關數字的「數字→報告→預登記→adapter/config」索引，缺項標 unknown
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# RMT 證據索引（V0，2026-12-13）

> 目的：讓每個引用的數字能唯一追到報告與預登記，並把**不知道的欄位明確標成 unknown**，
> 而不是補一個看起來合理的值。本索引只涵蓋 RMT 這條線；專案其他部分
> （benchmark、對話、狀態矩陣）各有 `intelligence_report.json`、`STATUS_MATRIX` 等來源。
> **不重跑任何實驗。**

## 1. 欄位定義

| 欄位 | 意思 |
| --- | --- |
| 報告 | 產生數字的 JSON 路徑（`data/intelligence_reports/` 之下，除另有註明） |
| 預登記 | 跑之前寫定的文件（`docs/06-project-management/plans/`） |
| adapter | 權重來源；括號是已知的 SHA-256 前綴，`unknown` 表示沒記錄 |
| seed | probe 的隨機種子；訓練種子另記 |
| 證據狀態 | `tracked`（版控）、`local`（本機、未版控）、`lost`（已遺失） |

## 2. RMT 寫入／讀出／訓練目標

| ID | 配置 | 報告 | 預登記 | adapter | seed | 證據 |
| --- | --- | --- | --- | --- | --- | --- |
| H01 | round-robin 基線（empty_init=mem） | `state_accumulation_round_robin_repro_mem.json` | `RMT_ROUND_ROBIN_REPRO_PREREG_2026-12-12.md` | `adapter_slots4.pt`（unknown） | 20261206 | local |
| H01b | 同上但 empty_init=zeros（第一次重現失敗） | `state_accumulation_round_robin_repro.json` | 同上 | 同上 | 20261206 | local |
| H02 | content addressing（未訓練 key） | **lost**（`/tmp` 暫存） | `CONTENT_ADDRESS_PREREG_2026-12-01.md` | 同上 | 20261206 | lost |
| H03 | read-address 500 步 | `state_accumulation_read_address_v2.json` | `RMT_READ_ADDRESS_PREREG_2026-12-10.md` | `data/models/angela_read_address_v2`（unknown） | 20261206 | local |
| H04 | read-address 1500 步 | `state_accumulation_read_address_v3.json` | 同上 | `data/models/angela_read_address_v3`（unknown） | 20261206 | local |
| H05 | hard read | `state_accumulation_hard_read.json` | `RMT_HARD_READ_PREREG_2026-12-11.md` | H04 adapter | 20261206 | local |
| H06 | aux(bank) | `state_accumulation_aux_recon.json` | `RMT_AUX_RECON_PREREG_2026-12-11.md` | `data/models/angela_aux_recon`（unknown） | 20261206 | local |
| H07 | aux(write) | `state_accumulation_aux_write.json` | `RMT_AUX_WRITE_PREREG_2026-12-12.md` | `data/models/angela_aux_write`（unknown） | 20261206 | local |
| H08 | 位置重排 | `state_accumulation_recency_order.json` | `RMT_RECENCY_ORDER_PREREG_2026-12-12.md` | `adapter_slots4.pt`（unknown） | 20261206 | local |
| H09 | 年齡向量進內容 | `state_accumulation_recency.json` | `RMT_RECENCY_READ_PREREG_2026-12-12.md` | `data/models/angela_recency`（unknown） | 20261206 | local |
| H10 | 年齡進位址 key | `state_accumulation_version_read.json` | `RMT_VERSION_READ_PREREG_2026-12-13.md` | `data/models/angela_version_read`（unknown） | 20261206 | local |
| H11 | 只讀最新（原 adapter） | `state_accumulation_version_top1.json` | `RMT_VERSION_TOP1_PREREG_2026-12-13.md` | `adapter_slots4.pt`（unknown） | 20261206 | local |
| H11b | 只讀最新（masked adapter） | `state_accumulation_masked_read_top1.json` | `RMT_MASKED_READ_PREREG_2026-12-13.md` | `data/models/angela_masked_read`（unknown） | 20261206 | local |
| H12 | masked-read 正常讀取 | `state_accumulation_masked_read.json` | 同上 | 同上 | 20261206 | local |
| H13 | two-tier（hot2＋retrieval2） | `state_accumulation_two_tier.json` | `RMT_TWO_TIER_PREREG_2026-12-13.md` | `adapter_slots4.pt`（unknown） | 20261206 | local |
| H14 | two-tier＋store 去重 | `state_accumulation_two_tier_versioned.json` | `RMT_TWO_TIER_VERSIONED_PREREG_2026-12-13.md` | 同上 | 20261206 | local |
| H15 | 時態槽＋FIFO | `state_accumulation_temporal_slots.json` | `RMT_TEMPORAL_SLOTS_PREREG_2026-12-13.md` | 同上 | 20261206 | local |
| H16 | 相似度命中覆寫 | `state_accumulation_corr_hit.json` | `RMT_CORR_HIT_PREREG_2026-12-12.md` | 同上 | 20261206 | local |
| H17 | 唯讀提問／content key／後續 A/B | `state_accumulation_readonly_ask.json`、`state_accumulation_content_key.json`、`state_accumulation_read_address_v2_nowrite.json`、`..._v2_content.json` | `RMT_READ_ONLY_ASK_PREREG_2026-12-10.md`、`RMT_CONTENT_KEY_PREREG_2026-12-10.md`、`RMT_READ_ADDRESS_FOLLOWUP_PREREG_2026-12-11.md` | slots4／read-address v2 | 20261206 | local（配對的歷史臂多數在 `/tmp`，已 lost） |
| H18 | 2×2（hot × 去重 hot） | `state_accumulation_fact_h1_d0.json`、`..._h1_d1.json`、`..._two_tier.json`、`..._two_tier_versioned.json` | `RMT_FACTORIAL_PREREG_2026-12-13.md` | `adapter_slots4.pt`（unknown） | 20261206 | local |

## 3. Addressing probe（不同量尺，不得混入上表）

| ID | 方法 | 報告 | 預登記 | adapter | seed | 證據 |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | raw／中心化 mean、last | `rmt_addressing.json` | `CONTENT_ADDRESS_PREREG_2026-12-01.md` | `adapter_sweet.pt`（852066b4…2409eb8） | 20261201 | **tracked** |
| A02 | 線性 rank-16 投影 | `rmt_addressing_projection.json` | `RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md` | sweet＋feature dump | 訓練 0 | local |
| A03 | MLP-64／256 | `rmt_addressing_nonlinear.json` | `RMT_ADDRESSING_NONLINEAR_PREREG_2026-12-10.md` | 同上 | 訓練 0 | local |

## 4. 職務 probe

| ID | 版本 | 報告 | 預登記 | adapter | seed | 證據 |
| --- | --- | --- | --- | --- | --- | --- |
| D01 | v1 自由生成 | `duty_true_smoke.json` | `DUTY_CONTINUITY_PROBE_PREREG_2026-12-10.md` | sweet | 20261205 | local |
| D02 | v2 二選一 | `duty_true_mc.json` | `DUTY_CONTINUITY_PROBE_V2_PREREG_2026-12-10.md` | sweet | 20261205 | local |
| D03 | v3 公平上限 | `duty_true_mc_v3.json` | `DUTY_CONTINUITY_PROBE_V3_PREREG_2026-12-10.md` | sweet | 20261205 | local |

## 5. 缺項（明確 unknown，不補值）

| 缺項 | 影響 | 現況 |
| --- | --- | --- |
| adapter 的 SHA-256（除了 sweet） | 無法確認兩個報告是否用同一權重 | unknown |
| base model 的 hash／revision | 同上 | unknown |
| 每個報告的完整 CLI（部分在 prereg） | 無法逐字重建 | 部分 known |
| torch／transformers 版本 | 專案 .venv 為 torch 2.15.0+cu132；隔離 XPU venv 為 torch 2.14.1+xpu，2026-12-14 Arc B570 列舉與 gradient path 通過 | historical runs: unknown per run |
| 歷史對照臂（`/tmp`） | 無 A/B 的配對數字 | lost |
| 原始 `rmt_addressing` 舊表格（90/120 等） | 不可重現，已加更正註記 | superseded |

## 6. 使用規則

- 引用數字時必須同時寫 ID 與報告路徑；缺任一欄就標 unknown。
- `local` 的報告在乾淨 clone 不存在；不可把它當成可重驗的 CI 證據。
- 不同量尺（R1–R6／addressing／duty）不得放進同一排名或相加。


## 7. 環境更新（2026-12-14）

- 專案 `.venv` 與隔離 `~/.venvs/angela-xpu` 是兩套不同環境，不可混為一談。
- 隔離環境的 Arc B570 XPU 與 gradient path 已重新驗證；這不會自動補足歷史 run 未記錄的 torch／driver 版本。
- 新實驗必須在 JSON 中保存完整 runtime 與權重 hash。
