<!--
  FILE_PATH: docs/06-project-management/plans/RMT_FACTORIAL_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 把兩層記憶拆成因子（hot 大小 × 版本去重），先預測再跑 2×2，用偏差定位重要細節
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：兩層記憶的 2×2 因子實驗（2026-12-13）

> 方法：先把設計拆成互相獨立的因子、寫下預測，再跑缺的格子。預測錯了才學到東西；
> 不是再堆一個方案。

## 1. 要分解的方案

「舊記憶外置、取回、帶版本標籤」目前有兩個可調的細節：

- **F1 `hot_slots`**：模型內直接保留幾個（1 或 2）。
- **F2 `dedup_hot`**：取回時要不要跳過「已被 hot 版本取代」的舊條目（開或關）。

固定不變：`two_tier=True`、`slot_rule=round_robin`、`empty_init=mem`、
`adapter_slots4.pt`、30 samples、seed 20261206、CPU。

## 2. 預測（跑之前寫定）

| hot | dedup_hot | 狀態 | R1 | R4 | CORR | 理由 |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 關 | **已量測**：27／22／2 | 27 | 22 | 2 | v1、v2 都在 hot，版本過濾無從施力 |
| 2 | 開 | 預測：與上格相同（±2） | ~27 | ~22 | ~2 | 同上；去重只影響 store 與 hot 相似的條目 |
| 1 | 關 | 預測：R1 高、R4 中、CORR 低 | 24–28 | 12–20 | 2–6 | 更正後 v2 hot，但 v1 被取回，競爭回來 |
| 1 | 開 | 預測：CORR 最好 | 24–28 | 10–18 | **6–12** | v1 被 hot 版本排除，只剩 v2 競爭 |

我的信心：F1 對 R4 有負向（低到中）、F2 只在 hot=1 時對 CORR 有正向（中）。
兩者都只在「讀出能解碼」的前提下才有意義。

## 3. 判準

- **方案優於分解前的方案**：某一格在 **R4 ≥ 20** 的前提下 CORR ≥ 8。
- **最佳**：CORR ≥ 15 且 R4 ≥ 20（done_when 的更正部分）。
- **失敗**：沒有任何格子達到 CORR ≥ 8 且 R4 ≥ 20。
- 預測錯誤時，寫下「哪個因子不如預期」，不重跑挑好看的。

## 4. 為什麼這樣能取捨

- 若 F2 在 hot=1 有效、hot=2 無效：版本標籤的重要性取決於 hot 大小（交互作用），
  取捨就變成「hot 大小 vs 單槽解碼」。
- 若 F2 在兩格都無效：版本標籤不是重要細節，停止這條線，轉向讀出隔離。
- 若 F1 讓 R4 掉太多而 CORR 只升一點：取捨明確（不划算），停止。

## 5. 防作弊與限制

- 四個格子全部照實記（含已量測的那格），不挑。
- 不改 τ、不改 Jaccard 0.8、不改題、不改 seed。
- 佈局分布外、store 不持久化、batch=1；正向結果才是訊號。

## 6. 結果

三格報告：`state_accumulation_fact_h1_d0.json`、`..._h2_d1.json`、`..._h1_d1.json`。
