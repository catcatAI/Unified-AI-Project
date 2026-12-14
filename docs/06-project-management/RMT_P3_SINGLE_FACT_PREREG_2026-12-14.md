<!--
  FILE_PATH: docs/06-project-management/RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md
  FILE_TYPE: research preregistration
  PURPOSE: P3 single-fact identifiability (candidate ranking before free generation)
  STATUS: frozen before execution
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P3 單事實辨識性預註冊（2026-12-14）

依據 `RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md` §P3，接續 P2（初始化非主要解釋）。

## 1. 研究問題

單一事實寫入 state 後，模型能否**區分候選值**？也就是：正確值的 teacher-forced 值 token 機率是否高於同關係的其他值？

這一層只問「資訊能否被辨識」，不要求自由生成。

## 2. 固定條件

| 項目 | 值 |
|---|---|
| Adapter | data/models/angela_key_channel/adapter.pt（SHA-256 寫入 JSON） |
| Base | data/models/qwen3-0.6b |
| 每樣本事實數 | 1 |
| Samples | 8（seed 20261214） |
| memory / slots | 32 / 4 |
| slot rule / key channel | round_robin / true |
| read_address / hard_read | false / false |
| empty_init | zeros（P2 裁決：初始化非主要解釋；固定一值，不再 A/B） |
| device | xpu |
| max_gen | 24 |
| 候選集合 | 該關係在 ATTRS 的全部 5 個值（固定順序，gold 一定在內） |

## 3. 分臂

| 臂 | state |
|---|---|
| zero_memory | 全零 |
| full_memory | 完整（單一事實寫入後） |
| oracle_raw | 只保留寫入槽，其餘歸零 |
| random_slot | 只保留一個確定性的錯誤槽 |

## 4. 指標

每臂、每樣本記錄：

- 候選排序：gold rank（1–5，平手以嚴格較高分者計）、top-1 是否為 gold、margin = gold − 最佳非 gold、五個候選各自的 mean logprob 與 token 數。
- 自由生成：exact match、contains、空輸出、token 數、停止原因。
- state：nonzero_slots、state_norm、state_norm_ratio_vs_full。

只計值 token，不含 EOS（P1 契約）。

## 5. 判讀規則（先固定）

基準：隨機 top-1 = 20%（5 選 1）、平均 rank = 3。

- full 的 top-1 與 rank 明顯優於 zero（zero 應接近隨機）：state 至少提供可辨識的值資訊。
- full 明顯優於 random_slot：正確槽位的內容有貢獻（仍受 F1 量級限制）。
- full 接近隨機：state／讀取路徑未提供可辨識資訊 → 進 P4 檢查訓練與表示，不先修生成器。
- full 可辨識但 free generation 仍低：生成／解碼是下一個獨立問題。
- oracle_raw 若仍低：不能歸咎於槽位選擇。

n=8：只報描述性結果與逐樣本資料，不報 p 值、不宣稱泛化。

## 6. 已知混淆（照實記錄）

F1 量級、F3 EOS 語義（本實驗答案不加 EOS）、F6 生成異常、F7 歸零 OOD、單一 Adapter／seed。

## 7. 輸出

data/intelligence_reports/rmt_single_fact_ranking_2026-12-14.json（不覆寫任何歷史檔）。
