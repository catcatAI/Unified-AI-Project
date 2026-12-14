<!--
  FILE_PATH: docs/06-project-management/RMT_P2_INIT_AB_REPORT_2026-12-14.md
  FILE_TYPE: research experiment report
  PURPOSE: P2 initialization A/B (empty_init zeros vs mem) results and judgment
  STATUS: complete; descriptive only (n=32, one seed)
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P2 初始化 A/B 報告（2026-12-14）

> 預註冊：`RMT_P2_INIT_AB_PREREG_2026-12-14.md`（先於執行凍結）。
> 本實驗是**初始化敏感度測試**，不是「正確設定 vs 錯誤設定」：Adapter checkpoint 沒有記錄訓練時的 `empty_init`（RC-10）。

## 1. 基本資訊

| 項目 | 值 |
|---|---|
| 日期 | 2026-12-14（09:51、09:53） |
| 設備 | Intel(R) Arc(TM) B570 Graphics（XPU） |
| Adapter | data/models/angela_key_channel/adapter.pt（SHA-256 `b739b6ff4a986db7…`） |
| Base | data/models/qwen3-0.6b（config SHA-256 `660db3b73d788119…`） |
| Code | d4159e2baf + 工作樹修改（`code_dirty=true`） |
| 載入 | missing_keys 0、unexpected_keys 0 |
| 規模 | 8 samples × 4 facts = 32 queries／臂 |
| Seed | 20261214 |
| 唯一變因 | `--empty-init zeros` vs `mem` |
| 原始結果 | data/intelligence_reports/rmt_oracle_decode_init_{zeros,mem}_2026-12-14.json |

## 2. 結果（六分臂 × 兩初始化）

`TF value` 只計值 token；`TF EOS` 是回合結束符 `<|im_end|>`；`legacy` 是舊的 value＋EOS 口徑（只能與歷史 JSON 比）。

### 2.1 zeros

| 臂 | contains | exact | empty | TF value | TF EOS | legacy |
|---|---:|---:|---:|---:|---:|---:|
| zero_memory | 1/32 | 0/32 | 1/32 | -15.89 | -4.42 | -11.25 |
| full_memory | 3/32 | 3/32 | 0/32 | -4.63 | -6.25 | -5.17 |
| oracle_raw | 2/32 | 1/32 | 23/32 | -8.07 | -0.66 | -5.08 |
| oracle_repeat | 7/32 | 3/32 | 1/32 | -4.42 | -7.24 | -5.46 |
| oracle_scale | 0/32 | 0/32 | 14/32 | -9.96 | -2.69 | -7.10 |
| random_slot | 0/32 | 0/32 | 25/32 | -9.08 | -0.37 | -5.57 |

### 2.2 mem

| 臂 | contains | exact | empty | TF value | TF EOS | legacy |
|---|---:|---:|---:|---:|---:|---:|
| zero_memory | 1/32 | 0/32 | 1/32 | -15.89 | -4.42 | -11.25 |
| full_memory | 1/32 | 0/32 | 0/32 | -5.63 | -10.34 | -7.32 |
| oracle_raw | 1/32 | 0/32 | 8/32 | -8.27 | -3.73 | -6.40 |
| oracle_repeat | 0/32 | 0/32 | 0/32 | -6.08 | -12.01 | -8.15 |
| oracle_scale | 0/32 | 0/32 | 5/32 | -11.70 | -4.96 | -8.93 |
| random_slot | 1/32 | 0/32 | 8/32 | -8.83 | -3.40 | -6.61 |

### 2.3 差異（mem − zeros，TF value）

| 臂 | Δ TF value | Δ TF EOS | Δ legacy |
|---|---:|---:|---:|
| zero_memory | 0.00 | 0.00 | 0.00 |
| full_memory | **-1.00** | -4.09 | -2.15 |
| oracle_raw | **-0.21** | -3.07 | -1.32 |
| oracle_repeat | **-1.65** | -4.77 | -2.69 |
| oracle_scale | **-1.74** | -2.27 | -1.83 |
| random_slot | +0.26 | -3.04 | -1.04 |

## 3. 觀察（只描述，不寫成因果）

1. **沒有觀察到 mem 改善。** 主要分臂的 teacher-forced 值 logprob 在 mem 下都略差（-0.2 到 -1.7），EOS logprob 一律更差（模型更不願意結束回合）。
2. **初始化確實有影響**（兩臂數字不同），但方向不支持「初始化不一致掩蓋了 Adapter 能力」這個解釋。
3. **狀態本身有強烈條件效果**：同一初始化下，zero_memory → full_memory 的 TF value 由 -15.89 提升到 -4.63（zeros）／-5.63（mem）。這只表示 state 改變了答案機率，不代表值可被可靠解碼。
4. **錯誤槽位較差**：random_slot（-9.08／-8.83）差於 full_memory，但兩者都是單槽遮罩，量級不同（F1），不能當成尋址能力證據。
5. **量級匹配沒有幫助**：oracle_scale（×4）在兩種初始化下都比 oracle_raw 更差，訊號放大可能使輸入更偏離分布（F7）。
6. **自由生成仍在底部**：所有分臂 contains 為 0–7/32、exact 0–3/32（zeros 只有 full 與 repeat 各 3/32）。oracle_repeat 的 7/32 是 n=32 的單一 seed 結果，不得解讀為 repeat 較優。
7. **歷史結果是 zeros 條件**：2026-12-14 舊 JSON 的 legacy 數字與本輪 zeros 臂逐位相同，證明舊結果來自 zeros 初始化。

## 4. 判讀（套用預註冊規則）

預註冊規則：

- mem 明顯改善 → 初始化是主要因素。
- mem 與 zeros 相近 → 初始化不是主要解釋，進 P3。
- 兩臂都差 → 不增加訓練，進 P3。

**裁決：初始化不是目前的主要解釋。** mem 沒有改善，甚至在 teacher-forced 值指標上略差；自由生成在兩臂都處於底部。依預註冊進入 P3（單事實解碼分層），不增加訓練步數、不改架構。

## 5. 限制

- n=32、單一 seed、單一 Adapter，只能作機制性／探索性結論。
- 無法證明 Adapter 訓練時使用的 `empty_init`，所以不能說「mem 是訓練條件」。
- F1（oracle 量級）、F3（EOS 語義）、F6（生成異常）、F7（歸零 OOD）全部仍成立。
- `code_dirty=true`：本次程式與 d4159e2baf 不同（P1/P2 修改未提交）。

## 6. 下一步

P3：單事實 teach→ask，先做**候選值排序**（只比較 value token log-likelihood，不含 EOS），再做自由生成；只有單事實可辨識後才進多事實。P3 需先寫預註冊。
