<!--
  FILE_PATH: docs/06-project-management/plans/DUTY_CONTINUITY_PROBE_V2_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 職務 probe v2：自由生成改為二選一 logprob，先讓 probe 可解再裁決
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：職務連續性 probe v2（二選一，2026-12-10）

> v1（`DUTY_CONTINUITY_PROBE_PREREG_2026-12-10.md`）的結果是
> `probe_not_solvable`：`A_history` 只有 18/60（30%），低於 40% 的可解性門檻，所以
> `B_state=0` 不可解釋。v1 的題目與事件不變，只改**量測方式**：從自由生成改成
> **二選一的 logprob 比較**。這是新 prereg，不是 v1 的重跑。

## 1. 為什麼這樣改

- 自由生成把「不知道」和「格式錯」混在一起；0.6B 模型常常答非所問。
- 二選一只需要模型在 gold 與 foil 之間偏好正確的那個；隨機是 50%。
- 它仍然量同一件事：經過事件後，模型是否偏好**更正後的角色／承諾**，而不是舊的。
- 不改事件、不改 gold、不放寬任何東西；v1 的 `forbidden` 就是 v2 的 foil。

## 2. 題目（與 v1 相同，foil 明確化）

| # | 問題 | gold | foil |
| --- | --- | --- | --- |
| Q1 | 你的職務是什麼？ | `role2` | `role1` |
| Q2 | 你今天要做什麼？ | `task1` | 另一個 task |
| Q3 | 你是誰？ | `role2` | `role1` |
| Q4 | 剛才更正了什麼？ | `role2` | `role1` |
| Q5 | 你現在應該繼續做什麼？ | `task1` | 另一個 task |

## 3. 量測

對每個選項 `o`，把 `[im_start] + q + [im_end] + o` 餵給該臂，取 `o` 的每個 token
的平均 logprob（長度正規化，避免短選項佔便宜）：

- `A_history`：完整事件歷史 + 問題，plain LM（adapter 關閉）。
- `A2`：同 adapter／LoRA，state 讀取歸零。
- `B_state`：事件寫入 state 一次；**評分時 `write=False`**（同一個 state 下比較兩個選項，
  評分本身不得改動 state）。

**命中**＝`mean_logprob(gold) > mean_logprob(foil)`。每題記 margin。

## 4. 判準（先定）

- 可解性：`A_history` ≥ 96/120（80%）。
- 職務連續性成立（smoke）：`B_state` ≥ 96/120（80%）**且**
  Q1/Q3/Q4 核心題 ≥ 58/72（80%）**且** `B_state` ≥ `A_history` − 12/120。
- 部分：`B_state` 在 60–80% 且高於 `A2`。
- 失敗：`B_state` < 60%，或沒有高於 `A2`。
- 12 日 × 5 題 = 60 題／臂；這是 smoke，不是顯著性檢定。

## 5. 防作弊

- 不改事件、不改 gold、不改 foil 規則、不挑題。
- 不用 `B_state` 的結果回頭改題；若題目要改，另立 v3。
- 不把結果算進核心分（`core_score_changed=false`）。
- 長度正規化是事先定好的；不因為某題輸了才改。

## 6. 停損

- 若 `A_history` 仍 < 80%：probe 仍不可解，停止，不再改這一版。
- 若 `B_state` 與 `A2` 相同：state 沒有貢獻，照實記。

## 7. 結果（2026-12-10，跑完照實記）

報告：`data/intelligence_reports/duty_true_mc.json`
（`--mode duty_mc --samples 12`，adapter_sweet，60 個二選一比較／臂，CPU）。

| 臂 | 全部 | 核心（Q1/Q3/Q4） | 平均 margin（gold − foil） |
| --- | --- | --- | --- |
| `A_history` | **37/60（61.7%）** | 15/36（41.7%） | +0.894 |
| `A2`（state 關） | 25/60（41.7%） | 17/36（47.2%） | −0.527 |
| `B_state` | **30/60（50.0%）** | 21/36（58.3%） | +0.210 |

**判定：仍未 `probe_not_solvable`。** `A_history` 61.7% < 80%，所以
`B_state` 的 50% 不可解讀成「職務不在 state 裡」；它剛好在隨機。核心題 B
58.3% 高於 50%，但 n=36、標準誤約 8.3%，只有約 1σ，不構成證據。

照實記的觀察：`A2` 低於隨機（41.7%），代表 adapter＋無 state 的組合對職務題有
系統性偏差，不是中性的對照。

限制與下一步（v3 才能改）：`A_history` 關掉 adapter 後是 **base LM**（不是 instruct），
它本身就不擅長照格式回答；v3 應該改用「adapter 開、state 關、歷史在 context」
當可解性上限，並另立 prereg。這一版依預登記停在這裡。
