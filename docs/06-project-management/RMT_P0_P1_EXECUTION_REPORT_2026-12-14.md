<!--
  FILE_PATH: docs/06-project-management/RMT_P0_P1_EXECUTION_REPORT_2026-12-14.md
  FILE_TYPE: documentation (execution report)
  PURPOSE: P0 環境／舊程序狀態與 P1 量測契約稽核；只記錄，不修復
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
  AUDIENCE: developers, agents
-->

# RMT P0／P1 執行報告（2026-12-14）

> 依據 `RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md`。
> 本輪只做 P0（保存現況）與 P1（量測契約稽核）。**沒有**啟動任何 XPU 模型載入／推論／訓練，
> **沒有**終止既有程序，**沒有**修改程式或研究條件。
> 使用者指示：找到會影響實驗結果的問題時，不直接修，先寫進報告。

## 0. 裁決

| 節點 | 狀態 | 原因 |
| --- | --- | --- |
| P0 環境與舊程序 | **完成（2026-12-14 第三輪）** | 舊程序已由使用者停止（PID 292520 不存在）；可用 RAM 11 GiB、swap 0 B、XPU 可用。先前狀態已保存於 §1 |
| P1 量測契約 | **完成** | 六項工作全部落地並通過 CPU 測試；§3 的 F1–F8 是照實記錄的解讀限制，不是 P1 工作項 |
| P2 初始化 A/B | **完成** | 報告：RMT_P2_INIT_AB_REPORT_2026-12-14.md。裁決：初始化不是主要解釋（mem 未改善），依預註冊進 P3 |
| P3 單事實辨識性 | **第一輪完成** | 報告：RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md。弱辨識訊號（3/8）；生成空輸出 7/8；控制臂退化，需修設計後重跑 |

> 第二輪（同日）已補完 P1 的第 4、5 項：probe 層 `write=False` 契約測試與完整 run manifest。
> 見 §7。

## 1. P0：現況保存（不載入模型）

### 1.1 舊程序 PID 292520

| 欄位 | 值 |
| --- | --- |
| 指令 | `train_qwen_rmt_gate.py --steps 500 … --device xpu --empty-init mem --readout-head …` |
| 啟動時間 | 2026-12-13 23:44:47 |
| 已執行 | 3 小時 41 分（檢查時） |
| CPU | 約 100%（單核） |
| RSS | 約 24.8 MB，30 threads，State R |
| 開啟的 GPU fd | 2 個 `/dev/dri/renderD128` |
| Log 結尾 | `RuntimeError: level_zero backend failed with error: 20 (UR_RESULT_ERROR_DEVICE_LOST)`（`train_qwen_rmt_gate.py:707`） |

判讀：程序在 XPU device lost 之後仍掛著（非 daemon thread 讓 Python 不退出），**沒有**有效訓練進度。

### 1.2 產物

- `data/models/angela_readout/`：**不存在**。
- `data/intelligence_reports/qwen_rmt_readout_train.json`：**不存在**。
- 因此沒有可用或半可用的 K2 adapter；不得視為有效結果。

### 1.3 資源

| 項目 | 檢查時 |
| --- | --- |
| RAM | 15 GiB 總量；976 MiB free；**3.5 GiB available** |
| Swap | 27 GiB 總量；**9.6 GiB 已用**（zram 3.8/3.9 GiB、swapfile 5.7/24 GiB） |
| 磁碟 | 938 GB，已用 142 GB（16%） |
| XPU 輕量檢查 | `torch.xpu.is_available()=True`、`device_count=1`（沒有載入 Qwen） |

**P0 完成條件未滿足**：可用 RAM < 6 GiB、swap 已大量使用、舊程序仍在。依規則我沒有殺程序、沒有重啟裝置、沒有換驅動。

## 2. P1：量測契約稽核

下列項目在工作樹版本中**已具備**：

| P1 項目 | 狀態 | 證據 |
| --- | --- | --- |
| `--empty-init` 必填 | ✅ | `required=True`，寫入結果 JSON |
| Teacher-forced 拆 value／EOS | ✅ | `value_mean_logprob`、`value_mean_nll`、`value_all_tokens_argmax`、`eos_logprob`、`eos_argmax`；legacy 欄位保留 |
| Free generation 欄位 | ✅ | `free_generation_exact_match`、`free_generation_empty`；每筆記錄 `generation.token_count`、`stop_reason`、`eos_first_token` |
| `write=False`（兩條路徑） | ✅ 程式；⚠️ 回歸測試只在模型層 | `run_teacher`／`run_generation` 都傳 `write=False`；`tests/ai/test_qwen_rmt_slot_write.py::test_read_only_turn_leaves_state_and_metadata_untouched` 鎖模型契約，但**沒有**鎖 probe 的呼叫 |
| Run manifest | ⚠️ 部分 | 有 seed、adapter/base hash、python、torch、device、empty_init、read_policy；缺 CLI、memory／slots／slot_rule／key_channel、code commit、base config 內容 |
| 資料契約測試 | ✅ | `test_fact_key_matches_training_and_heldout_paraphrases`（100 seeds × 2 模板模式）＋ reject unrelated |

驗證結果：

- `pytest tests/ai/test_qwen_rmt_slot_write.py -q` → **34 passed, 1 xfailed**。
- `py_compile scripts/probe_rmt_oracle_decode.py` → OK。
- `scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py --help` → OK（未載入模型）。
- `git diff --check` → exit 0。

## 3. 會影響結果解讀的問題（依指示只記錄，不修）

| ID | 問題 | 為何會影響結果 | 現況 |
| --- | --- | --- | --- |
| F1 | **Oracle 臂沒有量級匹配** | `mask_state_to_slot` 保留 1 個 slot 的 1× 內容、其餘歸零，總記憶量只有 full 的 1/4。oracle vs full 混淆了「隔離」與「讀取訊號變弱 4 倍」，可能解釋 oracle 的 23/32 空答案。 | 未修；建議下次 prereg 加「×slots 量級匹配」或「full 但隨機遮 3 槽」對照 |
| F2 | **訓練／推論 `empty_init` 不一致** | 2026-12-14 的 JSON 沒有 `empty_init` 欄位（P1 修正前產生），舊 probe 用 `zeros`；而 K1 adapter 是 `mem` 訓練。checkpoint 本身不記錄（RC-10），只能從本 session 的執行紀錄得知。 | 已記錄；P2 A/B 才能定量 |
| F3 | **EOS ＝ 回合結束符** | `<|im_end|>` 同時是 turn separator 與答案結尾；`eos_logprob` 量的是「回合結束」，不是抽象的序列結束。命名與解讀要小心。 | 不改；報告用語應寫「turn terminator」 |
| F4 | **新舊 JSON 指標不可直接比較** | 舊 JSON 的 `mean_logprob` 是 value＋EOS；新 JSON 多了 value-only。若把舊 `mean_logprob` 與新 `value_mean_logprob` 並排，就是不同口徑。 | P2 比較時必須用 legacy 欄位對舊資料 |
| F5 | **Manifest 不完整** | 缺 CLI／架構參數／commit，無法從 JSON 單獨重建實驗。 | RC-10 仍開 |
| F6 | **自由生成品質異常** | 2026-12-14：oracle 23/32 空、full 有重複與答非所問。根因未定；不是單純命中率低。 | 未修；P3 才處理 |
| F7 | **Oracle 仍是分布外輸入** | 其他 slot 被「歸零」，不是被移除；模型沒見過這種讀取。 | 未修；限制照記 |
| F8 | **環境干擾** | 舊程序佔 CPU、XPU 曾 device lost、RAM／swap 壓力高。 | 已記錄；本輪不跑模型 |

## 4. P2 的前置與建議（不自行執行）

P2 需要先滿足：

1. P0 資源門檻（使用者裁決 PID 292520 的去留；可用 RAM ≥ 6 GiB）。
2. 新 prereg 明確寫：同一 adapter、seed、樣本，只改 `empty_init`；每臂新輸出檔。
3. 與 2026-12-14 的舊結果比較時，只能比 **legacy** 指標（F4）。
4. 若要回答「oracle 是否真的比 full 好」，必須先處理 F1（量級匹配），否則 A/B 仍會有同一個混淆。

## 5. 本輪沒有做的事

- 沒有終止 PID 292520、沒有重啟 XPU、沒有更換驅動。
- 沒有修改 `probe_rmt_oracle_decode.py`、prereg、門檻或歷史 JSON。
- 沒有載入 Qwen、沒有跑 XPU 推論或訓練。
- 沒有 commit、push、reset、clean 或 stash。

## 6. 工作樹狀態

見本輪最後一次 `git status --short`／`git diff --check`（於回報中列出；未 commit）。

## 7. 第二輪：P1 收尾（同日）

> 本節只記錄 P1 量測契約的收尾；**沒有**啟動任何模型載入、XPU 推論或訓練，也沒有終止舊程序。

### 7.1 P0 重新檢查

| 項目 | 第一輪 | 第二輪 |
| --- | --- | --- |
| PID 292520 | 3h41m，100% CPU | **4h51m，仍 100% CPU**（同一 `train_qwen_rmt_gate.py ... --empty-init mem --readout-head` 命令） |
| 可用 RAM | 3.5 GiB | **3.7 GiB**（門檻 6 GiB） |
| Swap 已用 | 9.6 GiB | **9.9 GiB**（zram 3.7/3.9、swapfile 6.1/24） |
| XPU 輕量檢查 | available | available（`torch 2.14.1+xpu`） |

**P0 仍未完成**：資源門檻未過、舊程序仍掛著。依排程規則不殺程序、不重啟裝置。需要使用者裁決 PID 292520 的去留。

### 7.2 P1 剩餘兩項（已完成）

| P1 項目 | 本輪動作 |
| --- | --- |
| 4. `write=False` 回歸測試 | 新增 `test_probe_read_paths_pass_write_false`：以 AST 掃描 `scripts/probe_rmt_oracle_decode.py`，要求 `run_teacher`／`run_generation` 內**每個** `model()` 呼叫都必須明確傳 `write=False`（常值）。模型層的行為測試（state／slot_keys／slot_lru 不變）原本已存在。 |
| 5. 完整 run manifest | 結果 JSON 新增 `run_manifest`：完整 CLI（`sys.argv`）、seed、samples、facts、queries、memory、slots、slot_rule、key_channel、max_gen、empty_init、device 與 device_name、adapter checkpoint 的 memory／slots、base config 內容、`code_commit`、`code_dirty`、probe 腳本 sha256、python executable、platform。既有頂層欄位保留不動。 |

`code_commit`／`code_dirty` 在 git 不可用時標 `unknown`，不補猜。

### 7.3 驗證（CPU-only）

- `pytest tests/ai/test_qwen_rmt_slot_write.py -q` → **35 passed, 1 xfailed**。
- `py_compile scripts/probe_rmt_oracle_decode.py` → OK。
- `scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py --help` → OK（未載入模型）。
- `git diff --check` → OK。
- 未載入 Base Model、未佔用 XPU、歷史 JSON 未變。

### 7.4 本輪新發現、照實記錄（未修）

- `run_manifest.code_dirty` 在工作樹有 P1 修改時必為 `true`；解讀時要搭配 `code_commit`，不能把「同 commit」當成「同程式」。
- §3 的 F1–F8 仍然有效，全部未修；F1（oracle 臂沒有量級匹配）與 F4（新舊指標口徑不同）仍是 P2 解讀的前置條件。
