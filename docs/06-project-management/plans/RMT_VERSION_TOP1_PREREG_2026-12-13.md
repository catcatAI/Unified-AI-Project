<!--
  FILE_PATH: docs/06-project-management/plans/RMT_VERSION_TOP1_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 兩層記憶（舊記憶外置＋模型只留最新）的前置測試：只讀最新 slot 能不能答對
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：只讀最新 slot（兩層記憶的前置測試）（2026-12-13）

> 使用者提出的方向：舊記憶釋放到模型外、可依時態標籤取回；模型內只留最新記憶與舊記憶的
> 快取標籤。這份只測它**最便宜的前提**：模型能不能只憑最新那個 slot 答對？

## 1. 為什麼先測這個

兩層設計（外部 store＋模型內 hot slot＋標籤）要成立，最低要求是：
**當舊值不在 context 裡時，模型能從最新 slot 解出新值。** 如果連這一步都做不到，
外部化再完整也救不了 CORR。

已知：CORR 1/30，舊值勝出 28/30。若遮掉舊 slot 後答案變成新值，表示「舊值競爭」
就是唯一問題，外部化可行；若答案變成亂碼，表示新值本身不可讀，要先修值端。

## 2. 改動

`GatedQwenRMT(..., version_top1=True)`：讀取時只保留 `slot_lru` 最小的那個 slot
（最新），其餘以 0 遮掉；權重乘上 `slots` 維持量級。

- 寫入、state 內容、歷史路徑都不變。
- 不訓練；直接在基線 adapter 上做推論。

## 3. 設計

- adapter：`adapter_slots4.pt`，base `qwen3-0.6b`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin --empty-init mem --version-top1`。
- 對照：基線 R1 27／R2 27／R4 25／R6 10／CORR 1（舊值 28／新值 1）。

## 4. 判準

- **外部化可行**：CORR ≥ 15/30（且新值 ≥ 12）。
- **部分**：CORR 8–14。
- **失敗**：CORR ≤ 5，或新值 ≤ 3。

R1／R2／R4／R6 預期會下降（只讀一個 slot）；這不是本實驗的判準，但照實記，用來確認
「單槽可讀性」的上限。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- 這不是兩層記憶的實作，只是它的前置條件；通過也不代表外部 store 的檢索會成功。
- `slot_lru` 是模組級 buffer（僅在 `state=None` 重置）；本 probe 是序列的。

## 6. 結果（2026-12-13，跑完照實記）

報告：`data/intelligence_reports/state_accumulation_version_top1.json`。

| 指標 | 基線 | version_top1 |
| --- | --- | --- |
| R1 | 27 | **7（集合外 24）** |
| R2 | 27 | 0（30） |
| R4 | 25 | 2（28） |
| R6 | 10 | 0（30） |
| CORR | 1 | **0**（舊值 1／新值 0／都沒有 29） |

**判定：失敗**（CORR ≤ 5、新值 ≤ 3）。只讀最新 slot 時，模型幾乎全部輸出集合外
的亂碼，連 R1 都掉到 7。

**但這不是對兩層記憶的否證**，因為有一個明顯的混淆：這個 adapter 從未見過
「少數 slot」的讀取。遮掉 slot 是分布外的操作，模型可能只是不會處理空缺，而
不是新值不可讀。

要公平測試你的設計，前置應該是**先讓模型學過部分記憶的讀取**：
訓練時隨機遮掉 slot（slot dropout，並保持總量級），推論時再只讀 hot slot。
如果那之後 version_top1 能答出新值，外部 store 的兩層設計才值得實作；
如果仍然不行，才是「新值本身不可讀」。

本輪不自動開這輪訓練（它是 500 步＋兩次 probe 的新實驗）；結論是：
**你提的方向還沒被否證，但需要先做 masked-read 訓練。**
