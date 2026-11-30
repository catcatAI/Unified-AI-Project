<!--
  FILE_PATH: docs/06-project-management/EXPERIMENT_AUDIT_PLAN_2026-12-01.md
  FILE_TYPE: planning
  PURPOSE: 全面審計歷史實驗結果的量測有效性 — 避免「問題主導結論」
  VERSION: 1.0.0-dev
  STATUS: planned (start after personality v3 settles)
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 實驗結果全面審計（2026-12-01 計畫，v3 收尾後開始）

> 觸發：人格測試連續三次下結論太快（§14-16），最後發現是**對照臂本身量測缺陷**（max_gen=24 截斷 Qwen 的
> `</think>`，三個模型臂都沒到答案）。用户要求：之前所有實驗結果都該查一下，確認處理完都沒問題再繼續。

## 1. 已知的「量測有效性」缺陷模式（拿去逐項對照）

| 模式                                      | 先前案例                                       |
| ----------------------------------------- | ---------------------------------------------- |
| 只量 prompt token、沒量實際模型序列       | E1 舊版 `supported:True` 假陽性                |
| 對照臂走了不同路徑（A 關 LoRA、B 開）     | duty_day 公平性                                |
| probe 沒帶核心機制（LRT latent 沒跨回合） | LRT v1 作廢                                    |
| 量測量與宣稱量不同名（累積漂移當重疊）    | 0.77 representation 重疊撤回                   |
| **生成長度不足，答案還沒出來就截斷**      | 人格 v1/v2 0/8（本次）                         |
| 門檻本身太寬造成假綠燈                    | duty_day `non_catastrophic:true` 但 B 只有 23% |

## 2. 審計清單（每份報告逐項核對）

對 `data/intelligence_reports/*.json` 中**曾被用來下結論**的報告，逐份回答：

1. 每個臂的「量測路徑」是否相同（模型/生成長度/前處理）？
2. 量測的量是否等于宣稱的量（名字 vs 實際 code）？
3. 門檻是否會因缺陷造成假陽性/假綠燈？
4. 是否被後續修正/撤回（文件有沒有標）？
5. 若無效 → 標作廢 + 重跑（可行時）；若有效 → 標「已審計 OK」。

優先順序（依「被當成決策依據」的程度）：

- P0：qwen_rmt_gate_verify、f3_packed_verify、bm25_mirror、duty_day 系列、threearm、state_accumulation、multiwrite 系列
- P1：sweet_spot_sweep、slot_utilization、slot_separability、oracle_addressing、write_dynamics、amortized_cost、cross_model_*
- P2：lrt__、diverse_write__、personality_*（本次 v3 後）

## 3. 產出

- `EXPERIMENT_AUDIT_RESULTS_2026-12-01.md`：每份報告一行判定（OK／無效已重跑／作廢），含「被哪些結論引用」。
- 更新 `open_research_tasks.json`：把無效實驗的任務 current 改為重跑後的值。
- 在 SSCE 章程「一句話現況」補「審計完成日期與結論」。

## 4. 開始條件

人格 v3 收尾並定稿後才開始（用户要求）。不提前、不并行改結論。
