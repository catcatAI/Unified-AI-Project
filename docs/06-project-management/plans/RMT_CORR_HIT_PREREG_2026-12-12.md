<!--
  FILE_PATH: docs/06-project-management/plans/RMT_CORR_HIT_PREREG_2026-12-12.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 在可重現的 round-robin 基線上，用命中覆寫修 CORR
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# 預登記：round-robin ＋命中覆寫修 CORR（2026-12-12，P1）

> `RMT_NEXT_RESEARCH_PLAN_2026-12-12.md` 的 P1，在 P0 重現成功後跑。跑之前寫定。

## 1. 基線（已重現）

`adapter_slots4.pt`，`slot_rule=round_robin`，`empty_init=mem`：

| R1 | R2 | R4 | R6 | CORR | R4 集合外 |
| --- | --- | --- | --- | --- | --- |
| 27/30 | 27/30 | 25/30 | 10/30 | **1/30** | 14/30 |

CORR 失效的機制：更正被寫進**新槽**，舊值仍留在原槽，模型沒有「哪個較新」的訊號。

## 2. 改動

`slot_rule="round_robin_hit"`：先算寫入 key 與既有槽 key 的 cosine；

- 若最高 cos ≥ τ（0.85，沿用既有值，**不調**）→ 覆寫該槽（更正取代舊值）；
- 否則照 round-robin 寫下一個槽。

`key_mode="content"`（用寫入內容當 key），因為 `slot_key_proj` 從未被訓練。

## 3. 設計

- adapter：`adapter_slots4.pt`，base `qwen3-0.6b`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin_hit --empty-init mem --key-mode content`。
- 對照：§1 的基線（同 adapter、同 seed、同題）。

## 4. 判準

- **成功**：CORR ≥ 15/30，且 R1 與 R4 各自下降 ≤ 2（≥ 25 與 ≥ 23）。
- **部分**：CORR ≥ 8 但未達 15，或 R1／R4 掉超過 2。
- **失敗**：CORR < 5。
- done_when（R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3）仍是最終門檻；本實驗主要修 CORR。

## 5. 防作弊與限制

- 不改 τ、不改題、不挑 seed、不重跑。
- 若 CORR 上升但 R4 集合外暴增，照實記：那是「更正對了、凝聚壞了」，不是成功。
- 單一 adapter／種子；這是 smoke。

## 6. 結果（2026-12-12，跑完照實記）

報告：`data/intelligence_reports/state_accumulation_corr_hit.json`。

| 指標 | 基線（round-robin） | round-robin_hit |
| --- | --- | --- |
| R1 | 27（集合外 3） | **29（0）** |
| R2 | 27 | **6** |
| R4 | 25（14） | **3（14）** |
| R6 | 10（22） | 4（13） |
| CORR | 1（0） | **5（13）** |

**判定：部分，且不可接受。** CORR 1→5 但遠低於 15；R4 從 25 掉到 3
（依 §4，R1／R4 掉超過 2 即不算成功）。

判讀：content-mean key 的區分力不足，τ=0.85 讓不同事實互相命中並覆寫，
所以「更正對了幾個」的代價是「多筆共存整個塌掉」。這與 state_lab 的
「命中覆寫只在 key 可比較時保住容量」一致。

下一步（依計畫 P1 的清單）：改用**年齡／版本訊號**而不是命中覆寫，或把
`slot_key_proj` 用對比損失訓練成可比較的 key。前者不需要改寫入規則，較小。
