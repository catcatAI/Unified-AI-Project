<!--
  FILE_PATH: docs/06-project-management/plans/RMT_AUX_RECON_PREREG_2026-12-11.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 輔助重建損失能不能讓記憶值保持可解碼（值端實驗）
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-11
  AUDIENCE: developers, agents
-->

# 預登記：記憶狀態的輔助重建損失（2026-12-11）

> 在訓練開始前寫定。門檻沿用 `multi-fact-coexistence-r4` done_when。

## 1. 動機（已量測）

- 讀取端定址已訓練且正確（top-1 30/30），但 R1 只有 14/30。
- hard read（只讀 top-1）全面變差（R1 5、CORR 0）→ 值不是單槽局部化的，且軟混合
  是解碼必需。
- 因此問題在**值端**：state 沒有被強制保留「它是從什麼寫出來的」。

## 2. 改動

`GatedQwenRMT(..., aux_recon=True)`，訓練時加：

```
pooled = mean_over_slots(new_state)        # [b, m, d]
recon  = aux_head(pooled)                  # Linear(d, d)
aux    = MSE(recon, hs_write.detach())     # hs_write = 寫入區塊的 hidden states
loss   = CE + aux_weight * aux            # aux_weight = 0.1
```

- 目標 detach：只塑造 state，不改變語言路徑。
- 推論時 `aux_recon=False`（`aux_head` 不建立，載入時被 strict=False 忽略）。
- 預設關閉；歷史路徑不變。

## 3. 設計

- 起點：`data/models/angela_read_address_v3/adapter.pt`（1500 步）。
- 訓練：500 步、batch 2、lr 1e-4、`--read-address --empty-init mem --aux-recon
  --aux-weight 0.1`、CPU、同語料。一次跑，不調參。
- 探針：`--read-address --empty-init mem`（aux 關閉），30 samples，seed 20261206。
- 對照：v3 的 R1 14／R2 11／R4 7／R6 10／CORR 4。

## 4. 判準

- **機制有效（本實驗的主要問題）**：R1 ≥ 17（+3）或 CORR ≥ 7（+3）。
- done_when 仍是最終門檻：R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3。
- 失敗：R1 與 CORR 都沒有 +3，或任何一項明顯變差。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- 輔助目標是 hidden states 的 MSE，不是答案 token；它證明「state 保留寫入內容」，
  不證明模型會用。
- 500 步是 smoke；負結果不證明 aux 方向錯，只證明這樣短不夠。
- 核心分不變。

## 6. 結果（2026-12-12，跑完照實記）

訓練：`qwen_rmt_aux_recon_train.json`（500 步，4,773 秒，loss 9.37 → 3.21，無
NaN）。探針：`state_accumulation_aux_recon.json`（30 samples）。

| 指標 | v3（對照） | aux recon | 讀取 top-1（aux） |
| --- | --- | --- | --- |
| R1 | 14/30（集合外 0） | **29/30（0）** | 30/30 |
| R2 | 11/30（2） | 11/30（0） | 23/30 |
| R4 | 7/30（3） | 5/30（0） | 30/30 |
| R6 | 10/30（2） | 5/30（0） | 29/30 |
| CORR | 4/30（4） | 3/30（1） | 27/30 |

**判定：機制對單筆有效，但多筆退步。**

- 依 §4：R1 29 ≥ 17 → 輔助重建**確實**讓單筆值可解碼；集合外答案全部歸零。
- done_when：R1 29 ≥ 24 ✅、集合外 R4 0 ≤ 3 ✅、**R4 5 < 12 ❌**（2/3）。
- 但 R4 7→5、R6 10→5、CORR 4→3：重建壓力讓單筆變強，卻讓多筆共存變差。

可能的機制（未測）：aux 目標是最後一個寫入區塊，而 state 是所有 slot 的平均；
多筆事實時平均值被其他 slot 稀釋，於是模型被推向「讓最後一筆主導」，犧牲舊事實。
下一步若要做，應該讓重建只作用在被寫入的 slot（或只在陳述回合），而不是整張
bank 的平均；這是新的設計，不在本 prereg 內。
