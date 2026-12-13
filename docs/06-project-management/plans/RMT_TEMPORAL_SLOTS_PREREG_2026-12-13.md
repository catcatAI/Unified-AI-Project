<!--
  FILE_PATH: docs/06-project-management/plans/RMT_TEMPORAL_SLOTS_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 槽位自帶時態：標籤區在容器內、FIFO 自動淘汰，能否縮小取捨面
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：容器內時態槽（2026-12-13）

> 使用者的描述先翻譯成實作，再跑。門檻沿用 `multi-fact-coexistence-r4`。

## 1. 描述 → 實作對齊

| 使用者的說法 | 實作 |
| --- | --- |
| 劃分的容器 | state bank：`slots × memory × d` |
| 時態槽 | 每個 slot 的 label area＝記憶向量的最後 `label_dims` 維 |
| 存入記憶 | 寫入 `written`（與現在相同） |
| 舊的自動掉出容器 | FIFO：選 label 最舊的 slot 覆寫（不是 LRU 清單、不是外部 store） |
| 標籤區寫入 | `dim -1 = t/(t+1)`（單調、有界、可從 state 反推），每次寫入更新 |
| 取捨變小 | 一個機制取代：模組級 LRU、外部 store、相似度門檻、版本 embedding |

關鍵差別：時間是**state 的一部分**（隨 state 存檔／載入），不是 process 裡的
buffer。這是之前 `slot_lru` 缺陷的直接修正。

## 2. 實驗 1（本輪：推論，不訓練）

先量「保留 1 維標籤＋FIFO」對基線的破壞有多大。若太貴，後面不必談。

- adapter：`adapter_slots4.pt`，30 samples，seed 20261206，CPU。
- 指令：`--slot-rule fifo --label-dims 1 --empty-init mem`。
- 對照：基線 R1 27／R2 27／R4 25／R6 10／CORR 1。
- **可繼續的門**：R1 ≥ 24 且 R4 ≥ 20。
- **停損**：R1 < 10 → 標籤區太具破壞性，不訓練。

## 3. 實驗 2（只有實驗 1 過才跑）

- 從 `adapter_slots4.pt` 訓練 500 步：`--slot-rule fifo --label-dims 1
  --empty-init mem`，讓模型學會讀標籤。
- probe 同配置。
- **成功**：CORR ≥ 15 且 R4 ≥ 20。
- **部分**：CORR ≥ 8。
- **失敗**：CORR ≤ 2。

## 4. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- 標籤佔用真實內容維度（1/1024），可能傷到值；實驗 1 就是量這個。
- 時間編碼是任意的（`t/(t+1)`）；模型是否能用它，只有訓練才知。
- 這是「縮小取捨面」的假設，不是保證；負結果照實記。
- 核心分不變。

## 5. 結果（2026-12-13，實驗 1）

報告：`data/intelligence_reports/state_accumulation_temporal_slots.json`。

| 指標 | 基線 | 時態槽＋FIFO |
| --- | --- | --- |
| R1 | 27 | **26（集合外 0）** |
| R2 | 27 | 6（14） |
| R4 | 25 | **4（13）** |
| R6 | 10 | 4（13） |
| CORR | 1 | **4（13）**（舊值 4／新值 4） |

**判定：實驗 1 的門未過（R4 4 < 20），依 §2 不進訓練。**

細節值得記下：保留 1 維標籤後 **R1 幾乎不變（27→26）**，所以標籤區本身不破壞單筆；
壞的是多筆（R4 25→4）。可能的原因是多個不同的時間標籤同時出現在讀取裡，干擾了
原本靠內容的注意力。這是一個可檢驗的猜測，但依預登記不再往下改；要繼續必須另立
新 prereg（例如只在查詢端使用標籤、或把標籤放在獨立的記憶 token）。

實驗 2 未跑。
