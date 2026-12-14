<!--
  FILE_PATH: docs/06-project-management/RMT_P5_CONTROLS_PREREG_2026-12-14.md
  FILE_TYPE: research preregistration
  PURPOSE: P5 valid matched controls for the single-fact identifiability experiment
  STATUS: frozen before dry run
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P5 控制組修正與預註冊（2026-12-14）

依據 `RMT_STAGE_PLAN_P4_P7_2026-12-14.md` P5。固定同一 checkpoint，不訓練、不改模型。

## 1. P5-A：原控制組退化原因（已確認）

證據（`data/intelligence_reports/rmt_single_fact_ranking_2026-12-14.json`）：

- 8/8 樣本 `nonzero_slots=1`：單一事實只寫入 slot 0（round-robin，每樣本重置）。
- `oracle_raw` 遮罩到唯一非零槽 → 與 `full_memory` 是同一 state 的恆等操作；`random_slot` 遮罩到空槽 → 與 `zero_memory` 相同。
- 名次 8/8 完全相同；分數差最大約 8e-5，是 XPU 非確定性，不是內容差異。

結論：退化是**槽位佔用**造成，不是空槽 bug、資料格式、標籤或訓練方式。

## 2. P5-B：條件設計

每個樣本先產生一個目標事實（subject／relation／gold）與 3 個無關干擾事實（不同 subject，可同 relation）。候選集合固定為目標 relation 的 5 個值。

| 條件 | State | 有效槽位數 | 讀取 |
|---|---|---:|---|
| `zero` | 全零 | 0 | full |
| `target_only` | 只教目標事實 | 1 | full |
| `target_plus_distractors` | 目標＋3 干擾 | 4 | full |
| `target_plus_distractors_oracle` | 同上 | 4 | 遮罩到目標槽 |
| `target_plus_distractors_random` | 同上 | 4 | 遮罩到確定性錯誤槽 |
| `distractors_only` | 只教 3 干擾（不含目標） | 3 | full |

- 寫入順序固定：目標事實先寫（`target_plus_distractors` 系列都是 slot 0 為目標）。
- `random` 使用 `choose_wrong_slot`（絕不等於目標槽）。
- 每條件重新初始化 state 與 slot metadata。
- 無法完全匹配的部分照實記錄：`target_only` 與其他條件槽位數不同；`oracle`／`random` 是單槽讀取（量級 1/4，F1 仍成立）。

## 3. P5-C：固定的評估規則

每個條件、每題記錄：

- 候選 mean logprob（只計 value token，不含 EOS）與 gold rank。
- Top-1 命中、平均 rank、MRR（1/rank）。
- Gold teacher-forced mean logprob。
- 自由生成：normalized exact match、contains、空輸出、token 數、停止原因。
- 無效輸出（空輸出且 stop=eos）率、EOS 率。
- 有效樣本數與失敗樣本數。
- State：`nonzero_slots`、norm、norm ratio vs full。

隨機基準：top-1 = 20%、平均 rank = 3、MRR = 1/5+1/10+1/15+1/20+1/25 ≈ 0.4567。

## 4. P5-D：乾跑與停止條件

乾跑：4 samples，全部條件。判定：

- 必須確認 `target_plus_distractors` ≠ `oracle` 且 `random` ≠ `zero`（排名或分數，超過非確定性量級）。
- 任一條件空輸出率 > 0.5 → 標記該條件無效，不擴大。
- 有效樣本 < 3/4 → 停止，先修設計。
- 乾跑通過後才決定是否跑正式樣本（8 samples × 重複），不得直接擴大。

## 5. 輸出

- 乾跑：`data/intelligence_reports/rmt_single_fact_controls_dryrun_2026-12-14.json`
- 正式（若放行）：另行預註冊並使用新檔名。

不覆寫任何歷史結果。

## 6. 乾跑結果與放行判定（執行後追加，不修改前文）

> 4 samples，XPU，原始資料見上述 JSON。

| 條件 | top-1 | 平均 rank | MRR | gold mean lp | free exact | 空輸出 | 平均非零槽 |
|---|---:|---:|---:|---:|---:|---:|---:|
| zero | 0/4 | 2.25 | 0.458（＝隨機 0.4567） | -14.09 | 0/4 | 0/4 | 0 |
| target_only | 3/4 | 1.25 | 0.875 | -8.02 | 0/4 | 4/4 | 1 |
| target_plus_distractors | 3/4 | 1.25 | 0.875 | **-2.06** | **2/4** | 0/4 | 4 |
| …_oracle | 3/4 | 1.25 | 0.875 | -8.02 | 0/4 | 4/4 | 1 |
| …_random | 2/4 | 1.75 | 0.708 | -8.26 | 0/4 | 4/4 | 1 |
| distractors_only | 2/4 | 2.25 | 0.675 | -3.88 | 0/4 | 2/4 | 3 |

判定：

- **非退化：通過。** `target_plus_distractors`（gold lp -2.06）與 `oracle`（-8.02）分數差遠超非確定性；`random`（-8.26）與 `zero`（-14.09）也不同。
- `oracle` 與 `target_only` 分數幾乎完全相同（-8.0167 vs -8.0168）：目標事實寫在 slot 0，遮罩後等同只寫入目標事實——這是預期的一致性檢查，不是新資訊。
- `target_only` 與兩條遮罩臂的空輸出率 4/4（> 0.5）→ 依規則標記這三條的**自由生成**無效；其排序資料仍有效。
- 有效樣本 4/4，乾跑**放行**。
- 需要注意（尚未解釋）：`distractors_only`（完全沒有目標事實）的 gold lp（-3.88）明顯高於 `zero`（-14.09），top-1 2/4。正式分析必須以 `distractors_only` 而非 `zero` 當主要對照，否則會把「非空 state 的通用效果」誤算成記憶。
- 另一個觀察：完整四槽 state 的自由生成反而沒有 EOS 塌縮（0/4 空、2/4 完全命中），與單槽 state 的 4/4 空輸出形成對比。

正式樣本（8 samples × 重複）需另行預註冊；不得直接擴大。
