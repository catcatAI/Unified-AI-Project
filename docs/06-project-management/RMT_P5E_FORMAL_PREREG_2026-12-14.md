<!--
  FILE_PATH: docs/06-project-management/RMT_P5E_FORMAL_PREREG_2026-12-14.md
  FILE_TYPE: research preregistration
  PURPOSE: formal single-fact identifiability experiment with matched controls
  STATUS: frozen before execution; waiting for review
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P5-E 正式單事實辨識實驗預註冊（2026-12-14）

前置：`RMT_P5_CONTROLS_PREREG_2026-12-14.md`（乾跑通過）。本文件鎖定正式條件；**未執行前不得產生正式數據**。

## 1. 研究問題

在固定 checkpoint、四槽 State 條件下，加入正確的目標事實是否對模型辨識正確答案產生可重現的增益？

即：當其他 State 條件相同，`target_plus_distractors` 是否真的優於 `distractors_only`？

## 2. 條件（鎖定）

同一 checkpoint（`data/models/angela_key_channel/adapter.pt`，SHA-256 由執行時 manifest 記錄）、同一 base、`empty_init=zeros`、memory=32、slots=4、round_robin、key_channel=true、read_address=false、hard_read=false、max_gen=24、seed=20261214。

| 條件 | 寫入 | 讀取 |
|---|---|---|
| `zero` | 0 | 全零 state |
| `target_only` | 目標 1 次 | full |
| `target_plus_distractors` | 目標＋3 干擾（共 4 次） | full |
| `target_plus_distractors_oracle` | 同上 | 遮罩到目標槽 |
| `target_plus_distractors_random` | 同上 | 遮罩到確定性錯誤槽 |
| `distractors_only` | 4 干擾（共 4 次） | full |

### 2.1 相對乾跑的預定變更（鎖定前修正，非事後調整）

- `distractors_only` 由 3 次寫入改為 **4 次寫入**：乾跑顯示 3 寫入的 state 範數比 4 寫入低約 15%、槽位數 3 vs 4，不匹配。正式版兩組都是 4 次寫入、4 槽非零，唯一差別是 slot 0 放的是目標事實或第 4 個干擾事實。
- 自由生成同時記錄 `exact_match` 與 `normalized_match`（乾跑只有 exact）。

### 2.2 無法匹配、照實記錄的部分

- 目標固定寫入 slot 0（round-robin 起點）。**本實驗結論只適用於 slot 0。**
- 各事實文字的 token 長度不同（教導句 9–16 tokens），無法完全匹配；逐筆記錄。
- `target_only` 與 `oracle`／`random` 只有 1 個非零槽，與四槽組不匹配；只作次要對照。

## 3. 樣本與獨立性

- 8 個 samples，由 seed 20261214 依序抽出的不同 fact/session；樣本清單在執行後由 JSON 的 records 完整保留。
- **獨立單位 = 8 個 fact/session。**
- **同一樣本重複推論 = 2 次**（另行初始化 state 與重新 teach），只用來量 XPU 數值變異，**不增加獨立樣本數**。
- **不同 XPU 執行次數 = 1**（單一 probe 執行內含 2 次推論）。

## 4. 指標（鎖定）

主要（配對，樣本層級）：

- `Δ LP = gold mean logprob(target_plus_distractors) − gold mean logprob(distractors_only)`。
- Gold rank 與 MRR（兩條件各自的 1/rank，及配對差）。
- Top-1 accuracy。

次要：

- Free-generation exact match、normalized match。
- Empty-output rate、無效輸出率（空輸出且 stop=eos）。
- 各樣本的有效性與非零槽數核對。

## 5. 分析（鎖定）

- 印出每個樣本的配對差值，不只平均值。
- 平均、中位數、最小／最大值。
- 95% bootstrap 區間：對 8 個配對差值重抽樣，10,000 次，seed 20261214。
- 2 次推論的重複差（同一樣本、同一條件）作為數值變異量級。
- 不使用 p 值宣稱顯著性；n=8 只作描述性與區間報告。

## 6. 排除與停止條件（先固定）

排除：只在執行錯誤或 logits 非有限值時排除該樣本／條件，並記錄原因。空輸出**不**排除排序指標；某條件空輸出率 > 0.5 時，該條件的自由生成標記為無效。

停止（不擴樣、不改條件）：

- 控制組無法匹配（`distractors_only` 非四槽，或 slot 0 不是目標）。
- 有效樣本 < 8（或 < 6 時直接停止）。
- 原始資料或 manifest 不完整。
- 新的空輸出塌縮或 device 錯誤。

## 7. 結果能支持什麼（先寫）

| 結果 | 可支持 |
|---|---|
| 目標組明顯優於 distractors_only（LP 與 rank 一致） | 有目標事實辨識增益的證據 |
| 只有 gold LP 改善 | 有條件機率訊號，未證明可可靠回答 |
| Ranking 改善、生成仍失敗 | 有辨識訊號，生成是獨立瓶頸 |
| 目標組與 distractors_only 相近 | 尚無足夠證據證明目標事實的獨立貢獻 |
| 結果高度不穩定 | 目前方法重現性不足 |

## 8. 獨立檢查

執行完成後，由另一個 AI 評估者（不同模型家族／獨立上下文）只取得原始 JSON、本預註冊與評分規則，獨立核對摘要與排除項；執行者不得自行決定哪些結果算成功。

## 9. 輸出

`data/intelligence_reports/rmt_single_fact_controls_formal_2026-12-14.json`（不覆寫任何歷史檔）。

## 10. 鎖定紀錄

鎖定時的程式 SHA-256（執行 manifest 會再記錄一次；若不同即代表鎖定後被改動）：

| 檔案 | SHA-256 |
|---|---|
| `scripts/probe_rmt_single_fact_controls.py` | `567a56c21479e74fe78d27da02aee9c6ae66f16e2c0cdf620896ac57467530f5` |
| `scripts/probe_rmt_single_fact.py`（共用 helper） | `7af104ef99e0b9afbc83dca9d5830354c944602b9c84ffeb53c33bd8cd017c05` |
| `scripts/probe_rmt_oracle_decode.py`（共用 helper） | `68fb4b04c598b3c93fc7392587c469f4b262db3d53077387d91a6b7a90102b30` |

驗證狀態：`py_compile`、`--help`、flake8 通過；`pytest tests/ai/test_qwen_rmt_slot_write.py` → 42 passed、1 xfailed。
