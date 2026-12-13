<!--
  FILE_PATH: docs/06-project-management/plans/RMT_RECENCY_READ_PREREG_2026-12-12.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 用可學習的年齡向量修 CORR，避免命中覆寫把多事實壓垮
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# 預登記：讀取端的年齡向量（2026-12-12，P1 第二候選）

> 在訓練開始前寫定。門檻沿用 `multi-fact-coexistence-r4` done_when。

## 1. 動機（已量測）

- 可重現基線（round-robin＋`empty_init=mem`）：R1 27／R2 27／R4 25／R6 10／
  **CORR 1**／R4 集合外 14。
- 命中覆寫（`round_robin_hit`＋content key）：CORR 1→5，但 R4 25→3、R2 27→6。
  key 區分力不足，覆寫把不同事實也併掉了。
- CORR 失效的機制是**沒有新舊訊號**：更正後兩個值都在，讀取端無從判斷哪個較新。

## 2. 改動

`GatedQwenRMT(..., recency_read=True)`：

```
ages = slot_lru.argsort().argsort()      # 0 = most recently written
bank = bank + age_embed(ages)            # age_embed: Embedding(slots, d)，零初始化
```

- 每次寫入更新 `slot_lru`（`+= 1` 後把寫入槽歸零），round-robin 也更新。
- 零初始化：step 0 與基線**完全相同**（有測試鎖住），梯度仍可流入 `age_embed`。
- 只加在讀取，不改寫入規則、不覆寫任何槽。

## 3. 設計

- 起點：`adapter_slots4.pt`。
- 訓練：500 步、batch 2、lr 1e-4、`--slot-rule round_robin --empty-init mem
  --recency-read`、CPU。一次跑，不調參。
- 探針：同配置（`--slot-rule round_robin --empty-init mem --recency-read`），
  30 samples，seed 20261206。
- 對照：§1 的基線。

## 4. 判準

- **成功**：CORR ≥ 15/30，且 R4 ≥ 23、R1 ≥ 25。
- **部分**：CORR ≥ 8 但未全過。
- **失敗**：CORR < 8，或 R4 掉超過 3。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- `slot_lru` 是模組級 buffer、跨 session 共享（已知缺陷）：年齡排序可能被前一個樣本汙染。R1 不受影響，CORR／R4 要保留這個保留意見。
- 500 步是 smoke；負結果不代表年齡訊號沒用，只代表這樣短不夠。

## 6. 結果（2026-12-12，跑完照實記）

訓練：`qwen_rmt_recency_train.json`（500 步，4,866 秒，loss 5.62 → 2.49，
無 NaN）。探針：`state_accumulation_recency.json`。

| 指標 | 基線（round-robin） | + 年齡向量 |
| --- | --- | --- |
| R1 | 27 | **6** |
| R2 | 27 | **7** |
| R4 | 25 | **9** |
| R6 | 10 | 12 |
| CORR | 1 | **4** |

**判定：失敗**（CORR 4 < 8，且 R4 掉 16 > 3）。年齡向量沒有修好更正，還把單筆
與多筆一起拉垮——學到的年齡向量蓋過了記憶內容，而不是提供一個輕量的新舊訊號。

限制照舊：`slot_lru` 跨 session 共享；500 步 smoke；單一 adapter／種子。
負結果只說明這個形式（直接加到 read）不可行，不代表「版本訊號」這個方向錯，
但下一個形式需要新設計，不是再調權重。
