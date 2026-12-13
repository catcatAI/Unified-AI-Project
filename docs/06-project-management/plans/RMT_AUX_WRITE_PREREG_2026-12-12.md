<!--
  FILE_PATH: docs/06-project-management/plans/RMT_AUX_WRITE_PREREG_2026-12-12.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 把重建目標從「全部 slot 平均」改成「剛寫入的區塊」，避免稀釋多筆事實
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# 預登記：重建目標改為剛寫入的區塊（2026-12-12）

> 在訓練開始前寫定。門檻沿用 `multi-fact-coexistence-r4` done_when。

## 1. 動機（已量測）

`aux_target=bank`（`RMT_AUX_RECON_PREREG_2026-12-11.md`）的結果：

| | R1 | R2 | R4 | R6 | CORR |
| --- | --- | --- | --- | --- | --- |
| v3 對照 | 14 | 11 | 7 | 10 | 4 |
| aux(bank) | **29** | 11 | **5** | **5** | 3 |

單筆大幅改善、集合外歸零，但多筆退步。假設：重建目標是最後寫入區塊，而來源是
**所有 slot 的平均**；多筆事實時平均值被稀釋，模型被推向「最後一筆主導」。

## 2. 改動

`GatedQwenRMT(..., aux_recon=True, aux_target="write")`：

```
recon = aux_head(written)                  # written = mem_write(hs_write) [b,m,d]
aux   = MSE(recon, hs_write.detach())
```

- `written` 在 no_grad scatter **之前**，所以梯度真的會回到 `mem_write`（`bank`
  版本只能經由前一回合的 state 圖）。
- 只重建剛寫入的內容，不碰其他 slot，因此不應該稀釋舊事實。
- 預設 `aux_target="bank"`，歷史路徑不變。

## 3. 設計

- 起點：`data/models/angela_read_address_v3/adapter.pt`（與 aux(bank) 同一起點）。
- 訓練：500 步、batch 2、lr 1e-4、`--read-address --empty-init mem --aux-recon
  --aux-target write --aux-weight 0.1`、CPU。一次跑，不調參。
- 探針：`--read-address --empty-init mem`（aux 關閉），30 samples，seed 20261206。

## 4. 判準

- **機制有效**：R1 ≥ 24（保住 aux(bank) 的單筆成果）**且** R4 ≥ 7（回到 v3 或更好）。
- done_when：R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3。
- 失敗：R4 ≤ 5（多筆仍被犧牲）或 R1 < 17（單筆也丟了）。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- 500 步是 smoke；成敗只回答「這個重建目標是否比平均版本好」，不是完整訓練。
- 核心分不變。

## 6. 結果（2026-12-12，跑完照實記）

訓練：`qwen_rmt_aux_write_train.json`（500 步，4,802 秒，loss 15.27 → 3.03，
無 NaN）。探針：`state_accumulation_aux_write.json`（30 samples）。

| 指標 | v3 | aux(bank) | **aux(write)** | 讀取 top-1 |
| --- | --- | --- | --- | --- |
| R1 | 14 | **29** | **6** | 30/30 |
| R2 | 11 | 11 | 7 | 30/30 |
| R4 | 7 | 5 | **8** | 30/30 |
| R6 | 10 | 5 | 5 | 30/30 |
| CORR | 4 | 3 | **6** | 30/30 |

**判定：失敗（依 §4：R1 6 < 17）。** 「只重建剛寫入的區塊」沒有同時保住單筆與
多筆：R4（8）與 CORR（6）是全系列最好，但 R1 從 14／29 掉到 6，R6 也停在 5。
集合外答案很低（2–3），讀取 top-1 全 30/30。

判讀：兩個 aux 目標是同一條取捨曲線上的兩點，不是解法：

- aux(bank)：單筆最好（R1 29），多筆被稀釋。
- aux(write)：多筆／更正稍好（R4 8、CORR 6），單筆崩掉。

沒有任何配置通過 done_when。下一步需要的是設計（例如分開的 readout、
更大的 memory、或對不同 slot 用不同的重建目標），不是再換一個 aux 權重。
