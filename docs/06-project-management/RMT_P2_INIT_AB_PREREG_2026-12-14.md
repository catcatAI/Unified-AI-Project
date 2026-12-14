<!--
  FILE_PATH: docs/06-project-management/RMT_P2_INIT_AB_PREREG_2026-12-14.md
  FILE_TYPE: research preregistration
  PURPOSE: P2 initialization A/B (empty_init mem vs zeros) on one adapter
  STATUS: frozen before execution
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P2 初始化 A/B 預註冊（2026-12-14）

依據 `RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md` §P2。

## 1. 研究問題

同一個 Adapter、同一份資料與 seed，只改變 `empty_init`（`mem` vs `zeros`）時，Oracle 診斷各臂的結果是否不同？

## 2. 標籤與限制（先寫，避免事後改口）

`data/models/angela_key_channel/adapter.pt` 的 checkpoint 只存 `memory=32`、`slots=4`，**沒有** `empty_init`（RC-10）。

因此：

- 本實驗是**初始化敏感度測試**，不是「正確設定 vs 錯誤設定」。
- 不得宣稱 Adapter 訓練時一定是 `mem`；只能說「若訓練時是 mem，則……」。

## 3. 固定條件

| 項目 | 值 |
|---|---|
| Adapter | data/models/angela_key_channel/adapter.pt（SHA-256 寫入結果 JSON） |
| Base | data/models/qwen3-0.6b |
| Samples × facts | 8 × 4（32 queries） |
| Seed | 20261214 |
| memory / slots | 32 / 4 |
| slot rule | round_robin |
| key channel | true |
| read_address / hard_read | false / false（manifest 記錄） |
| device | xpu（Intel Arc B570） |
| max_gen | 24（預設） |
| 唯一變因 | `--empty-init` |

## 4. 分臂與輸出（不覆寫歷史）

| 臂 | 輸出檔 |
|---|---|
| zeros | data/intelligence_reports/rmt_oracle_decode_init_zeros_2026-12-14.json |
| mem | data/intelligence_reports/rmt_oracle_decode_init_mem_2026-12-14.json |

歷史結果 `rmt_oracle_decode_2026-12-14.json` 不動。

## 5. 精確指令

```bash
scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py \
  --adapter data/models/angela_key_channel/adapter.pt \
  --samples 8 --facts 4 --memory 32 --slots 4 \
  --empty-init <zeros|mem> --device xpu \
  --out data/intelligence_reports/rmt_oracle_decode_init_<zeros|mem>_2026-12-14.json
```

## 6. Oracle 分臂（同一份狀態統計）

zero_memory、full_memory、oracle_raw、oracle_repeat、oracle_scale（×slots 量級匹配）、random_slot（確定性錯誤槽）。

每臂記錄 `nonzero_slots`、`state_norm`、`state_norm_ratio_vs_full`。

## 7. 判讀規則（先固定）

只比較**同一指標口徑**：兩臂由同一個程式版本產生，新指標（value-only 與 legacy value+EOS 分開）可互比；與 2026-12-14 舊 JSON 比較時只能用 **legacy** 指標（F4）。

- mem 明顯改善：初始化不一致是敏感因素；後續主線固定 mem，但仍不得宣稱訓練條件。
- mem 與 zeros 相近：初始化不是主要解釋，往讀取／解碼診斷（P3）走。
- 兩臂都差：不增加訓練，進 P3 分離資訊可辨識性與生成問題。

不調整門檻、不改 seed、不挑最好的一次。

## 8. 已知混淆（照實記錄，不修）

- F1：oracle_raw 訊號量級只有 full 的 1/slots；oracle_scale 只匹配範數，不匹配方向。
- F3：EOS 是 `<|im_end|>`（回合結束符）。
- F6：自由生成品質異常，根因未定。
- F7：歸零輸入是分布外。
- 樣本 8×4，只能作機制性／探索性結論。
