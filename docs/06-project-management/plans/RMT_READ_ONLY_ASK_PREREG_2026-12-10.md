<!--
  FILE_PATH: docs/06-project-management/plans/RMT_READ_ONLY_ASK_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 提問回合是否該寫入 RMT state 的 A/B（機制缺陷假設）
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：提問回合的唯讀 A/B（2026-12-10）

> 在跑之前寫定。門檻沿用 `open_research_tasks.json` 的 `multi-fact-coexistence-r4`
> done_when，不放寬。

## 1. 機制假設

`scripts/probe_state_accumulation.py` 的 `ask()` 每個生成 token 都呼叫
`rmt(ids, state)`，而 `GatedQwenRMT.forward` 預設**每一回合都寫入**：

- 回傳的 state 被丟棄（`logits, _`），所以記憶體 bank 的內容不變；
- 但 `slot_keys` 與 `slot_lru` 是 in-place buffer，**在 no_grad 下真的被改**。

因此「問問題」本身會改動定址中繼資料、消耗 LRU；在 slots>1 時，問句可能把
它正想回想的那個事實標成最舊、或重綁 slot key。這是一個不靠訓練就能隔離的缺陷。

## 2. 改動

`GatedQwenRMT.forward(..., write: bool = True)`：

- `write=False` → 回傳輸入 state 不變（不寫入、不動 `slot_keys`／`slot_lru`）。
- 預設 `True`，歷史數字逐位元不變。
- `probe_state_accumulation.py --no-write-on-ask` 只在 `ask()` 傳 `write=False`。

## 3. 設計

- adapter：`adapter_slots4.pt`（slots=4，HF cache）。
- 同一腳本、同一 seed（20261206）、同一 samples=30；兩臂只差 `--no-write-on-ask`。
- 歷史臂必須先重現既有報告的數量級（R1／R2／R4／R6／CORR／集合外）。
- sanity：`adapter_sweet.pt`（slots=1）兩臂應完全相同（ask 的回傳 state 本來就被丟棄，
  slots=1 又不使用 slot metadata）；若不同，代表差異不是來自本機制。

## 4. 判準

沿用任務的 done_when（`multi-fact-coexistence-r4`）：

- R4 ≥ 12/30
- R1 ≥ 24/30
- 集合外答案 ≤ 3/30

另記（描述性，不當門檻）：CORR、R2、R6。

**成功**＝唯讀臂三條全過。**部分**＝唯讀臂比歷史臂好，但仍未三條全過。**失敗**＝沒有改善。

## 5. 防作弊

- 不改訓練、不改權重、不改題庫；只改提問時要不要寫入。
- 兩臂同 adapter、同 seed、同題。
- 不因結果調整 τ 或 slot 數。
- 若唯讀臂變好，不代表多事實共存已解，只代表「問句汙染」是其中一個成因。

## 6. 停損

- 若歷史臂無法重現既有數量級：量測環境有問題，先停。
- 若唯讀臂與歷史臂完全相同：機制假設對這個 adapter 不成立，記錄後停。
- 若唯讀臂更差：照實記，不重跑挑好看的 seed。

## 7. 結果（2026-12-10，跑完照實記）

`adapter_slots4.pt`，30 samples，seed 20261206，CPU。同一腳本、同一題庫，只差
`--no-write-on-ask`。唯讀臂：`data/intelligence_reports/state_accumulation_readonly_ask.json`；
歷史臂：`/tmp/opencode/state_accumulation_slots4_historical.json`（重跑產生，未入版控）。

| 指標 | 歷史臂（每回合寫入） | 唯讀臂（提問不寫） | 差異 |
| --- | --- | --- | --- |
| R1 | 0/30 | 0/30 | 0 |
| R2 | 4/30 | 4/30 | 0 |
| R4 | 1/30 | 5/30 | +4 |
| R6 | 3/30 | 2/30 | −1 |
| CORR | 1/30 | 0/30 | −1 |
| 集合外（R1/R2/R4/R6/CORR） | 29/24/15/17/24 | 29/23/19/21/26 | 混合 |

**判定：失敗（沒有改善）。** done_when 的三條（R4 ≥ 12/30、R1 ≥ 24/30、集合外 ≤
3/30）在兩臂全不過；R4 的 +4 與 CORR 的 −1 都在 30 樣本的波動範圍內，
而且唯讀臂的集合外答案更多。因此「提問 token 寫入 state／改動 slot metadata」
**不是**多事實共存的成因（至少不是主要成因）。不改門檻、不重跑挑 seed。

附帶照實記：歷史臂是 R1 0／R2 4／R4 1／R6 3／CORR 1，與 `state_accumulation.json`
（sweet，slots=1：R1 1／R2 4／R4 6／R6 6／CORR 6）同數量級但較低；adapter 不同，
不能當作同一量測的複現。
