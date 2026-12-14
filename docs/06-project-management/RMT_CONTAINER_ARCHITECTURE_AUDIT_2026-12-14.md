<!--
  FILE_PATH: docs/06-project-management/RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md
  FILE_TYPE: research audit
  PURPOSE: read-only audit of the RMT memory container (shape, dtype, lifecycle, memory accounting)
  STATUS: complete; P5-F not executed
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT 記憶容器架構審計（2026-12-14）

> 只讀程式與 checkpoint；沒有訓練、沒有修改模型。P5-F 暫不執行。

## 0. 先修正一個說法

槽位差異**不是**位元、位元組或記憶體地址的差異，而是**序列位置與位置編碼**的差異：每個 slot 是 Transformer 輸入序列中固定的一段連續位置（32 個位置 × 1024 維），slot 0–3 的差別是它們在序列中的絕對位置，以及與問題 token 的相對距離。

## 1. 容器的事實

| 項目 | 實測值 |
|---|---|
| State tensor | `[1, 128, 1024]`（4 slots × 32 positions × hidden 1024），`torch.float32` |
| 浮點數總數 | 131,072 |
| 容量 | **524,288 bytes = 512.0 KiB**（FP32） |
| 位址簿 `slot_keys` | `[4, 1024]` fp32 = 16 KiB |
| `slot_lru` | `[4]` int64 = 32 bytes |
| `_write_count` | 整數計數器 |
| 持久狀態合計 | **約 528 KiB + 計數器** |
| FP16／BF16／INT8 等價容量 | 256／256／128 KiB（理論值） |

512 KiB 的計算正確。但這是**張量容量**，不是有效資訊量：容量大不代表資訊密度高，也不代表模型讀得到。

## 2. 生命週期與更新規則（程式事實）

- **初始化**：session 開始時 state=None → bank 為零（`empty_init=zeros`）或 `mem` 廣播（本輪用 zeros）；`_write_count` 在 probe 中每樣本手動歸零。
- **寫入**：每個 write 回合進行一次 forward，`written = mem_write(寫入區 hidden states)`，再由 round-robin 寫入 `slot = _write_count % slots`。**一個回合只寫一個 slot**，不是每 token 寫一次。
- **累積**：state 在回合之間傳遞；每回合寫入新 slot。第 5 次寫入會繞回並覆蓋 slot 0。沒有衰減。
- **覆寫**：round-robin 模式不做內容命中覆寫（那是 content／round_robin_hit 模式）。`key_channel` 另外把 fact key 寫進該 slot 的第 0 個記憶向量（覆蓋）。
- **讀取**：`write=False` 的回合回傳原 state（`new_state = bank.reshape(...)`），不消耗、不驅逐、不改位址簿。
- **module 級共享**：`slot_keys`、`slot_lru`、`_write_count` 是模型物件上的 buffer／屬性，跨 session 共用（已知缺陷 RC-12）；probe 每樣本手動重置才避免污染。
- **KV cache**：forward 一律 `use_cache=False`，所以**跨步沒有 KV cache**；每個生成步驟都重跑完整序列。

## 3. `mem_gate` 與 `mem_readout` 的實際作用

- **`mem_gate`**：`Linear(1024, 1)` → 每樣本一個純量 `sigmoid`，乘在整個讀取記憶上（`read_mem = g · read_mem`）。它會依問題第一個 token 的 embedding 調整整段記憶的強度。有訓練參數（`mem_gate.weight` 範數 1.42）。
- **`mem_readout`**：`Linear(1024,1024) → Linear(1024,36)`，只在舊 `QwenRMT` 解碼路徑使用（`train_qwen_rmt.py:142`）；**本 probe 的 forward 完全不呼叫它**。它在 checkpoint 裡（4.34 MB）但對 logits 沒有作用。

## 4. 4×32×1024 是完整容器嗎？

不是全部。完整「記憶狀態」是：

1. State tensor：512 KiB（內容）。
2. 位址簿：`slot_keys` 16 KiB + `slot_lru` 32 B + `_write_count`（位置與新舊資訊）。
3. 模型權重中的 `mem`（32×1024，寫入記憶基底）與 `mem_write`／`mem_gate`／`slot_key_proj` 等參數——這些是**權重**，不是每樣本狀態。

## 5. Qwen3 的實際身份

`data/models/qwen3-0.6b/config.json`：`Qwen3ForCausalLM`、28 層、hidden 1024、16 attention heads／8 KV heads、head_dim 128、intermediate 3072、vocab 151,936、tied embeddings、RoPE theta 1e6、max positions 40,960、原檔 `torch_dtype=bfloat16`、`model.safetensors` 1.5 GB。probe 以 `torch_dtype=float32` 載入，所以執行時是 FP32。

## 6. 記憶體分開計算

| 物件 | 大小 | 備註 |
|---|---|---|
| 模型權重（執行時） | 約 3.0 GB | base+LoRA+RMT 參數，FP32 |
| Adapter checkpoint 檔案 | 2.3 GB | **是完整模型快照**（含 base 權重），不是小型 LoRA 檔；磁碟上共用儲存的 tied embedding 只存一份 |
| 每樣本 State | 512 KiB | 另加位址簿 16 KiB |
| KV cache | **0** | `use_cache=False` |
| 單次 forward 活化 | 約數十 MB | hidden states 保留 29 層 × 序列長 × 1024 × 4 B；序列約 180 時約 21 MB |

State 只佔權重大小的約 0.017%。

## 7. 一個 manifest 誠實性問題（照實記錄）

`adapter.pt` 內含完整 base 權重（`base.*` 約 3.0 GB 計數、實際 unique 約 2.4 GB）。結果 JSON 的 `base_weights_sha256` 是**磁碟上 qwen3-0.6b 檔案**的雜湊，但實際使用的權重被 `load_state_dict` 覆蓋成 checkpoint 內容。因此有效權重必須以 `adapter_sha256` 為準；兩者要一起引用，不能只報 base hash。

## 8. 四個層次分開回答

| 層次 | 目前能說的 |
|---|---|
| 容量 | 512 KiB／樣本（精確算術）；有效資訊量未知 |
| 表示 | 1024 維向量；能否穩定表達事實未知 |
| 位置 | 已證實有強烈位置效應（EOS 0.750→約 0）；絕對位置與距離共變，無法分離 |
| 讀取 | 經 attention 進入 hidden states；mem_gate 為純量縮放；mem_readout 未使用 |

這四層不能互相代替，也不能用其中一層的結果宣稱另一層成立。

## 9. 對 P5-F 的影響（未執行）

P5-F 預註冊保持不變。本審計確認：槽位輪換是「序列位置」操弄，不是容量或位址操弄；報告時必須這樣描述。

## 10. Manifest 修正紀錄（M1，已完成）

修正前：結果 JSON 的 `base_weights_sha256` 是磁碟上 base 檔案的雜湊，與實際 forward 使用的權重（被 checkpoint 覆蓋）混在一起，容易誤讀成「有效權重身分」。

修正後（新結果才有此 schema，歷史 JSON 不動）：

`weight_identity` 區塊：

| 欄位 | 語義 |
|---|---|
| `effective_weights_source` | `adapter.pt loaded over qwen3-0.6b via load_state_dict(strict=False)` |
| `effective_weights_sha256` | **固定標示 `unverified: not independently computed`**（沒有獨立計算就不冒充已驗證） |
| `effective_weights_checkpoint_sha256` | 完整 checkpoint 的 SHA-256（唯一可驗證的權重身分） |
| `base_files_sha256.role` | `provenance only; these are NOT the weights used at inference` |
| `base_files_sha256.config.json`／`model.safetensors` | 原始 base 檔案來源紀錄 |

相容性：舊 JSON 的 `base_weights_sha256` 保留原位、不改寫；新 JSON 移除該頂層欄位並以 `weight_identity` 取代。`adapter_sha256` 語義不變（完整 checkpoint）。測試：`test_weight_identity_keeps_provenance_separate_from_effective_weights`。

尚未套用：4 個 `diagnose_rmt_*` 機制診斷腳本（只有 config 雜湊、沒有 weights 欄位）、`probe_version_contract.py`、`probe_state_accumulation.py`（歷史 probe，未修改）。

## 11. State session 隔離審計（M2，只讀）

### 11.1 共享狀態與使用點

| 物件 | 建立 | 讀取 | 更新 | 重置 |
|---|---|---|---|---|
| `slot_keys` [4,1024] | 模型 `__init__` buffer | read_address、content addressing、slot_keys 正規化 | 寫入時 `slot_keys[index] = write_key` | `state is None` 時歸零 |
| `slot_lru` [4] | buffer | fifo、version_top1、recency_read／order | 每次寫入 `+= 1`、`[index] = 0` | `state is None` 時歸零 |
| `_write_count` | 模型屬性 | round-robin 槽位選擇、fifo 時間戳 | 每次寫入 `+= 1` | **永不重置**（註解明言是為了重現歷史基線） |

### 11.2 是否真的跨 session 共用

**是。** 三者都掛在模型實例上；正式服務是單例模型，所以同一 process 的所有 session 共用。`state=None` 只會重置前兩者，`_write_count` 不會。既有嚴格 xfail 測試 `test_interleaved_sessions_do_not_share_the_address_book`（reason: "V1 known defect: slot metadata is shared across sessions"）就是這個缺陷。

### 11.3 三種情境

- **連續 session**：新 session 的 `_write_count` 接續前一個 → round-robin 起始槽位不同。對單事實實驗，這會直接改變事實落在哪個槽位（而位置效應已證實很強）。
- **交錯 session**：兩條對話各自持有 state，但共享位址簿 → 一方的寫入會改變另一方的 read_order／read_address 權重與 LRU 驅逐。
- **並行 session**：多執行緒對同一 buffer 做原地更新，沒有鎖 → 競態；結果依排程而定。

### 11.4 目前 probe 的隔離方式 vs 正式環境

- Probe：每個 sample 手動 `_write_count = 0`、`slot_keys.zero_()`、`slot_lru.zero_()` → 實驗內部可重現。
- 正式環境：只有 `state is None` 時重置兩者；`_write_count` 永不重置 → **得不到 probe 的隔離**。

### 11.5 最小修正方案（未實作，待驗證）

1. 把 per-session metadata 放進 state sidecar（例如 `SessionMeta` 與 state 一起回傳），模型不再持有；或
2. 過渡方案：`state is None` 時一併重置 `_write_count`，並對 forward 加鎖、明文宣告不支援並行 session；此方案會改變歷史數值，須另開實驗說明。
3. 測試設計（先寫測試，不重構）：連續（B 不繼承 A）、交錯（A 的槽位序列與單獨執行相同）、並行（無 lost update）、唯讀回合不變（已有）。

在最小方案被獨立驗證前，不改模型架構。

## 12. M3／M4 狀態（2026-12-14）

- M3 完成：`scripts/probe_rmt_p5f_position.py`（依 P5-F 預註冊；寫入順序輪換、讀取純排列、`distractors_only`、`zero`；無自由生成）。每條件記錄有效權重身分、每槽內容雜湊、達成槽位、問題位置、gold LP／rank／top-1／MRR、EOS 機率。
- 單元測試：`test_p5f_write_order_places_target_at_each_position`；全套 44 passed、1 xfailed。
- 小乾跑（2 samples，非正式）：所有條件執行成功；寫入順序斷言通過；EOS 機率在四槽 state 下約 1e-6（零 state 為 0.071）。觀察（n=2，只記錄不結論）：
  - `write_order_p0` 與 `roll_r0` 是同一 state，數值一致（一致性檢查通過）。
  - 同一名義位置下，寫入順序（p1）與純排列（r1）結果不同，且各槽內容雜湊不同 → 寫入順序確實改變了內容，符合預註冊的已知混淆。
- M4 執行前檢查清單：
  1. 預註冊雜湊 `321c25e2…`、probe 雜湊 `4944bbeb…` 與 manifest 相符（乾跑已記錄）。
  2. 有效權重身分見 `weight_identity`（adapter SHA-256）。
  3. State 與 metadata 每條件重置（`write_count=0, slot_keys=0, slot_lru=0, state=None`）。
  4. 執行前重新檢查 RAM／swap／XPU 與其他程序。
  5. 停止條件依預註冊 §6。
- **正式 P5-F 未執行。**
