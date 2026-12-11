<!--
  FILE_PATH: docs/06-project-management/plans/DUTY_CONTINUITY_PROBE_V3_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 職務 probe v3：把可解性上限改用「adapter 開、state 關、歷史在 context」
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：職務連續性 probe v3（公平上限，2026-12-10）

> v2（二選一 logprob）仍是 `probe_not_solvable`：`A_history` 37/60（61.7%），
> `B_state` 30/60。v2 的可解性上限把 adapter 關掉，退化成 **base LM**（不是
> instruct），它本來就不擅長照格式回答。v3 只改這一點，題目、gold／foil、長度
> 正規化、判準全部不變。

## 1. 唯一的改動

| 臂 | v2 | v3 |
| --- | --- | --- |
| `A_history` | adapter 關閉，plain LM | **adapter 開、state 讀取歸零、完整歷史在 prompt** |
| `A2` | adapter 開、state 關、只有問題 | 不變 |
| `B_state` | adapter 開、state、只有問題 | 不變（評分時 `write=False`） |

理由：v3 的 A 與 B 用同一個 adapter／同一個模型，差別只在「歷史放 context」vs
「歷史放 state」。這才回答得了「state 能不能取代歷史」。

## 2. 判準（與 v2 相同，不變）

- 可解性：`A_history` ≥ 96/120（80%）。
- 職務連續性成立：`B_state` ≥ 96/120（80%）且核心題 Q1/Q3/Q4 ≥ 58/72（80%）
  且 `B_state` ≥ `A_history` − 12/120。
- 部分：B 60–80% 且高於 A2。
- 失敗：B < 60%，或沒有高於 A2。

## 3. 防作弊

- 不改題、不改 gold／foil、不改正規化、不改判準。
- A 與 B 的差別只有「歷史在 context」vs「歷史在 state」；A 不得偷看 state。
- 若 A 仍 < 80%：記為「這一版 probe 仍不可解」，停止，不再改。

## 4. 預期（跑之前寫）

若 A 明顯上升而 B 仍在 50% 附近，結論才第一次成立：
**state 沒有承載職務資訊**（不再只是「不可解」）。
若 B 也上升到 A 附近，則是 state 能取代歷史的正面證據，但仍是 smoke。

## 5. 結果（2026-12-10，跑完照實記）

報告：`data/intelligence_reports/duty_true_mc_v3.json`（`--history-arm adapter`）。

| 臂 | 全部 | 核心（Q1/Q3/Q4） | 平均 margin |
| --- | --- | --- | --- |
| `A_history`（adapter 開、state 關、歷史） | **39/60（65.0%）** | 18/36（50%） | +0.769 |
| `A2`（state 關、只有問題） | 25/60（41.7%） | 17/36（47.2%） | −0.527 |
| `B_state` | 30/60（50.0%） | 21/36（58.3%） | +0.210 |

**判定：仍 `probe_not_solvable`。** 換成 adapter 後 A 只從 61.7% 升到 65.0%，
仍遠低於 80%；所以 v2 的低上限不是「base LM」造成的，而是這個任務對
Qwen3-0.6B 本來就難。依 §3 停損：記為「這一版 probe 仍不可解」，停止，不再改。
`B_state` 的 50% 仍不可解讀。

照實記：這是第三次嘗試（自由生成、二選一、公平上限），三次都停在可解性；
在更強的基底或更簡單的題型出現之前，職務連續性無法裁決。
