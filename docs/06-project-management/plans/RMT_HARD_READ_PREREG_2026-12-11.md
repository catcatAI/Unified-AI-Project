<!--
  FILE_PATH: docs/06-project-management/plans/RMT_HARD_READ_PREREG_2026-12-11.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 只讀 top-1 slot（hard read）能不能把值解碼拉起來，分辨「污染」vs「值本身不可讀」
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-11
  AUDIENCE: developers, agents
-->

# 預登記：hard read（只讀選中的 slot）（2026-12-11）

> 跑之前寫定。門檻沿用 `multi-fact-coexistence-r4` done_when。

## 1. 動機（已量測）

在 1500 步的 read-address adapter 上：

- 讀取 top-1 slot 在 R1 是 30/30，但答案只有 14/30；
- 目前 `read_mem = bank × (weights × slots)`，所以**沒被選中的 slot 仍以非零權重
  進入 readout**（`empty_init=mem` 時，空槽帶的是 `mem` 先驗）；
- 因此「選對槽但答錯」有兩種可能：(a) 其他槽的內容汙染了讀出；(b) 選中槽裡的
  值本身不可讀。

這個實驗只改一件事來分辨兩者：把權重換成 one-hot（× slots 維持量級），只讀
top-1 slot。

## 2. 改動

`GatedQwenRMT(..., hard_read=True)`：

```
eff_weights = one_hot(argmax(weights)) * slots
read_mem    = bank * eff_weights[:, :, None, None]
```

- 預設關閉；soft 路徑逐位元不變。
- 不訓練、不改 adapter；直接在 v3 adapter 上做推論比較。

## 3. 設計

- adapter：`data/models/angela_read_address_v3/adapter.pt`，`read_address + empty_init=mem`。
- 30 samples，seed 20261206，同一題庫。
- 對照：soft read（已有 R1 14／R2 11／R4 7／R6 10／CORR 4；top-1 30／27／26／26／21）。
- hard read 只跑一次。

## 4. 判準（先寫）

- **污染成立**：hard read 的 R1 或 CORR 至少 +5，且集合外不變差。
- **值本身不可讀**：hard read 與 soft 相差 ≤ 2。→ 下一步是記憶容量或輔助重建損失，不是再改讀取。
- done_when 三條（R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3）仍是最終門檻；這個實驗主要是分辨機制，不預期直接關任務。

## 5. 防作弊

- 不挑題、不重跑、不改門檻。
- one-hot 的選擇用的是模型自己的權重（不是 oracle 的目標槽）；`read_address_top1`
  只是事後診斷。
- 若 hard read 變差，照實記；不代表 soft read 有汙染。

## 6. 結果（2026-12-11，跑完照實記）

v3 adapter（1500 步），30 samples，只差 `--hard-read`。
報告：`data/intelligence_reports/state_accumulation_hard_read.json`。

| 指標 | soft（對照） | hard read | 讀取 top-1（hard） |
| --- | --- | --- | --- |
| R1 | 14/30（集合外 0） | **5/30（21）** | 30/30 |
| R2 | 11/30（2） | 3/30（23） | 22/30 |
| R4 | 7/30（3） | 4/30（24） | 29/30 |
| R6 | 10/30（2） | 3/30（25） | 28/30 |
| CORR | 4/30（4） | **0/30（24）** | 5/30 |

**判定：hard read 全面變差，不是污染。** 依 §4：既不是「污染成立」，也不是
「值本身不可讀（差 ≤ 2）」——而是**軟混合是解碼所必需的**。單獨讀 top-1 slot
反而讓答案幾乎全錯、集合外答案暴增。

這翻轉了原本的直覺：top-1 正確不代表值是局部存放在那個槽裡。模型的解碼依賴
多槽的混合，值可能分散在整個 bank，或 top-1 槽並不是內容的主要載體。CORR 的
top-1 掉到 5/30，也說明更正後的槽並沒有被穩定選中。

限制：只是一個 adapter、30 題；不訓練、不改門檻。下一步若要碰值端，應該是
輔助重建損失或容量，而不是再做讀取遮罩。
