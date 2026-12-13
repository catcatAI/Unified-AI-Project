<!--
  FILE_PATH: docs/06-project-management/SESSION_STATE_OWNERSHIP_2026-12-13.md
  FILE_TYPE: documentation (static audit)
  PURPOSE: V1：RMT 路徑上所有可變狀態的 owner／lifetime 與跨 session 污染風險
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# Session 狀態所有權審查（V1，2026-12-13）

> 這份只做靜態追蹤與測試規格，不重跑歷史實驗。依據：
> `RMT_FACTOR_TABLE_2026-12-13_v2.md` §5 V1。

## 1. 方法

逐一列出 `GatedQwenRMT`（`scripts/train_qwen_rmt_gate.py`）在 forward 中會**突變**的
欄位，記錄 owner、生命週期、重置點、以及兩個 session 交錯時會不會互相影響。
「session」指一次從 `state=None` 開始、跨多回合的連續互動。

## 2. 所有權表

| 欄位 | 類型 | 目前 owner | 重置時機 | 交錯 session 風險 |
| --- | --- | --- | --- | --- |
| `slot_keys` | buffer `[slots, d]` | model instance | `state=None` | **高**：B 的寫入改掉 A 的地址簿 |
| `slot_lru` | buffer `[slots]` | model instance | `state=None` | **高**：B 的寫入改掉 A 的新舊排序 |
| `external`（two-tier） | Python list | model instance | `state=None` | **高**：B 的舊記憶混進 A 的檢索 |
| `_hot_ids` | list of set | model instance | `state=None` | **高**：去重會拿 B 的版本比 A |
| `_slot_used` | list of bool | model instance | `state=None` | **高**：同上 |
| `_write_count` | int | model instance | **從不重置**（為了基線可重現） | **中**：round-robin 相位是全域的；A 的下一筆位置受 B 影響 |
| `last_read_weights`／`last_written_slot`／`last_write_mean`／`last_read_order`／`last_read_mask`／`last_retrieved`／`last_aux_loss` | 診斷用 | model instance | 每次 forward 覆寫 | 低（只是診斷；但兩個 session 的讀數會蓋掉） |
| `mem`、`mem_write`、`mem_gate`、`slot_key_proj`、`age_embed`、`version_embed`、`read_query_proj`、`aux_head` | parameters | model instance（權重） | 不重置 | 無（唯讀權重） |

`stateful_runtime.py` 的持久化狀態是**per-session 目錄＋鎖**，這一層沒有問題。

## 3. 發現

1. 序列（一次只跑一個 session）是安全的：`state=None` 會清空地址簿。
2. **交錯或並行 session 不安全**：所有 session 共用同一組 mutable metadata；
   一個 session 的寫入會改變另一個 session 的後續讀寫。
3. `_write_count` 刻意全域，因為 2026-12-01 的 round-robin 基線是在全域計數下量的。
   要改成 per-session 就得先重新量基線，不能默默改。
4. 這些狀態都不在 `CoreState` 裡，所以存檔／載入不會帶走它們；重啟後的
   addressing 是全新的，而不是延續。

## 4. 測試規格

### 4.1 已加入的示範測試（xfail，strict）

`tests/ai/test_qwen_rmt_slot_write.py::test_interleaved_sessions_do_not_share_the_address_book`

- A 寫一筆 → B 開新 session（重置共用地址簿）→ A 帶自己的 state 回來讀。
- 期望：A 的讀取順序以 A 的最新 slot 為第一。
- 現在：B 的 metadata 讓第一順位變成 B 的 slot，所以測試失敗 → 標記
  `xfail(strict=True)`。
- 修好後會 XPASS，strict 會讓它轉紅，強迫移除標記。

### 4.2 修法（尚未實作，需裁決）

- 把 session metadata 放進 `CoreState.tensors`（或 per-session store），以
  `session_id` 索引；`_write_count` 先用相容旗標保留全域行為，直到基線重量。
- 驗收：交錯 A／B 與各自單獨跑，A 的答案與讀取順序必須一致；並行則需要鎖。

## 5. 這不是什麼

- 不是「重新宣稱 state 沒有記憶」；它只說 metadata 的 owner 錯了。
- 不改變任何已報告的分數；序列 probe 的結果不受影響。
- 不是重跑舊實驗的許可。
