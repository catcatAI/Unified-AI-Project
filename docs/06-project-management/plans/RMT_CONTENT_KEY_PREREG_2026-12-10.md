<!--
  FILE_PATH: docs/06-project-management/plans/RMT_CONTENT_KEY_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: slot 位址 key 用「寫入內容」取代「未訓練的隨機投影」的 A/B
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：slot 位址 key 的來源（2026-12-10）

> 跑之前寫定。門檻沿用 `multi-fact-coexistence-r4` 的 done_when。

## 1. 查到的機制缺陷

`scripts/train_qwen_rmt_gate.py` 的 `GatedQwenRMT.forward`：

```python
write_key = self.slot_key_proj(write_block.mean(dim=1))
...
with torch.no_grad():
    ...
    self.slot_keys[index] = write_key[i].detach()
```

slot 的選擇在 `no_grad` 裡，寫入的 key 又被 `.detach()`；`slot_key_proj`
沒有任何其他使用點（全倉 grep 只有定義與這一行）。因此它**收不到梯度、從未被訓練**，
內容定址實際上是用一個**隨機投影**在定址。這可以解釋為什麼 state_lab 的
content addressing（slots_hard k=8 → 0.963）沒有轉移到 QwenRMT adapter。

## 2. 改動與假設

新增 `key_mode ∈ {proj, content}`（預設 `proj`，歷史行為不變）：

- `proj`：現行，`slot_key_proj(mean(hs_write))`。
- `content`：直接用寫入內容 `written.mean(dim=1)` 當 key（沒有新參數）。

**假設**：同一實體／屬性的更正與原句在內容上相近，`content` 會命中同一槽並覆寫，
所以 **CORR 上升、R4 不下降**；`R1` 不應變差。

## 3. 設計

- adapter：`adapter_slots4.pt`，30 samples，seed 20261206，CPU。
- 兩臂：`--key-mode proj`（已有：R1 0／R2 4／R4 1／R6 3／CORR 1）與
  `--key-mode content`（本輪）。
- 其餘完全相同（含每回合寫入；這輪不加 `--no-write-on-ask`，一次只改一個變數）。

## 4. 判準

done_when 不變：R4 ≥ 12/30、R1 ≥ 24/30、集合外 ≤ 3/30。

- 成功＝content 三條全過。
- 部分＝CORR 或 R4 明顯上升但未全過。
- 失敗＝沒有改善。

## 5. 防作弊與限制

- 不改門檻、不改題、不重跑挑 seed。
- adapter 是用 `proj` key 訓練的；推論期換成 `content` 是分布轉移。正向結果只代表
  「值得用 content key 重訓」，不代表已解決；負向結果不證明 content key 在訓練後也差。
- 若兩臂完全相同：代表 slot 選擇在這個 adapter 上根本不影響輸出，記錄後停。

## 6. 結果（2026-12-10，跑完照實記）

`adapter_slots4.pt`，30 samples，seed 20261206，CPU。
報告：`data/intelligence_reports/state_accumulation_content_key.json`。

| 指標 | `proj`（歷史） | `content`（本輪） |
| --- | --- | --- |
| R1 | 0/30 | 0/30 |
| R2 | 4/30 | 2/30 |
| R4 | 1/30 | 2/30 |
| R6 | 3/30 | 4/30 |
| CORR | 1/30 | 1/30 |
| 集合外（R1/R2/R4/R6/CORR） | 29/24/15/17/24 | 30/23/20/16/25 |

**判定：失敗（沒有改善）。** done_when 三條（R4 ≥ 12、R1 ≥ 24、集合外 ≤
3）在兩臂全不過；R4 +1、R2 −2、CORR 不變，都在 30 樣本波動內。

照實記：「`slot_key_proj` 從未被訓練」這個機制缺陷是真的（全倉只有定義與一行
no_grad 使用），但**推論期**把它換成 content key 並沒有救回來。可能是 adapter
本來就是配著那個投影訓練的（分布轉移），也可能問題不在 key。下一步若要做，應該
是**用 content key / 可訓練 key 重訓一輪**，而不是再換推論期的 key。
