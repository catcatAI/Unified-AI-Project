<!--
  FILE_PATH: docs/06-project-management/plans/RMT_MASKED_READ_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 以 slot dropout 讓「部分記憶讀取」進入分布，再公平重測兩層記憶的前提
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：masked-read 訓練後重測（2026-12-13）

> 在訓練開始前寫定。門檻沿用既有 done_when 與 `RMT_VERSION_TOP1_PREREG_2026-12-13.md`。

## 1. 動機

`version_top1`（只讀最新 slot）零樣本失敗：R1 7／CORR 0，但這是分布外操作——
adapter 從未見過被遮掉的 slot。要公平檢驗「兩層記憶（舊的放外面、模型只留最新）」
是否可行，必須先讓部分讀取成為訓練分布的一部分。

## 2. 改動

`GatedQwenRMT(..., slot_dropout=p)`：**只在 `model.train()`** 時，隨機以機率 p
把每個 read slot 遮成 0，並把保留的 slot 乘上 `slots/kept` 以維持總量級；至少保留
一個 slot。推論（`eval()`）不作用，歷史路徑不變。

## 3. 設計

- 起點：`adapter_slots4.pt`，base `qwen3-0.6b`。
- 訓練：500 步、batch 2、lr 1e-4、`--slot-rule round_robin --empty-init mem
  --slot-dropout 0.5`、CPU。一次跑，不調參。
- 訓練後跑**兩次** probe（同一 adapter）：
  1. 正常讀取（回歸檢查）：`--slot-rule round_robin --empty-init mem`
  2. 只讀最新：同上再加 `--version-top1`

## 4. 判準

- **回歸門**：正常讀取必須 R1 ≥ 25、R4 ≥ 23（基線 27／25，容許 2）。
- **兩層記憶前提**（見 version_top1 prereg）：只讀最新時 CORR ≥ 15 且新值 ≥ 12。
- **部分**：只讀最新時 CORR 8–14。
- **失敗**：回歸門不過，或只讀最新 CORR ≤ 5。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- dropout 的遮罩是隨機的（訓練時），但 probe 是 eval，完全決定性。
- 500 步是 smoke；即使通過，也只代表「部分讀取可學」，不代表外部 store 已實作。
- `slot_lru` 仍是模組級 buffer（只在 `state=None` 重置）。

## 6. 結果（2026-12-13，跑完照實記）

訓練：`qwen_rmt_masked_read_train.json`（500 步、4,689 秒、loss 11.40 → 2.51，
無 NaN）。

| 指標 | 基線 | masked 正常讀取 | masked 只讀最新 |
| --- | --- | --- | --- |
| R1 | 27 | **21** | 2 |
| R2 | 27 | 19 | 2 |
| R4 | 25 | **12** | 0 |
| R6 | 10 | 8 | 2 |
| CORR | 1 | **6** | 1（新值 1、都沒有 27） |
| 集合外（R4） | 14 | 27 | 28 |

**判定：失敗。**

- **回歸門不過**：R1 21 < 25、R4 12 < 23。dropout 訓練本身傷了多筆共存。
- **兩層記憶前提不過**：只讀最新時 CORR 1、新值 1，依 version_top1 的判準
  （CORR ≥ 15、新值 ≥ 12）明確失敗。

照實記的旁證：dropout 訓練讓正常讀取的 **CORR 1→6**（這條線並列最好的 CORR），
但 R4 25→12、集合外 14→27。也就是說它換到了一點更正能力，代價是多筆與凝聚。

**對「模型內只留最新」的結論**：不成立。即使模型學過部分讀取，只給最新 slot
仍然幾乎全錯；讀出需要多槽混合。使用者的方向若要保留，形式必須是「hot slot ＋
取回來的舊記憶一起放進讀取」，而不是「只留最新」。那是一個新的設計與測試。

限制：500 步 smoke、單一 adapter／種子；`slot_lru` 仍是模組級 buffer。
