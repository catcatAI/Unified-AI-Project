<!--
  FILE_PATH: docs/06-project-management/plans/RMT_TWO_TIER_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 兩層記憶原型：hot slots＋由外部 store 取回的舊記憶一起進讀取
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：兩層記憶原型（hot＋取回）（2026-12-13）

> 使用者方向的存活形式。跑之前寫定。門檻沿用 `multi-fact-coexistence-r4`。

## 1. 動機（已量測）

- 「模型內只留最新」不成立：遮掉舊 slot 後 CORR 0–1、新值 0–1，即使做過
  masked-read 訓練也一樣；讀出需要多槽混合（`RMT_VERSION_TOP1_`／
  `RMT_MASKED_READ_PREREG_2026-12-13.md`）。
- 可重現基線：R1 27／R2 27／R4 25／R6 10／CORR 1（舊值 28）。
- 外部檢索在既有數據上比 state 強（BM25 11/30 vs state 7/30）。

因此測：**舊記憶放到模型外，但在讀取時取回來**（不是只留最新）。

## 2. 改動（推論期原型，不訓練）

`GatedQwenRMT(..., two_tier=True, hot_slots=2)`：

- 寫入只在 hot slots（前 2 個）之間輪替；被覆寫的 slot 內容推進 `external`
  清單，附上寫入句的 token id 集合與時間戳。
- 讀取時，其餘 2 個 slot 由 `external` 取回：以問題 token 與條目 token 的
  交集數排序，同分取較新者。
- state 的 hot slots 不變；取回只發生在讀取的副本上。
- 新 session（`state=None`）清空外部清單。
- 預設關閉；歷史路徑不變。

## 3. 設計

- adapter：`adapter_slots4.pt`，base `qwen3-0.6b`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin --empty-init mem --two-tier --hot-slots 2`。
- 對照：§1 的基線。
- 不訓練；這是「這個讀取佈局有沒有用」的測試。

## 4. 判準

- **成功**：CORR ≥ 15 且 R4 ≥ 20。
- **部分**：CORR ≥ 8，或 R4 ≥ 25 但 CORR 未達 15。
- **失敗**：CORR ≤ 2，或 R1 < 10（佈局太分布外）。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- adapter 從未見過「hot＋取回」的佈局，這是分布外推論；正向結果才有意義，
  負向結果要保留這個保留意見。
- 檢索只用字面交集（沒有 embedding）；store 在 process 內、不持久化。
- batch=1 的 probe；batch>1 的檢索未驗證。

## 6. 結果（2026-12-13，跑完照實記）

報告：`data/intelligence_reports/state_accumulation_two_tier.json`。

| 指標 | 基線 | two-tier（2 hot＋2 retrieved） |
| --- | --- | --- |
| R1 | 27 | 27 |
| R2 | 27 | 26 |
| R4 | 25 | 22 |
| R6 | 10 | **13** |
| CORR | 1 | **2**（舊值 25／新值 2／都沒有 3） |
| 集合外（R4） | 14 | 19 |

**判定：失敗**（§4：CORR ≤ 2）。

但讀法要精確：這是**唯一一個保住單筆與多筆**的改動（R1 27、R4 22、R6 13）。
它失敗的地方只有 CORR：舊值仍勝出 25/30，因為 v1 與 v2 都與問題重疊，
**兩個版本都被取回**，競爭原封不動回到讀取。

→ 下一個必要的部分是「版本標籤」：檢索時排除被取代的版本
（`RMT_TWO_TIER_VERSIONED_PREREG_2026-12-13.md`）。
