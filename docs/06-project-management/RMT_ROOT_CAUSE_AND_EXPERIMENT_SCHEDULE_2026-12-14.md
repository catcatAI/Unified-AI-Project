<!--
  FILE_PATH: docs/06-project-management/RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md
  FILE_TYPE: research control plan
  PURPOSE: root-cause register and gated experiment schedule for RMT usable-result failure
  STATUS: active; execution gated by local resource/process state
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT 根因診斷與實驗排程（2026-12-14）

> 本文件將「每次通知才跑一個實驗」改成依賴條件驅動的研究排程。排程不是定時器，也不會在背景自動啟動 GPU 工作；每個節點完成後，依結果選擇下一個分支。歷史 JSON、Adapter、報告一律保留，不覆寫、不挑最好的一次。

## 0. 目前總判斷

**目前沒有可用結果，不等於已證明 RMT 記憶表示本身不可用。** 現有證據混合了至少四種問題：

1. 值訊息是否真的保存在 state；
2. 訓練時與推論時的初始狀態／提示條件是否一致；
3. 讀取後能否透過正確的生成或候選評分路徑取回值；
4. 實驗是否用正確指標量到上述能力。

Oracle 8×4 的 Teacher-forced 數據顯示 state 條件對正確答案序列的平均 logprob 有明顯影響；但 free generation 很差。這只能說「在指定 teacher-forced 條件下，state 改變了答案序列的條件機率」，不能直接說 state 已能可靠解碼，也不能直接把全部問題歸因於 decoder。

本輪排程的第一目標是**先修正可確認的實驗條件與測量缺口**，再做最小根因實驗；不先增加模型複雜度。

## 1. 根因登錄表

狀態定義：
- **已確認**：由程式／結果直接證實。
- **高度可疑**：有直接線索，但尚未做隔離 A/B。
- **未知**：沒有足夠證據。
- **非當前阻斷**：已知缺陷，但本輪單一 session 實驗可隔離。

| ID | 層次 | 根因／疑點 | 證據與目前判斷 | 狀態 | 修復／驗證 |
|---|---|---|---|---|---|
| RC-01 | 訓練－推論契約 | Adapter 的 empty_init 與 probe 不一致 | 舊 probe 程式固定 empty_init=zeros；使用者指出 Adapter 訓練條件為 mem。訓練程式明確將 mem 與 zeros 作為不同初始化路徑。首輪 4 筆事實寫入前，未使用的 slots 仍會參與讀取，因此初始化可能影響後續寫入表示。 | 高度可疑 | 對同一 Adapter、seed、樣本與其他條件，分別跑 mem／zeros A/B；正式 probe 現已要求明確傳入 --empty-init，並記錄結果 metadata。先確認 Adapter 的實際訓練來源，不能只依檔名推定。 |
| RC-02 | 評估 | Teacher-forced span 把 EOS 算進答案平均值 | probe 的 answer = encode(gold)+[eos]，answer_start 到 target 序列末端，因此 mean_logprob 與 all-token argmax 包含 EOS。報告稱其為答案 token 指標，實際上是 value tokens + EOS。 | 已確認 | 將 value-token likelihood 與 EOS likelihood 分開；保留舊指標並標示 legacy，不覆寫歷史 JSON。 |
| RC-03 | 評估 | Free-generation 命中採 substring，未保存 exact 指標 | 程式計算 exact，但輸出只保存 free_contains_gold；substring 可能把長回答中的偶然包含算命中。空答案、EOS 首 token、長度與停止原因也未成為獨立彙總欄位。 | 已確認 | 同時保存 normalized exact、candidate-set hit、substring（只作相容舊結果）、generated token count、stop reason、empty output。 |
| RC-04 | 推論控制 | Generation 必須是唯讀 | 目前檢查到的工作樹版本已在 run_generation 呼叫 write=False；需用測試固定此契約，防止未來回歸。Teacher-forced 路徑也應保持 write=False。 | 已確認目前版本為唯讀；需防回歸 | 加測試或抽出 read-only generation helper；讀取不應修改 state、slot metadata、write counter。 |
| RC-05 | 生成品質 | 生成出現空字串、重複、亂碼、答非所問 | Oracle 23/32 空答案；full 有重複／答非所問；max_gen=24 且 greedy。未保存 EOS 首 token、停止原因與輸出長度分布。 | 已確認現象；根因未知 | 先不調 temperature／repetition penalty。先驗證 tokenizer special IDs、停止條件、logits 對齊、輸入模板，再做最小生成控制組。 |
| RC-06 | 資料／提示 | Teach 與 ask 的表述及 key 是否一致 | teach 使用「記住：X 的 R 是 V」；ask 使用「X 的 R 是什麼」。key helper 與既有測試已修正，但需要在正式 probe 中逐筆記錄 canonical fact key／relation identity 是否相同。 | 部分已驗證 | 加資料契約測試：同一 fact 的 teach/ask key 相同，不同 subject/relation key 不碰撞；記錄每筆資料而不暴露隱含答案到 ask。 |
| RC-07 | State 表示 | Hidden state 可能保留粗略關聯，但不足以精確還原值 | Teacher-forced mean logprob：zero -11.25、full -5.17、oracle -5.08；但樣本小且 RC-01/02 尚未排除。 | 高度可疑，尚不可定論 | 先完成 RC-01～06，再做單事實／多事實 matched-init 診斷；加入候選值排序測試，分離「資訊可辨識」與「自由生成」。 |
| RC-08 | 模型訓練 | Readout head 訓練可能未完成／XPU 裝置失效 | PID 292520 仍以 100% CPU 執行，原命令為 XPU readout 訓練；先前回報 UR_RESULT_ERROR_DEVICE_LOST。 | 當前執行阻斷 | 不自行殺程序或假定訓練仍有效。先保存程序狀態、log、輸出與檔案時間；由使用者／OpenCode 判斷是否安全停止。確認 checkpoint 完整性前，不把它當成有效 Adapter。 |
| RC-09 | 環境 | RAM／swap 壓力與 XPU 長程序互相干擾 | 最近資源快照：可用 RAM 約 3.5 GiB，zram 約 3.5/3.9 GiB、swapfile 約 5.4/24 GiB；PID 292520 CPU 100%。 | 已確認目前資源不適合新模型工作 | 資源門檻不滿足時只做 CPU 文件／測試；不啟動 XPU probe/training，不殺其他程序騰資源。 |
| RC-10 | Checkpoint 契約 | checkpoint 未必記錄完整訓練條件 | probe 對缺少的 memory／slots metadata 使用預設值；訓練儲存路徑曾只保存 state_dict 與 memory。empty_init、slot_rule、key_channel、seed 等條件可能無法從檔案完整追溯。 | 高度可疑 | 新 checkpoint 加 manifest：base hash、adapter hash、memory、slots、empty_init、slot_rule、key_channel、readout_head、seed、CLI、資料版本、程式 commit/hash。舊 checkpoint 缺失欄位標記 unknown，不補猜。 |
| RC-11 | 架構／資料契約 | Copy Head 缺 source token-ID 對齊 | 現有 state 是固定長度投影 hidden vectors，沒有原始 token ID、有效長度與 position map。 | 已確認 | Copy Head 暫停；先定義 token sidecar、slot eviction 同步、session isolation、pointer index mapping，再單獨預登記。 |
| RC-12 | State 生命週期 | slot_keys／slot_lru 跨 session 共用 | 既有 xfailed 測試已知；本 probe 每個 sample 手動 reset。 | 非當前單 session 阻斷；正式多 session 阻斷 | 不把 xfail 當 pass。單 session 解碼診斷與跨 session 正式能力分開排程。 |

## 2. 實驗排程：依賴關係與停止條件

### P0 — 保存現況與解除執行阻斷（不載入模型）

**目的：** 確保下一次數據不是在未知程序／資源狀態下取得。

工作：
1. 保存 PID 292520 的完整 command、狀態、CPU/RSS、開始時間、輸出 log、相關 checkpoint 檔案與時間戳。
2. 不自行 kill；先判定程序是否仍有有效訓練進度、是否持有 renderD128、是否已失去 XPU context。
3. 檢查 data/models/angela_readout 與 qwen_rmt_readout_train.json 是否產生、是否完整；不把半成品視為可用 Adapter。
4. 等待 RAM／swap 壓力解除。此節點完成前，不執行任何 XPU 模型載入或推論。

完成條件：
- 舊程序狀態已被記錄，且由使用者決定保留或停止；
- 無未知的高負載模型程序；
- free -h 顯示可用 RAM 至少 6 GiB，且 swap 不持續增加；
- XPU 可用性檢查通過。只做輕量裝置檢查，不在資源未達標時載入 Qwen。

### P1 — 修正量測契約（CPU-only）

**目的：** 先確保測量的就是想測的能力。

工作：
1. Oracle probe 要求明確指定 --empty-init，禁止默認值掩蓋訓練條件。
2. Teacher-forced 指標拆成 value token span 與 EOS token；兩者各自記錄 mean logprob、NLL、all-token argmax。
3. Free generation 同時記錄 exact match、candidate-set hit、substring legacy hit、空輸出、EOS 首 token、生成 token 數與停止原因。
4. 檢查 write=False 對 teacher-forced 和 free-generation 兩條路徑均生效；測試 state 與 session metadata 不變。
5. 每個結果 JSON 寫入完整 run manifest；缺失的歷史 metadata 一律標 unknown。
6. 加入資料契約測試：同一事實 teach/ask key 一致；不同事實 key 不應因模板相似而相同。

完成條件：
- CPU pytest 通過；
- py_compile、CLI help、git diff --check 通過；
- 不載入 Base Model、不佔用 XPU；
- 舊 JSON 完全不變。

### P2 — 初始化條件 A/B（小樣本 XPU，第一個模型實驗）

**研究問題：** 首輪 Oracle 低分是否主要受 empty_init 不一致影響？

固定：
- 同一 Adapter 與 Base Model hash；
- 同一 8 samples × 4 facts、seed 20261214；
- memory=32、slots=4、round_robin、key_channel=true；
- 只變更 empty_init：mem vs zeros；
- 每臂新輸出檔，絕不覆寫 2026-12-14 歷史結果；
- teacher-forced／free generation 使用修正後的指標。

前置條件：
- P0、P1 全部完成；
- Adapter 的訓練來源已核對；若無法證實訓練時 empty_init，將 A/B 定義為初始化敏感度測試，而非「正確設定 vs 錯誤設定」；
- 資源門檻通過。

判讀：
- mem 明顯改善：首輪 zeros 結果不能代表 Adapter 在訓練條件下的能力，後續主線固定 mem。
- mem 與 zeros 相近：初始化不一致不是主要解釋，往讀取／解碼診斷走。
- 兩臂都差：不能直接增加訓練；進 P3 分離資訊可辨識性與生成問題。

### P3 — 單事實解碼分層（小樣本，依 P2 結果預登記）

**目的：** 區分 state 沒有值資訊、值資訊不可辨識、自由生成失敗。

依序測試：
1. 單事實 teach→ask；zero state vs full state。
2. 固定候選值集合的 teacher-forced candidate ranking（每個候選只比較 value token log-likelihood，不含 EOS）。
3. 自由生成 exact match。
4. 只有單事實可解後，才做 4 facts coexistence 與 oracle slot。
5. 所有對照使用相同 prompt、同一資料、同一 adapter、同一 init、同一 tokenizer。

判讀：
- 候選排序也接近 chance：state 表示／讀取路徑未提供可辨識值訊息。
- 候選排序高、free generation 低：優先修生成／解碼，不先加記憶容量。
- 單事實可解、多事實失敗：才研究多槽干擾、容量與 slot interaction。
- Oracle 與 full 有差：回頭檢查讀取權重與 slot 混合。
- Oracle 與 full 無差：不再把 slot selection 當首要瓶頸。

### P4 — 訓練資料與 Adapter 修復

只有 P3 定位出訓練不足或 state 表示不足，才進入此節。

先確認：
- 訓練與 probe prompt 是否同分布；
- fact key 是否在 teach/ask 同一身份；
- 每筆事實是否有明確 token span；
- loss 是否只計算答案區間；
- state 是否在 session 邊界重置；
- checkpoint 是否完整記錄設定；
- 訓練中是否出現 NaN、梯度為零、梯度爆炸、XPU device lost；
- validation 是否與訓練資料分離。

採最小可辨識的單因子修復；每次只改一項，並保留 baseline Adapter。

### P5 — Copy Head 資料契約（獨立研究線）

只有在確定「值可由 state 條件化辨識，但生成路徑需要精確複製來源 token」後才啟動。

先定義並測試：
- source token IDs；
- source attention mask 與有效長度；
- 每個 slot 對應的來源 token 範圍；
- overwrite／eviction 時 sidecar 同步；
- batch/session 隔離；
- pointer index→source token ID；
- copy gate 與 lambda=0 ablation。

在資料契約測試通過前，不訓練 Copy Head。

## 3. 排程規則（避免每次通知一個實驗）

- 排程節點按 P0→P1→P2→P3→P4/P5 推進；P3 的分支由 P2/P3 結果決定。
- OpenCode 可以在同一工作委託中連續完成所有 CPU-only 節點。
- XPU 節點必須先通過資源 gate；若不通過，停止在該節點並保存狀態，不得自動排隊在背景執行。
- 每個 XPU 任務一次只執行一個；不得與 K2 training、其他模型載入或長時間 GPU 工作並行。
- 每個實驗都先寫 preregistration，再執行；變更參數即視為新實驗。
- 失敗也要保存 log、環境、部分輸出與失敗分類；不可把失敗 run 當成完成。
- 不允許自動增加樣本、改 seed、挑最好的一次或覆寫舊結果。
- 不以「模型跑完 exit 0」當成實驗有效；還要通過資料、指標、條件與產物完整性檢查。

## 4. 本機當前狀態（2026-12-14 檢查）

- PID 292520 仍在執行：train_qwen_rmt_gate.py --steps 500 ... --device xpu --empty-init mem --readout-head。
- 該程序約 100% CPU，RSS 約 42 MiB；先前使用者回報 XPU UR_RESULT_ERROR_DEVICE_LOST，程序仍掛著並持有 renderD128。
- 最近資源快照：可用 RAM 約 3.5 GiB；zram 約 3.5/3.9 GiB；swapfile 約 5.4/24 GiB。
- 結論：**P0 未完成；目前禁止啟動新的 XPU 模型實驗。** 不殺程序、不重啟裝置、不更換驅動。

## 5. 已做的程式準備

- scripts/probe_rmt_oracle_decode.py 已新增必要的 --empty-init {zeros,mem} 明確參數，並將其寫入結果 JSON。
- 目前工作樹版本的 free-generation 呼叫使用 write=False；P1 必須加回歸測試，防止讀取路徑意外寫入 state。
- 下一步是補齊 P1 指標與測試，不是立刻重跑模型。
- 本文件只新增排程與根因登錄，不代表 P0/P1 已完成，也不代表任何模型能力已修復。

## 6. 本輪決策

**暫停模型訓練與 XPU 推論。先修量測，再做 matched-init A/B。**

我們要追求的不是讓數字變漂亮，而是每一輪都能排除至少一個根因，讓下一個結果比上一個更可解釋。
