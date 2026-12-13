<!--
  FILE_PATH: docs/06-project-management/plans/RMT_ORACLE_DECODE_PREREG_2026-12-14.md
  FILE_TYPE: pre-registration
  PURPOSE: distinguish memory-value availability, slot interference and decoding failure
  STATUS: prepared; no model run performed
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# 預登記：RMT 單一事實 Oracle 解碼診斷（2026-12-14）

> 本文件先於正式執行建立。這是診斷，不是訓練；不改 adapter、不新增模型頭、不改既有門檻，也不覆寫任何歷史結果。

## 1. 研究問題

版本化 store probe 顯示：外部提供正確 fact identity／current version 後，current hit 從 26/120 上升至 47/120，但仍有 59/120 neither。下一個問題不是再設計版本規則，而是：

**在正確事實已寫入、且讀取端直接獲得正確 slot 的理想條件下，現有 RMT state 是否包含足以還原該事實值的訊息？**

## 2. 固定條件

- Base：repo 內 data/models/qwen3-0.6b。
- Adapter：明確指定既有 data/models/angela_key_channel/adapter.pt；正式執行前記錄 SHA-256。
- RMT：memory=32、slots=4、round_robin、key_channel enabled。
- 每個 sample 寫入 4 個互異合成事實；每個事實只寫一次，不包含版本更正。
- 同一個 sample 內依序詢問全部 4 個事實。
- Seed：20261214；同一份資料同時供所有臂使用。
- 所有讀取均為 write=False，避免提問改寫 state。
- 不做 optimizer step、不反向傳播、不保存新 adapter。

若 checkpoint 與固定架構不相容（例如 state_dict shape mismatch），停止並記錄，不得自行調整架構以求跑通。

## 3. 三個比較臂

| 臂 | 提供給模型的 state | 要回答的問題 |
|---|---|---|
| zero_memory | 全零 state；提問仍帶相同 fact key | 沒有記憶內容時，模型本身／key 提示能答多少？ |
| full_memory | 完整 4-slot state | 目前完整記憶讀取表現如何？ |
| oracle_slot | 只保留目標事實實際寫入的 slot，其餘 slot 歸零 | 排除其他 slot 干擾後，目標值是否可讀？ |

Oracle slot 由寫入當下的 last_written_slot 記錄，不以事後相似度猜測。每個 sample 開始時重設 probe 的 round-robin 計數與 slot metadata；這是受控單 session probe，不代表跨 session metadata 缺陷已修復。

## 4. 兩種量測分開報告

1. **Teacher-forced answer likelihood**：把正確答案 token 接在問題後，記錄答案 token 的平均 log probability、NLL、逐 token argmax 全對與否。它只測模型在正確前文下，答案 token 是否受到 state 支持。
2. **Free generation**：從問題開始自回歸生成，記錄是否包含 gold value。這才測模型能否實際把答案生成出來。

兩者不可合併成一個 recall 分數。free generation 的 hit 定義為生成字串包含 gold value；另保留原始生成文字供人工抽查。

## 5. 預先固定的判讀方式（診斷，不設成功門檻）

- oracle_slot 明顯優於 full_memory：多槽干擾／讀取選擇是重要因素。
- oracle_slot 與 full_memory 相近，且兩者優於 zero_memory：state 含有可利用的值資訊，但現行讀取器未必能穩定解碼。
- teacher-forced 明顯優於 zero_memory、free generation 卻沒有改善：值資訊可能可被條件化利用，生成／解碼路徑是候選瓶頸。
- oracle_slot 與 zero_memory 相近：在此 adapter、提示與量測下，未觀察到可用的 slot 值訊號；不能擴大成「所有 RMT 都不可能」。
- 各臂都高：先檢查資料洩漏、答案是否被 prompt 暗示、樣本是否真的獨立，再談正向結論。

不因結果不理想而更換 seed、題目、adapter、slot 規則或答案判準。

## 6. 明確不在本輪範圍內：Copy Head

目前 GatedQwenRMT 的每個 slot 保存固定數量的投影 hidden vectors；mem_write 把 trailing write-memory hidden states 映射成固定長度 state。現有 state 沒有保存「每個 memory position 對應原始哪個 token ID」的 sidecar，也沒有來源 token 的有效長度／位置映射。

因此本輪 **不宣稱測到 copy 能力或 copy 上限**。oracle_slot 只測 slot 隔離，不是 token-aligned oracle。真正 copy head 開工前，必須先設計與測試：
- teach token IDs、mask、有效長度的保存格式；
- slot eviction／overwrite 時 token metadata 同步更新；
- batch/session 隔離；
- pointer index 到 source token ID 的對齊；
- lambda=0 的 copy ablation。

在這些資料契約不存在前，不新增 pointer head，也不把 readout head 改名成 copy head。

## 7. 執行入口與安全規則

腳本：scripts/probe_rmt_oracle_decode.py

先看 help（不載入模型、不佔用 GPU）：

~~~bash
scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py --help
~~~

正式執行命令僅在使用者確認電腦空閒後使用：

~~~bash
scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py \
  --adapter data/models/angela_key_channel/adapter.pt \
  --samples 8 --facts 4 --memory 32 --slots 4 --device xpu \
  --out data/intelligence_reports/rmt_oracle_decode_2026-12-14.json
~~~

這個 8×4 的首輪是小型診斷，不是訓練。開始前仍需確認可用 RAM、XPU 狀態與 GPU 記憶體；輸出檔存在時腳本拒絕覆寫。若 smoke test 正常，再另行預登記較大樣本，不能直接把小樣本當正式結論。

## 8. 執行狀態

- Harness 與純 CPU helper tests：已完成。
- pytest tests/ai/test_qwen_rmt_slot_write.py：33 passed、1 xfailed。
- XPU 模型載入／推論 smoke test：**未執行**。
- 正式 GPU probe：**等待使用者電腦空閒並明確允許**。
- Copy Head：未開始，因 token-ID 對齊資料契約尚不存在。
