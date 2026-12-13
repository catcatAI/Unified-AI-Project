<!--
  FILE_PATH: docs/06-project-management/plans/RMT_RECENCY_ORDER_PREREG_2026-12-12.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 位置偏置假設：把最新 slot 排到讀取最前面，CORR 是否翻轉
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# 預登記：讀取時最新 slot 排最前（2026-12-12）

> 不需要訓練的一次推論實驗。跑之前寫定。

## 1. 動機（已量測）

- 可重現基線：R1 27／R2 27／R4 25／R6 10／**CORR 1**。
- CORR 失敗的拆解：**舊值勝出 28/30**、新值 1/30、兩者都沒有 1/30。
- 命中覆寫已用 key 幾何排除：更正句與無關事實的 cos 幾乎相同
  （content 0.928 vs 0.933；MLP-256 0.923 vs 0.922），τ=0.85 下 27/30 會誤命中。
- 剩下的最便宜假設：**位置偏置**——模型只是比較容易讀到排在前面的 slot，
  而 round-robin 讓舊值在 slot 0。若把最新 slot 排到最前面，CORR 應該翻轉。

## 2. 改動

`GatedQwenRMT(..., recency_order=True)`：

```
order      = slot_lru.argsort()      # 0 = newest
read_bank  = bank[:, order]          # 只改讀取順序
```

- 寫入與回傳的 state 維持原順序（不重新編號），所以持久化不受影響。
- `slot_lru` 在新 session（`state=None`）重置（本輪已修）。
- 預設關閉；歷史路徑不變。

## 3. 設計

- adapter：`adapter_slots4.pt`，base `qwen3-0.6b`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin --empty-init mem --recency-order`。
- 對照：§1 的基線（同 adapter、同 seed、同題）。

## 4. 判準

- **成功**：CORR ≥ 15/30，且 R1 與 R4 各自下降 ≤ 2。
- **部分**：CORR ≥ 8 但未達 15，或多筆掉超過 2。
- **失敗**：CORR ≤ 2（位置偏置不是成因）。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- `slot_lru` 仍是模組級 buffer：同時跑兩個 session 會互相汙染；本 probe 是序列的，但這個限制照實記。
- 這是推論期重排，不訓練；若有效，才需要把年齡正式放進 state。

## 6. 結果（2026-12-13，跑完照實記）

報告：`data/intelligence_reports/state_accumulation_recency_order.json`。

| 指標 | 基線 | recency_order |
| --- | --- | --- |
| R1 | 27 | 27 |
| R2 | 27 | 26 |
| R4 | 25 | 25 |
| R6 | 10 | 12 |
| CORR | 1 | **2** |
| CORR 舊值／新值 | 28／1 | **24／2** |

**判定：失敗**（CORR 2 ≤ 2）。位置偏置不是成因：把最新 slot 排到最前面幾乎什麼都沒改變，舊值仍勝出 24/30。

這也把三個便宜的 CORR 假設都收掉了：命中覆寫（key 幾何不可能）、年齡向量（壓垮多筆）、位置重排（無效）。剩下的只有真正改變讀取計算的版本語意，屬於架構設計決策。
