<!--
  FILE_PATH: docs/06-project-management/plans/RMT_READ_ADDRESS_FOLLOWUP_PREREG_2026-12-11.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 在已訓練的 read-address adapter 上，唯讀提問與 content key 是否終於有效
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-11
  AUDIENCE: developers, agents
-->

# 預登記：read-address adapter 的後續 A/B（2026-12-11）

> 兩個先前失敗的推理期修正（唯讀提問、content key）是在**未訓練的讀取端**上測的。
> 現在讀取端已訓練 500 步（R1 0→15、集合外 29→1、R4 1→4），值得在同一 adapter
> 上重測一次。這不是「跑到過為止」：假設變了（訓練過的讀取會改變寫入／讀取的互動），
> 但門檻與題目完全不變。跑之前寫定。

## 1. 起點（已量測）

`data/models/angela_read_address_v2/adapter.pt`，`read_address + empty_init=mem`：

| R1 | R2 | R4 | R6 | CORR | 集合外（依序） |
| --- | --- | --- | --- | --- | --- |
| 15/30 | 4/30 | 4/30 | 3/30 | 4/30 | 1／2／2／3／3 |

## 2. 兩個臂（各一次，不調參）

| 臂 | 改動 | 假設 |
| --- | --- | --- |
| `nowrite` | 提問回合 `write=False` | 問句不再佔用／汙染 slot，R4／CORR 上升 |
| `content` | slot 位址 key 用寫入內容 | 訓練過的讀取端讓真正的內容位址變得可用 |

- 同一 adapter、同一 seed（20261206）、同一 30 samples、同一組題。
- 完整指令都帶 `--read-address --empty-init mem`。

## 3. 判準

沿用 `multi-fact-coexistence-r4` done_when：R4 ≥ 12/30、R1 ≥ 24/30、
集合外 ≤ 3/30。

- 成功＝某一臂三條全過。
- 部分＝R4 或 CORR 比起點高 ≥ 3，且集合外不變差。
- 失敗＝沒有改善，或變差。

## 4. 防作弊與限制

- 不改門檻、不挑題、不重跑挑 seed。
- 兩個臂各自是一次測試；若都失敗，下一步是更多訓練或寫入端架構，而不是再找第三個推理旗標。
- 這是狀態讀取的診斷，不是智能；核心分不變。

## 5. 結果（2026-12-11，跑完照實記）

| 指標 | 起點 | `nowrite` | `content` |
| --- | --- | --- | --- |
| R1 | 15/30（1） | 15/30（1） | 15/30（1） |
| R2 | 4/30（2） | 4/30（2） | 4/30（2） |
| R4 | 4/30（2） | 4/30（2） | 4/30（2） |
| R6 | 3/30（3） | 3/30（3） | 3/30（3） |
| CORR | 4/30（3） | 4/30（3） | 4/30（3） |

括號是集合外答案數。**兩個臂與起點逐項完全相同。**

**判定：失敗（沒有改善）。** done_when 三條都不過。

照實記與限制：

- 完全相同代表這兩個開關在這個 adapter 的答案路徑上**沒有作用**：content key
  很可能從未觸發 hit-overwrite（τ=0.85），而提問回合的 slot metadata 變動也不影響
  後續選槽。
- 這也暴露一個可追溯性缺口：舊報告沒有記錄用了哪些開關。已補
  `probe_state_accumulation.py` 的 `config` 欄位；本表的三份報告是在補之前產生的。
- 下一步不是再找第三個推理旗標，而是更多訓練或寫入端架構。
