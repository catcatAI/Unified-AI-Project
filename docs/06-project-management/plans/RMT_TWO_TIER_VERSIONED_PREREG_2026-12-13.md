<!--
  FILE_PATH: docs/06-project-management/plans/RMT_TWO_TIER_VERSIONED_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 兩層記憶加上版本標籤：檢索時只保留同一事實的最新版本
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：帶版本標籤的兩層記憶（2026-12-13）

> 接續 `RMT_TWO_TIER_PREREG_2026-12-13.md`。跑之前寫定。

## 1. 動機（已量測）

無版本標籤的兩層原型：R1 27／R2 26／R4 22／R6 13／CORR 2
（舊值 25、新值 2、都沒有 3）。多筆與單筆都保住了，但 CORR 幾乎沒動——因為
v1 與 v2 的句子都與問題重疊，**兩個版本都被取回**，競爭原封不動地回到讀取裡。

這正是使用者說的「時態標籤」應該解決的部分：store 有時間戳，但檢索沒有用它排除
被取代的版本。

## 2. 改動

`GatedQwenRMT(..., two_tier_dedup=True)`（需 `two_tier=True`）：

- 檢索依（重疊數, 時間）由高到低排序。
- 依序加入，但若候選與**已選**條目的 Jaccard ≥ 0.8，視為同一事實的舊版本，跳過。
- 其餘完全不變（hot slots、外部 store、讀取佈局）。

Jaccard 是「同一事實」的代理：同 entity＋attr、不同 value 的句子重疊高；不同事實
重疊低。這是啟發式，不是已訓練的判斷。

## 3. 設計

- adapter：`adapter_slots4.pt`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin --empty-init mem --two-tier --hot-slots 2
  --two-tier-dedup`。
- 對照：無版本標籤的兩層（§1）與原基線（R1 27／R4 25／CORR 1）。

## 4. 判準

- **成功**：CORR ≥ 15 且 R4 ≥ 20。
- **部分**：CORR ≥ 8。
- **失敗**：CORR ≤ 2。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- 0.8 的 Jaccard 門檻是事先定的，不因結果調整。
- 分佈外佈局、字面檢索、store 不持久化；正向結果才有意義。

## 6. 結果（2026-12-13，跑完照實記）

報告：`data/intelligence_reports/state_accumulation_two_tier_versioned.json`。

| 指標 | 基線 | two-tier | versioned two-tier |
| --- | --- | --- | --- |
| R1 | 27 | 27 | 27 |
| R2 | 27 | 26 | 25 |
| R4 | 25 | 22 | 22 |
| R6 | 10 | 13 | 12 |
| CORR | 1 | 2 | **1**（舊值 26／新值 1／都沒有 3） |
| 集合外（R4） | 14 | 19 | 18 |

**判定：失敗**（§4：CORR ≤ 2）。

原因很具體：`hot_slots=2`，而 CORR 只寫了兩筆（v1、v2）——**兩個版本都還在 hot
slots，根本沒有被外置**，所以檢索端的版本過濾碰不到它們。舊值仍勝出 26/30。

這揭露了設計上的必要條件：要讓版本標籤有用，hot 工作集必須小於「同一事實的版本數」
（例如 hot=1），而且檢索時要比對 **hot 內容**、不只比對 store 內部條目。但 hot=1
又會回到「單槽不可解碼」的已知問題（version_top1 失敗）。

結論：兩層記憶保住了單筆與多筆，但**版本標籤在目前的 hot 大小下無法發揮作用**，
而縮小 hot 又會碰上單槽解碼失敗。這是真正的架構兩難，不是再調一個參數。
