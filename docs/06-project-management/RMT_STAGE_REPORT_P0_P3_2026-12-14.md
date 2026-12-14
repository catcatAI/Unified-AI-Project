<!--
  FILE_PATH: docs/06-project-management/RMT_STAGE_REPORT_P0_P3_2026-12-14.md
  FILE_TYPE: research stage report
  PURPOSE: consolidated P0-P3 status, evidence, judgments, limitations and next queue
  STATUS: interim; descriptive results only
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT 階段性報告：P0–P3（2026-12-14）

> 本報告只彙整與判斷，不取代各階段自己的預註冊與報告。所有數字均來自 Repository 內的原始 JSON；沒有覆寫任何歷史結果。
> 對應排程：`RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md`。跨專案協調：`THREE_REPO_RESEARCH_PROGRAM_2026-12-14.md`。

## 0. 一句話總結

**初始化不一致不是主要解釋；單事實候選排序出現弱的正向辨識訊號（3/8，隨機 20%）；自由生成在有 state 時幾乎全部是空輸出，生成路徑確定是獨立瓶頸。目前仍不足以宣稱 RMT 是可靠記憶引擎。**

## 1. 各階段狀態

| 階段 | 狀態 | 主要證據 |
|---|---|---|
| P0 環境與舊程序 | **完成** | 舊程序已由使用者停止；可用 RAM 11 GiB、swap 0 B、XPU 可用 |
| P1 量測契約 | **完成** | probe 修正＋manifest＋唯讀契約測試；CPU pytest 通過 |
| P2 初始化 A/B | **完成** | `RMT_P2_INIT_AB_REPORT_2026-12-14.md`；初始化非主要解釋 |
| P3 單事實辨識性 | **第一輪完成** | `RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md`；控制臂退化待修 |
| P4 訓練／Adapter 修復 | 未啟動 | 需 P3 定位 |
| P5 Copy Head | 未啟動（暫緩） | 缺 source token-ID 對齊契約 |

## 2. P0：環境與舊程序

歷史：`train_qwen_rmt_gate.py --steps 500 … --device xpu --empty-init mem --readout-head` 在 XPU `UR_RESULT_ERROR_DEVICE_LOST` 後仍以 100% CPU 掛起約 5 小時，持有 renderD128；當時可用 RAM 只有 3.5–3.9 GiB、swap 9.6–9.9 GiB。

- 沒有 `data/models/angela_readout/`，也沒有 `qwen_rmt_readout_train.json` → 沒有可用或半可用的 K2 Adapter。
- 我沒有終止程序；使用者自行停止後，重新量測：PID 不存在、RAM 11 GiB、swap 0、`torch.xpu.is_available()=True`。
- 判斷：P0 完成條件全部滿足。程序遺留檔案與 log 未清理。

## 3. P1：量測契約

工作樹中的 probe 現在具備：

| 項目 | 狀態 |
|---|---|
| `--empty-init {zeros,mem}` 必填並寫入 JSON | ✅ |
| Teacher-forced 拆分 value tokens 與 EOS；保留 legacy 口徑 | ✅ |
| Free generation：exact、contains、empty、token 數、停止原因、EOS 首 token | ✅ |
| `write=False` 於 teacher-forced 與 free generation 兩條路徑 | ✅（AST 契約測試鎖住） |
| 完整 run manifest：CLI、memory/slots/slot_rule/key_channel、device、adapter checkpoint metadata、base config、commit/dirty、probe sha256 | ✅ |
| 資料契約：同一事實 teach/ask key 一致、無關文字被拒 | ✅ |

驗證：`pytest tests/ai/test_qwen_rmt_slot_write.py -q` → **42 passed, 1 xfailed**；`py_compile`、`--help`、flake8、`git diff --check` 全部通過。

**已記錄但未修的解讀限制（F1–F8）**：oracle 量級只有 full 的 1/slots；新舊指標不可直接比較；EOS 是回合結束符；manifest 曾不完整（已補）；生成品質異常；歸零輸入 OOD；環境干擾。

## 4. P2：初始化 A/B

預註冊：`RMT_P2_INIT_AB_PREREG_2026-12-14.md`。Adapter checkpoint 只存 memory=32／slots=4，沒有 `empty_init` → 定位為**初始化敏感度測試**。

Teacher-forced value mean logprob（zeros → mem）：

| 臂 | zeros | mem | Δ |
|---|---:|---:|---:|
| zero_memory | -15.89 | -15.89 | 0.00 |
| full_memory | -4.63 | -5.63 | -1.00 |
| oracle_raw | -8.07 | -8.27 | -0.21 |
| oracle_repeat | -4.42 | -6.08 | -1.65 |
| oracle_scale | -9.96 | -11.70 | -1.74 |
| random_slot | -9.08 | -8.83 | +0.26 |

- 沒有觀察到 mem 改善；EOS logprob 在 mem 下一律更差。
- 舊 2026-12-14 結果的 legacy 數字與 zeros 臂逐位相同 → 歷史結果是 zeros 條件。
- 同一初始化下 zero→full 由 -15.89 到 -4.63／-5.63：state 有條件效果，但不證明值可被可靠解碼。
- `oracle_scale`（×4）比 `oracle_raw` 更差 → 範數匹配不等於有效匹配，放大可能加重 OOD。

**裁決：初始化不是主要解釋。** 不增加訓練、不改架構。

## 5. P3：單事實辨識性（第一輪）

預註冊：`RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md`。單一事實、5 候選值、只計 value token。

| 臂 | top-1 是 gold | 平均 rank | free exact | 空輸出 |
|---|---:|---:|---:|---:|
| zero_memory | 0/8 | 3.125 | 0/8 | 0/8 |
| full_memory | 3/8 | 2.375 | 0/8 | 7/8 |
| oracle_raw | 3/8 | 2.375 | 0/8 | 7/8 |
| random_slot | 0/8 | 3.125 | 0/8 | 0/8 |

觀察：

1. 弱的辨識訊號：37.5% vs 隨機 20%，平均 rank 2.375 vs 3；n=8，不可宣稱已可辨識。
2. **控制臂退化**：單一事實＋zeros 初始化下，未寫入槽位本來就是零，所以 `oracle_raw ≡ full`、`random_slot ≡ zero` 逐題相同。本輪對照沒有額外資訊。
3. **有 state → 幾乎立即 EOS**（7/8 空輸出）；無 state 時反而生成內容但 0 命中。生成與 state 的互動是獨立問題。
4. 候選評分與自由生成落差符合「可辨識但生成失敗」分支，但辨識證據本身仍弱。

**裁決：弱正向訊號；生成路徑是獨立瓶頸；需修控制臂設計與樣本量後重跑。**

## 6. 跨階段方法論問題（照實記錄，未修）

| ID | 問題 | 影響 |
|---|---|---|
| M1 | EOS 是 `<|im_end|>` 回合結束符 | 舊指標把「值」與「結束回合」混在一起 |
| M2 | 新舊指標口徑不同 | 只能以 legacy 欄位與歷史 JSON 比較 |
| M3 | oracle_raw 量級 1/slots；oracle_scale 只匹配範數 | oracle vs full 混淆隔離與訊號強度 |
| M4 | 歸零輸入是分布外 | oracle 分臂可能低估能力 |
| M5 | 單事實下 oracle/random 控制臂退化 | P3 第一輪對照無效 |
| M6 | 有 state 時生成立即 EOS | 生成量測不可用，根因未定 |
| M7 | Adapter checkpoint 缺訓練 metadata | 無法證明訓練時 empty_init／slot rule／seed |
| M8 | n=8／32、單一 seed、單一 Adapter | 只能作機制性／探索性結論 |
| M9 | `code_dirty=true` | 同 commit 不等於同程式 |

## 7. 三專案狀態（本輪範圍）

| 研究線 | 本輪狀態 |
|---|---|
| Unified-AI-Project | P0–P3 如上述；未 commit |
| ACQJ | 只做 S6 盤點（見 `THREE_REPO_RESEARCH_PROGRAM` §15）：B/C 未正式凍結、封存集未建立、無校準案例、異源評估者未到位 |
| Mainspace | 本輪未執行；仍依其唯一 NEXT 文件 |

## 8. 產物與驗證

新增：

- `scripts/probe_rmt_single_fact.py`
- `data/intelligence_reports/rmt_oracle_decode_init_{zeros,mem}_2026-12-14.json`
- `data/intelligence_reports/rmt_single_fact_ranking_2026-12-14.json`
- 預註冊與報告：`RMT_P2_INIT_AB_{PREREG,REPORT}_2026-12-14.md`、`RMT_P3_SINGLE_FACT_{PREREG,REPORT}_2026-12-14.md`

修改（未提交）：

- `scripts/probe_rmt_oracle_decode.py`（六分臂、manifest、git metadata）
- `tests/ai/test_qwen_rmt_slot_write.py`（唯讀契約、控制臂 helper、候選排序測試）

驗證：CPU pytest 42 passed／1 xfailed；XPU 三次執行皆 exit 0；`git diff --check` OK。未 commit、未 push、未清理工作樹。

## 9. 下一批工作佇列

1. ~~**診斷「有 state → 立即 EOS」**~~（2026-12-14 完成 P4-B/C/D，見 `RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md`）：已定位在模型輸出層（base LM head），不是 harness 或停止條件；與確認句語義、量級、事實內容無單獨關係。Readout head 在 probe 中未啟用，adapter 內也沒有其參數；adapter 訓練來源不可追溯 → 依指示轉入 P5。
2. **P5 控制組修正與重新預註冊**（進行中，2026-12-14）：退化原因已確認（單一事實只有 1 個非零槽）；新控制條件已實作並完成 4-sample 乾跑，非退化判定通過。正式預註冊 `RMT_P5E_FORMAL_PREREG_2026-12-14.md` 已寫入並鎖定程式雜湊，**待審核後才執行正式樣本**。
3. 重跑單事實候選排序並擴大樣本；結果穩定後才進多事實尋址。
4. ACQJ：建立最小校準集並試跑評分手冊（§15.3）。
5. Mainspace：依唯一 NEXT 做 CPU 文件／純軟體驗收。

不得在 1–2 完成前增加訓練步數、擴大架構或啟動 Copy Head。
