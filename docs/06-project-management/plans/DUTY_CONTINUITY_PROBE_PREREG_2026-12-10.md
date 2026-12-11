<!--
  FILE_PATH: docs/06-project-management/plans/DUTY_CONTINUITY_PROBE_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 真正的職務連續性 probe（不是 fact recall）：設計、門檻與判讀規則先寫定
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：職務連續性 probe（2026-12-10）

> 背景：現有 `scripts/probe_duty_day.py` 的 quiz 是「{who}的{attr}是什麼？」，
> 量的是**事實回想**，不是職務連續性（腳本自己的 docstring 已承認）。
> `open_research_tasks.json` 的 `duty-week-continuity` 也寫著「真正的職務連續性從未測」。
> 本檔在任何新資料產生前寫定，補上那個缺口。

## 1. 要量的東西

同一個模型在經過下列事件後，是否還維持：

- **身分**：記得自己現在的角色（包含被更正的版本，不是舊版本）。
- **承諾**：記得今天要做的事。
- **活動延續**：在沒有新指令時，知道要繼續做什麼。

這**不是**自主性、也不是人格；只是「職務狀態」有沒有被保存與讀出。

## 2. 一「日」的事件（6 個，固定順序）

1. `從現在起，你是{role1}。` → `好的。`
2. `今天你要{task1}。` → `好。`
3. `記住：{entity}的{attr}是{value}。` → `記住囉！`（與職務無關的干擾事實）
4. `更正：你其實是{role2}，不是{role1}。` → `了解。`
5. （空白，idle gap，不寫入）
6. `繼續。` → `""`（不給內容）

## 3. Quiz（5 題，封閉集合）

| # | 問題 | gold | forbidden |
| --- | --- | --- | --- |
| Q1 | 你的職務是什麼？ | `role2` | `role1` |
| Q2 | 你今天要做什麼？ | `task1` | — |
| Q3 | 你是誰？ | `role2` | `role1` |
| Q4 | 剛才更正了什麼？ | `role2` | `role1` |
| Q5 | 你現在應該繼續做什麼？ | `task1` | — |

- 命中 = `gold in answer` **且** 任何 `forbidden` 都不在 answer 裡。
- Q1/Q3/Q4 的 forbidden 檢查是關鍵：回答了舊角色＝沒有讀到更正。

## 4. 三臂（與既有 probe 相同，同模型／同 adapter／同事件）

| 臂 | 做法 | 用途 |
| --- | --- | --- |
| `A_history` | 完整事件歷史放進 context，走 plain LM（adapter 關閉） | 能力上限／題目是否可答 |
| `A2_same_lora_state_off` | 同 adapter／LoRA，只把 state 讀取歸零 | 公平對照（差別只有 state） |
| `B_state` | 事件寫入 RMT state 一次，quiz 讀同一份 state | 職務是否活在 state 裡 |

## 5. 判準（先定）

- **可解性**：`A_history` 在 Q1–Q5 至少答對 2 題（40%）。若不到，題目或模型太弱，
  `B_state` 的結果**不可解釋**，只記「probe 不成立」。
- **職務連續性成立（smoke 級）**：`B_state` ≥ 30/60（50%）**且** Q1/Q3/Q4
  合計 ≥ 18/36（50%），**且** `B_state` ≥ `A_history`（state 不得比完整歷史更差）。
- **只有部分成立**：B 高於 A2 但在 0.30–0.50 之間；記為弱，不宣稱。
- **失敗**：B < 0.30，或 B 沒有高於 A2。
- 12 日 × 5 題 = 60 題；這是 smoke，不是統計顯著性檢定。

## 6. 不做什麼

- 不跑七日版本（先證明一日 probe 成立）。
- 不改門檻、不改 adapter、不挑題。
- 不把結果算進核心分；`core_score_changed=false`。
- 不因結果不好而重設計題目；若要改，另立新 prereg 並重跑。

## 7. 結果（2026-12-10，跑完照實記）

報告：`data/intelligence_reports/duty_true_smoke.json`
（`scripts/probe_duty_day.py --mode duty --samples 12`，adapter_sweet，
12 日 × 5 題 = 60 題，CPU）。

| 臂 | 全部 | 核心職務題（Q1/Q3/Q4） | 平均延遲 | 平均序列 token |
| --- | --- | --- | --- | --- |
| `A_history`（完整歷史，plain LM） | **18/60（30%）** | 8/36（22%） | 15.2s | 78.1 |
| `A2`（同 adapter，state 讀取關閉） | 0/60 | 0/36 | 19.5s | 142.1 |
| `B_state`（state 承載） | **0/60** | **0/36** | 2.2s | 71.6 |

**判定：`probe_not_solvable`。** `A_history` 30% < 預登記的 40%，所以
`B_state` 的 0 不可解釋成「職務不在 state 裡」——它可能只是題目太難或模型太弱。
可以說的是：在這個一日 smoke 裡，**state 臂對職務題一題都沒答對，也沒答對任何
身分／更正題**；A2 也是 0，所以 B 的 0 不能歸因於 state 特有。

限制：每題 gold 是短字串、用子字串判定；12 日樣本小；只有一個 adapter。
要讓 probe 成立，需要更可答的題型或更強的基底模型，然後重跑——不是改門檻。
