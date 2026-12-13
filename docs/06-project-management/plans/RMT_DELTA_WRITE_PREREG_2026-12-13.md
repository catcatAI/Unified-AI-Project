<!--
  FILE_PATH: docs/06-project-management/plans/RMT_DELTA_WRITE_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: delta 寫入（先抹除同一 key 的舊關聯）能否修 CORR 而不壓垮多筆
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：Delta 寫入（2026-12-13）

> 文獻對照的 E1（`RMT_READOUT_LITERATURE_2026-12-13.md`）。跑之前寫定。

## 1. 動機

- 更正失敗＝舊值勝出 28/30；所有「加版本訊號」的修法都失敗。
- Delta rule（DeltaNet、fast weights）的形式是**先抹除同一 key 的舊關聯**再寫入：
  `S ← S(I − β k kᵀ) + β v kᵀ`。
- 本專案 `state_lab` 已量到：additive rebind 0.516–0.561、**delta rebind 1.000**。

## 2. 改動

`GatedQwenRMT(..., write_rule="delta")`，在 round-robin 選定槽後：

```
β = sigmoid(beta_logit)                    # 可學習，初始 0.5
k = normalize(written.mean(dim=0))         # 寫入內容的 key
bank ← bank − β (bank·k) kᵀ                # 對所有 slot 抹除 k 方向的舊關聯
bank[index] ← bank[index] + β written      # 再把新值加進選定槽
```

- `overwrite`（預設）＝歷史行為，不變。
- `beta_logit` 是可訓練參數；訓練只更新 RMT 參數（base LoRA 凍結）。

## 3. 設計

- 起點：`adapter_slots4.pt`（可重現基線：R1 27／R2 27／R4 25／R6 10／CORR 1）。
- 訓練：500 步、batch 2、lr 1e-4、`--slot-rule round_robin --empty-init mem
  --write-rule delta`、seed 固定。**XPU**（2026-12-13 已修好）以縮短時間。
- 探針：同配置（`--write-rule delta`），30 samples，seed 20261206。

## 4. 判準

- **機制有效**：CORR ≥ 8 且 R4 ≥ 20。
- done_when：R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3。
- **否證**：CORR ≤ 5 → 理論對應不成立，停止這條。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- β 是可學習的，但只有一個 scalar；不做 β 掃描。
- k 用的是寫入內容平均（不是好 key）；這是 delta 的最小形式。若失敗，
  不代表 delta 在有好 key 時也失敗（見文獻 A 與 D）。
- 核心分不變。

## 6. 結果（2026-12-13，跑完照實記）

訓練：`qwen_rmt_delta_train.json`（500 步、1,190 秒、**XPU**、loss 5.79 → 2.52，
無 NaN）。探針：`state_accumulation_delta.json`。

| 指標 | 基線 | delta |
| --- | --- | --- |
| R1 | 27 | **15** |
| R2 | 27 | 13 |
| R4 | 25 | **0**（集合外 30） |
| R6 | 10 | 0（30） |
| CORR | 1 | 3（舊值 **11**／新值 3／都沒有 16） |

**判定：否證（CORR 3 ≤ 5）。**

照實記：

- 抹除**確實有效**：舊值勝出從 28/30 掉到 11/30。
- 但它也抹掉了其他事實：R4／R6 歸零、R1 27→15。因為 k 只是寫入內容的平均，
  不是真正的事實身分；`bank ← bank − β(bank·k)kᵀ` 對所有 slot 生效，鄰近的
  事實一起被抹掉。
- 這與文獻一致（delta 的品質取決於 key），也與我們的 key 幾何一致
  （更正 vs 無關事實 cos ≈ 0.93）。

結論：**delta 是對的寫入語意，但沒有好的 key 就不能用。** 下一步是 key（結構化身分），
不是再調 β。
