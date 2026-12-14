<!--
  FILE_PATH: docs/06-project-management/RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md
  FILE_TYPE: research experiment report
  PURPOSE: P3 single-fact candidate ranking results and judgment
  STATUS: complete; descriptive only (n=8, one seed)
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P3 單事實辨識性報告（2026-12-14）

> 預註冊：`RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md`（先於執行凍結）。
> 原始結果：`data/intelligence_reports/rmt_single_fact_ranking_2026-12-14.json`。

## 1. 基本資訊

| 項目 | 值 |
|---|---|
| Adapter | data/models/angela_key_channel/adapter.pt（memory=32、slots=4） |
| Base | data/models/qwen3-0.6b |
| 樣本 | 8（單一事實／樣本，5 候選值／題，隨機 top-1 = 20%） |
| empty_init | zeros（P2 裁決固定） |
| 設備 | Intel Arc B570（XPU） |
| 讀取 | write=False（候選評分與自由生成） |

## 2. 結果

`rank_counts` 依序為 rank 1–5。

| 臂 | top-1 是 gold | 平均 gold rank | rank 分布 | free exact | free contains | 空輸出 |
|---|---:|---:|---|---:|---:|---:|
| zero_memory | 0/8 | 3.125 | 0,3,3,0,2 | 0/8 | 0/8 | 0/8 |
| full_memory | **3/8** | **2.375** | 3,1,2,2,0 | 0/8 | 0/8 | **7/8** |
| oracle_raw | **3/8** | **2.375** | 3,1,2,2,0 | 0/8 | 0/8 | **7/8** |
| random_slot | 0/8 | 3.125 | 0,3,3,0,2 | 0/8 | 0/8 | 0/8 |

## 3. 觀察（描述性）

1. **弱的辨識訊號**：full_memory top-1 3/8（37.5%）高於隨機 20%，平均 rank 2.375 優於隨機 3；zero_memory 為 0/8、3.125。n=8，不能宣稱已可辨識。
2. **兩個控制臂在本設計下退化**：
   - 單一事實時，未寫入的槽位在 zeros 初始化下本來就是零，所以 `oracle_raw` 與 `full_memory` 逐題完全相同。
   - `random_slot` 選到的是未寫入的空槽，等同 `zero_memory`，逐題完全相同。
   - 因此本輪的 oracle/random 對照**沒有提供**額外資訊；這是設計限制，不是模型結果。
3. **自由生成完全失敗且型態異常**：有 state 的兩臂 7/8 是**空輸出**（第一個 token 就是回合結束符）；無 state 的兩臂則產生了內容但 0 命中。生成路徑與 state 的互動是獨立問題（RC-05／F6）。
4. 候選評分與自由生成的落差，符合預註冊中「可辨識但生成失敗」的分支，但目前辨識證據本身仍弱。

## 4. 判讀（套用預註冊規則）

- full 優於 zero：成立（描述性），但只有 3/8，且 n=8。
- full 優於 random_slot：**不成立也無法檢驗**（兩臂退化）。
- 可辨識但 free generation 仍低 → **生成／解碼列為下一個獨立問題**，不先增加記憶容量或訓練。

**裁決：弱正向辨識訊號；生成路徑確定是獨立瓶頸；本輪不足以宣稱 state 已可靠保存可辨識值。** 不擴樣本、不改 seed；下一步先修生成異常（空輸出）與控制臂退化，再重跑。

## 5. 限制

- n=8、單一 seed、單一 Adapter。
- 控制臂退化（見 §3.2）：多事實或先填入所有槽位才能讓 oracle/random 有意義。
- F1、F3、F6、F7 仍成立；`code_dirty=true`。
- 只報描述性結果，無統計檢定。

## 6. 下一步（未執行）

1. 在預註冊中修正控制臂設計：先寫滿所有槽位（或多事實）再比較 oracle/random；不得事後改動本輪結果。
2. 診斷「有 state → 立即 EOS」：檢查首 token logits 與停止條件（RC-05），先分離「模型不想回答」與「harness 誤判」。
3. 之後才重跑單事實候選排序並擴大樣本。
