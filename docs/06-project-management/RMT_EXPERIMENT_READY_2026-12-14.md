<!--
  FILE_PATH: docs/06-project-management/RMT_EXPERIMENT_READY_2026-12-14.md
  FILE_TYPE: experiment readiness and execution plan
  PURPOSE: unify research conclusion, validated XPU runtime, safe commands and next experiment gate
  STATUS: prepared; waiting only for an available computer window
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT 研究整理與實驗就緒計畫（2026-12-14）

> **目前不是在等安裝環境。** Arc B570 的 XPU 已在隔離環境完成裝置列舉與梯度反向傳播驗證。現在只等電腦有空，才開始會佔用 GPU／記憶體的實驗。本文件列出唯一主線、實驗入口與安全條件。

## 1. 目前研究結論：版本問題已收斂，值解碼仍未解

2026-12-13 的版本契約 probe 已完成，30 個樣本、每個樣本 4 個事實，共 120 題／臂：

| 指標 | raw（v1＋v2 都寫入） | resolved（store 只寫 current） |
|---|---:|---:|
| current hit | 26/120 | **47/120** |
| 舊值洩漏 | 24/120 | **14/120** |
| neither | 70/120 | **59/120** |
| 集合外 | 72/120 | **32/120** |
| 歷史題命中 | — | 19/120 |

預登記門檻是 resolved current hit ≥80/120，實際 47/120，判定為**部分成立**，不是成功。

這組結果支持的結論是：
1. 把 fact identity／version 移到外部 store，能減少版本競爭：current hit 26→47，舊值洩漏 24→14，集合外 72→32。
2. 仍有 59/120 neither、32/120 集合外，表示主要瓶頸已轉向值的讀取與解碼。
3. 舊 R4 25/30 每組只問一個目標；版本 probe 每組四個事實全問，47/120。兩者量尺不同，不能把 R4 當成「所有事實都能回想」。
4. 這是系統原型：probe 已知 fact identity，store 是 Python dict。它沒有證明模型自己學會身分解析，也沒有改變 core score。

**因此下一步不再擴充版本規則，也不重跑整批歷史實驗。研究主線改為：在事實身分已知／選對的條件下，模型究竟能否把單一事實的值正確解碼？**

## 2. 環境狀態：已具備，不需要再找驅動

### 2.1 已驗證的 XPU 環境

2026-12-14 在本機重新執行的檢查：

| 項目 | 實測 |
|---|---|
| 裝置 | Intel Arc B570 |
| 隔離 Python | 3.12.3 |
| PyTorch | 2.14.1+xpu |
| torch.xpu.is_available() | True |
| torch.xpu.device_count() | 1 |
| F.linear + backward | 通過，輸入與權重均取得 gradient |

環境位置：
- XPU venv：~/.venvs/angela-xpu
- OpenCL ICD：~/.local/share/angela-xpu
- Intel user-space libraries：~/.local/lib/angela-xpu
- 專案一般 venv：.venv（仍與 XPU venv 分離，不要混裝）

已新增 scripts/xpu_python.sh，統一設定 OCL_ICD_VENDORS、LD_LIBRARY_PATH 並呼叫隔離 venv。從 repo 根目錄執行：

~~~bash
scripts/xpu_python.sh -c 'import torch; print(torch.__version__, torch.xpu.is_available(), torch.xpu.device_count()); print(torch.xpu.get_device_name(0))'
~~~

此命令是環境檢查，不會啟動模型訓練。XPU 環境已不再是待辦項目；每次長實驗開始前仍要重查可用 RAM、GPU 記憶體與其他程序。

### 2.2 硬體工作分工

- CPU／專案 .venv：pytest、lint、文件檢查、小型純 Python 分析。
- Arc B570／scripts/xpu_python.sh：Qwen RMT 推論 probe、需要 transformer 矩陣運算的訓練。
- 不要使用專案 .venv 的 torch 2.15.0+cu132 來判斷 Intel XPU 是否可用。
- 不要再安裝系統驅動、替換 Level Zero／OpenCL 套件；目前已工作的 user-space stack 不要動。

## 3. 本次程式與文件整理

### 3.1 K1 評估修正

scripts/train_qwen_rmt_gate.py 原先訓練路徑有傳入 fact key，但內建 held-out teach／ask 漏傳 key；舊解析器也無法涵蓋 held-out 改寫句型。已抽出共用 make_fact_key()，修正寫入與逐 token 生成的 key 傳遞，並新增配對句型測試。

因此舊訓練報告的 fact_heldout_recall: 0/30 不能再當成 K1 在正確 key 條件下的能力分數。獨立 key-channel probe 的 R1 11/30、R4 2/30 與 ablation R1 9/30、R4 5/30 仍是另一條評估路徑；K1 整體仍未通過。**這不是目前主線的下一個大型訓練任務。**

### 3.2 版本 probe 的安全修正

scripts/probe_version_contract.py 原先預設 adapter 路徑在本機不存在，且預設輸出會覆寫已存在的 version_contract.json。已修正為：
- 必須明確提供 --adapter 與 --out。
- adapter／base config 不存在時拒絕執行。
- 輸出路徑已存在時拒絕執行，寫檔採 exclusive create。
- 新結果記錄 seed、CLI、Python／PyTorch、裝置、adapter SHA-256、base config／weights SHA-256。

歷史 data/intelligence_reports/version_contract.json 保留原狀，不回填當時沒有記錄的 hash，也不重跑已完成的版本 probe。

### 3.3 已知但不阻擋下一個單值解碼診斷的缺陷

目前測試有 1 項 xfail：RMT slot metadata 在不同 session 間共享。它必須在要做多 session／跨 session 正式驗證前修復；不能把 xfail 當成通過。但單一 session 的受控解碼診斷可先獨立設計，避免把這個缺陷混進值解碼結論。

## 4. 下一個實驗：單一事實值解碼上限（Oracle）

**目的：** 不再問「版本是否選對」，而是在 fact identity 已知、目標 slot 已知的理想條件下，量測模型是否保留足夠資訊，能還原該事實的值。

正式啟動 GPU 實驗前，先完成一個小型、可測試的 probe harness。它至少要有：

1. **基線臂：** 使用既有 adapter，單筆 teach → 同一事實 ask；記錄自由生成答案與候選集合命中。
2. **Oracle 身分臂：** 題目直接提供正確 fact identity／slot，不讓模型猜是哪一筆記憶；不改寫原始記憶內容。
3. **Oracle 值對齊診斷：** 若要測 token copy，必須保留 teach 時的 token IDs、有效長度及 slot 對應；用正確 slot 與 token 對齊量測理論上限。若當前 RMT state 沒保存這些資訊，先把它列為資料路徑缺口，不可假裝已完成 copy 測試。
4. **Teacher-forced 與 free-generation 分開：** 前者測目標 token 是否可由記憶狀態支持，後者測模型能否實際生成答案；不可混成單一分數。
5. **對照：** 無記憶、一般 R1、Oracle identity、Oracle token alignment 分開報告；固定樣本、候選集合、seed、adapter、base model。
6. **失敗分類：** 選錯 slot、slot 正確但 token 資訊不足、token 有資訊但生成失敗、答案在候選集合外，分開統計。

Oracle harness 已建立於 `scripts/probe_rmt_oracle_decode.py`，其預登記在 `plans/RMT_ORACLE_DECODE_PREREG_2026-12-14.md`；純 CPU helper tests 已通過。接下來先在使用者允許且電腦空閒時做 8×4 小型 XPU smoke probe，再依結果決定是否預登記更大樣本。若 Oracle identity／token 對齊都無法還原值，停止新增模型頭，先修寫入表示或資訊保存。若 teacher-forced 可解但自由生成失敗，才研究 decoder／copy head。

## 5. 開跑前檢查與輸出規則

每次正式 run 前：
- [ ] 使用者確認電腦目前可供實驗使用。
- [ ] 重新檢查 RAM、swap、GPU 記憶體及其他重負載程序。
- [ ] 用 scripts/xpu_python.sh 確認 XPU 仍可用，並做 gradient smoke check。
- [ ] 確認 base model、adapter 路徑與 SHA-256。
- [ ] 明確指定唯一的新輸出路徑；任何已存在的結果一律拒絕覆寫。
- [ ] 保存完整 CLI、seed、裝置、Python／PyTorch 版本與模型 hash。

歷史報告、adapter、預登記與結果檔一律不覆寫。新 probe 的結果需新增 JSON，並在預登記／主表中記錄連結與結論。CPU／XPU 比較只能改 device，其他設定固定。

## 6. 目前狀態與真正的等待事項

| 項目 | 狀態 |
|---|---|
| Arc B570 XPU runtime | **已驗證** |
| 統一 XPU 啟動入口 | **已建立** |
| K1 內建評估 key 傳遞缺陷 | **已修正，單元測試覆蓋** |
| 版本 probe 覆寫風險／錯誤預設路徑 | **已修正** |
| 版本契約 probe | **已完成，部分成立** |
| 單一事實 Oracle harness | **已完成 8×4 XPU probe（2026-12-14）**；見 `RMT_ORACLE_DECODE_REPORT_2026-12-14.md` |
| 正式 GPU 實驗 | **8×4 已完成**（zero 1／full 3／oracle 2 of 32；TF −11.25／−5.17／−5.08）；更大樣本需另立預登記 |

8×4 的 XPU 診斷已於 2026-12-14 執行完成（exit 0），結果與判讀見
`RMT_ORACLE_DECODE_REPORT_2026-12-14.md`。**不再需要等硬體**。

尚未做的事（需新預登記，不在本輪）：

- 以 `empty_init=mem`（adapter 的訓練設定）重跑同一 oracle 診斷，確認設定不一致的影響。
- 更大樣本的 oracle 診斷。
- Copy head：仍缺 source token ID 對齊資料契約。


## 7. 根因診斷與排程更新（2026-12-14）

後續實驗以 [RMT 根因診斷與實驗排程](RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md) 為執行依據。新增根因登錄 RC-01～RC-12，將初始化契約、Teacher-forced EOS 混算、Free-generation 評估、生成異常、checkpoint metadata、XPU 程序與資源狀態分開追蹤。

Oracle probe 已做 CPU-only 測量修正：
- 新增必填 --empty-init {zeros,mem}，並將設定寫入 JSON。
- Teacher-forced 指標拆分 value tokens 與 EOS；保留原本 value+EOS legacy 指標。
- Free-generation 新增 exact match、空輸出、生成 token 數、EOS 結束原因；substring hit 保留作舊指標。
- Teacher-forced 與 free-generation 均使用 write=False；AST 契約測試鎖住這兩個呼叫點。
- 結果 JSON 附完整 run manifest（CLI、架構參數、empty_init、device、adapter checkpoint metadata、base config、code commit/dirty、probe sha256）。

驗證：35 passed、1 xfailed；py_compile、CLI help、git diff --check 通過。這些只證明 harness 與 helper 的 CPU 測試通過，尚未證明模型能力改善。

目前 P0 尚未完成：PID 292520 仍在 CPU 100% 執行，最近可用 RAM 約 3.5 GiB。**禁止啟動新的 XPU 模型工作**。下一個模型實驗是 matched-init A/B，但必須先完成 P0、確認 Adapter 訓練條件與資源 gate。
