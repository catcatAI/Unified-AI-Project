<!--
  FILE_PATH: docs/06-project-management/EXPERIMENT_AUDIT_RESULTS_2026-12-01.md
  FILE_TYPE: documentation (audit verdicts)
  PURPOSE: P0 實驗報告的量測有效性判定（EXPERIMENT_AUDIT_PLAN 產出）
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 實驗結果審計判定（2026-12-01）

> 方法：`scripts/check_experiment_audit.py`
> 機械旗標 + 人工判讀高風險項。判定只針對**量測有效性**，不重新辯論結論。旗標說明見工具 docstring。

## P0 判定（21 份）

| 報告                       | 判定                    | 依據 / 引用它的結論                                                                                          |
| -------------------------- | ----------------------- | ------------------------------------------------------------------------------------------------------------ |
| `qwen_rmt_gate_verify`     | OK                      | read gate 兩面 gate；同一 probe 後續被 sweet 取代但本身有效                                                  |
| `f3_packed_verify`         | OK                      | sweet adapter 29/30、32/65；不同種子、讀已存 adapter                                                         |
| `bm25_mirror`              | OK                      | A 27/B 11/C 7，三臂同模型同種子；state 輸 BM25 的依據有效                                                    |
| `duty_day_smoke`           | **VOID（不公平）**      | A 組走 RMT write-memory 被污染，A 3/36 無效；已被 `duty_day_sweet_fair` 取代                                 |
| `duty_day_sweet_fair`      | OK                      | A 改裸語言路徑 34/36、B 8/36；A/B LoRA 不對稱已由 threearm 補                                                |
| `duty_multievent_threearm` | OK（A2=0 是設計性對照） | A2 同 LoRA 關 state → 0/36 证明 state 必要性；flagger 的 ZERO-ARM 是预期的                                   |
| `state_accumulation`       | OK                      | R1 30/R2 1/R4 2；state 腐化基準，未被後續撤回                                                                |
| `multiwrite_accumulation`  | OK                      | R2 12、R4 7；multiwrite 改善有效                                                                             |
| `multiwrite5_accumulation` | OK                      | R4 4（退步），如實記                                                                                         |
| `sweet_spot_sweep`         | OK                      | 8 格、跑前 balanced 定義；f3_packed 甜蜜點有效                                                               |
| `slot_utilization`         | **VOID（誤名）**        | 「cross-fact slot cosine 0.77」實為累積漂移；被 §29 根因結論引用，已撤回（§32）；由 `slot_separability` 取代 |
| `slot_separability`        | OK                      | 分開 absolute 0.95 / increment -0.257，名稱與量一致                                                          |
| `oracle_addressing`        | OK（小樣本）            | 30 題超時、12 題 full 1/12、oracle 0/12；只記方向                                                            |
| `write_dynamics`           | OK                      | cos 0.90 累加式，未被撤回                                                                                    |
| `amortized_cost`           | OK                      | crossover 7.9；只量計算不量品質，已標                                                                        |
| `cross_model_baseline`     | OK                      | 跨模型 attach 被設計性拒絕                                                                                   |
| `cross_model_behavior`     | OK                      | 狀態扰動輸出 cos 0.982，top token 相同， honest scope 已標                                                   |
| `cross_model_reader`       | OK（範圍限縮）          | 30/30 是 4key×4value 序列化讀出，不是真跨模型（章程 §12.1 已標）                                             |
| `memory_mechanisms_fair`   | OK                      | E1 公平版，state 序列 72.4 > 27.3                                                                            |
| `qwen_core_frozen`         | OK                      | 核心在正式題 0/65 全空；催生 read gate 修法，本身量測有效                                                    |
| `personality_storage_v3`   | OK（模型臂口徑有限）    | A/B 4/8、C 0/8、D 8/8；A/B/C 用「生成精確短答案」判定对 Qwen 不利，只有 D 的 dict 結論穩                     |

## 判定總結

- **2 份 VOID**：`duty_day_smoke`（不公平）、`slot_utilization`（誤名）——都已被後續報告取代，且引用它們的結論已撤回。
- **1 份範圍限縮**：`personality_storage_v3`
  的模型臂口徑有限；有效結論只是「dict 8/8 是固定少值高頻查找的正確歸屬」。
- **1 份設計性 0（非缺陷）**：`duty_multievent_threearm` 的 A2=0。
- 其餘 17 份量測有效。

## 已被撤回/修正的結論（對應）

| 結論                                             | 撤回原因                                 |
| ------------------------------------------------ | ---------------------------------------- |
| E1 舊版 `supported:True`                         | 只量 prompt token，已作廢                |
| E2 `non_catastrophic:True`                       | 門檻太寬，B 只有 23%                     |
| §29 representation 重疊根因                      | 0.77 是累積漂移（slot_utilization 誤名） |
| §14/15 人格不適合 state / mega-turn / scale 根因 | A/B/C 臂 max_gen 24 截斷；v3 已重跑      |

## 審計完成

日期：2026-12-01。P0
21 份全部有判定。可回到主線，但 D1–D5 決策仍待使用者裁決（`PENDING_DECISIONS_2026-12-01.md`）。
