<!--
  FILE_PATH: docs/06-project-management/plans/RMT_VERSION_READ_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 版本訊號只進讀取位址 key（不進記憶內容）的訓練實驗
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：版本感知的讀取位址（2026-12-13）

> 在訓練開始前寫定。門檻沿用 `multi-fact-coexistence-r4` done_when。

## 1. 動機（已量測）

- 可重現基線（round-robin＋`empty_init=mem`）：R1 27／R2 27／R4 25／R6 10／
  **CORR 1**。
- CORR 失敗時舊值勝出 28/30（位置重排後仍 24/30）。
- 三個便宜修法失敗：命中覆寫（key 幾何不可能）、年齡向量加進**內容**（壓垮多筆）、
  位置重排（無效）。

差別：之前把年齡向量加進**記憶內容**，模型得同時用它又保留值。這次年齡只進
**讀取位址 key**：`slot_repr = content + version_embed(age)`，softmax 用它選槽；
被選中的記憶內容本身不被修改。

## 2. 改動

`GatedQwenRMT(..., version_read=True)`（需 `read_address=True`）：

```
ages      = slot_lru.argsort().argsort()   # 0 = newest
slot_repr = bank.mean(dim=2) + version_embed(ages)
weights   = softmax(cos(read_query_proj(emb.mean(1)), slot_repr) / 0.1)
read_mem  = bank * (weights * slots)
```

- `version_embed` 與 `read_query_proj` 都零初始化 → **step 0 的讀取與基線
  逐位元相同**（有測試鎖住）。
- 年齡來自 `slot_lru`，新 session 會重置（本輪已修）。
- 預設關閉；歷史路徑不變。

## 3. 設計

- 起點：`adapter_slots4.pt`（基線）。這比先前 read-address 的起點更乾淨：
  它本身就是 R4 25 的那個 adapter。
- 訓練：500 步、batch 2、lr 1e-4、`--slot-rule round_robin --empty-init mem
  --read-address --version-read`、CPU。一次跑，不調參。
- 探針：同配置，30 samples，seed 20261206。

## 4. 判準

- **成功**：CORR ≥ 15，且 R1 ≥ 25、R4 ≥ 23。
- **部分**：CORR ≥ 8 但未全過。
- **失敗**：CORR < 8，或 R4 掉超過 3。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- `slot_lru` 仍是模組級 buffer（只在 `state=None` 重置）：兩個並行 session 會互相汙染；本 probe 是序列的，但照實記。
- 500 步是 smoke；負結果只說明這個形式不夠。

## 6. 結果（2026-12-13，跑完照實記）

訓練：`qwen_rmt_version_read_train.json`（500 步，4,810 秒，loss 5.62 → 2.51，
無 NaN）。探針：`state_accumulation_version_read.json`。

| 指標 | 基線 | version_read |
| --- | --- | --- |
| R1 | 27 | **12** |
| R2 | 27 | **6** |
| R4 | 25 | **4** |
| R6 | 10 | 6 |
| CORR | 1 | **4** |
| CORR 舊值／新值 | 28／1 | **14／4** |

**判定：失敗**（CORR 4 < 8，且 R4 掉 21 > 3）。

判讀：版本進位址 key 確實把「舊值勝出」從 28 壓到 14，但代價是多筆共存整個塌掉
（R4 25→4），而且新值只到 4，其餘變成兩者都不是。也就是說，讀取權重一旦偏離均勻，
這個 adapter 的記憶讀出就壞了。

到這裡，四種便宜形式（命中覆寫、年齡進內容、位置重排、年齡進位址 key）全部試過且
全部失敗。下一個形式必須是真正的架構設計（例如獨立的更正通道、或 version 作為
獨立記憶通道而非混進 content），不是再調一個開關。
