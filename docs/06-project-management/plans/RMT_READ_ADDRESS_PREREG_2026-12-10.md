<!--
  FILE_PATH: docs/06-project-management/plans/RMT_READ_ADDRESS_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 讀取端以 query-key 注意力加權 slot，並用 LM loss 訓練該投影
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：讀取端內容定址（2026-12-10）

> 本檔在訓練開始前寫定。門檻沿用 `multi-fact-coexistence-r4` 的 done_when。

## 1. 動機（可重現的事實）

- `slot_key_proj` 在寫入規則裡被 `no_grad` 與 `.detach()` 包住，全倉沒有其他使用點
  → **從未訓練**。content-key 的推論期替代也失敗（R4 2/30、CORR 1/30）。
- 讀取端目前把**所有** slot 串接起來，模型無法依問題選擇要看哪個 slot。
- 在凍結 hidden states 上，學到的非線性投影可以穩健地改善查詢端定址
  （60 sessions LOSO：查詢 0.825，bootstrap 下界 0.783 > 0.75）。這 motivates 一個
  **可訓練的讀取端**。

## 2. 改動

`GatedQwenRMT(..., read_address=True)`：

```
slot_repr = bank.mean(dim=2)                 # [b, slots, d]，內容本身，可微
q_key     = read_query_proj(emb.mean(dim=1)) # [b, d]
weights   = softmax(cos(q_key, slot_repr)/0.1, dim=-1)
read_mem  = (bank * weights[:, :, None, None]).reshape(b, read_len, -1)
```

- 新增參數只有 `read_query_proj`（d×d）。
- 它會收到 LM loss 的梯度（`slot_repr` 來自 bank，不是 detached 的 buffer），
  這是與 `slot_key_proj` 的關鍵差別。
- 預設關閉；歷史路徑逐位元不變。

## 3. 設計

- 起點：`adapter_slots4.pt`，`slots=4`，`memory=32`。
- 訓練：500 步、batch 2、lr 1e-4、同一語料、CPU（本 venv 的 torch 沒有 XPU；
  這是環境事實，不是選擇）、固定 seed。一次跑，不調參。
- 推論基準（0 步）：同一 adapter 開 `--read-address`，看未訓練的權重是否已比歷史差。
- 探針：`probe_state_accumulation.py --read-address`，30 samples，seed 20261206。

## 4. 判準

done_when 不變：R4 ≥ 12/30、R1 ≥ 24/30、集合外 ≤ 3/30。

- 成功＝三條全過。
- 部分＝R4／CORR 明顯高於歷史臂（R4 1/30、CORR 1/30），但未全過。
- 失敗＝沒有高於歷史臂，或訓練後比 0 步基準更差。

## 5. 停損與限制

- 500 步是 smoke，不是完整訓練；負結果不證明架構錯，只證明「這樣短不夠」。
- 若 0 步基準已經崩壞（R1 < 0.1），先記下來，不把訓練後更差歸因於訓練。
- 不改門檻、不挑 seed、不重跑。
- 這是狀態讀取的診斷，不是智能；核心分不變。

## 6. 結果（2026-12-10，跑完照實記）

**0 步推論基準**（`state_accumulation_read_address.json`）：R1/R2/R4/R6/CORR 全部
0/30、集合外 30/30。未訓練的隨機 `read_query_proj` 讓 softmax 幾乎只讀一個錯的
slot，符合預期，也符合 §5 的「基準崩壞」。

**500 步訓練**（`qwen_rmt_read_address_train.json`，CPU，6,471 秒）：
`step 0 loss=17.6464` → `step 200 loss=nan` → `step 400 loss=nan`。
**訓練發散，這一跑無效**，不能當作架構的否證。已存下的 adapter 含 NaN，
不拿去做 probe（會得到無意義的輸出），也不列入任何比較。

**後續診斷（同日）**：零初始化、`sqrt(x²+ε)` 正規化、以及把均勻權重乘回
`slots` 都試過，仍 NaN。用最小重現腳本逐層檢查：base 的輸入與輸出都是有限值
（max 121）、loss 有限（6.14），但 backward 後只有 `mem` 與 `mem_gate` 的梯度是
NaN；**`read_address=False`（歷史路徑）也重現**。因此這是本環境的訓練路徑問題
（torch 2.15.0+cu132、transformers 5.x、CPU、Qwen3），**不是 `read_address`
造成的，也不構成架構否證**。

**根因與修復（同日，在任何有效結果之前）**：NaN 來自**空的 slot 讀取塊是精確的
0**。隔離實測（base 單獨、同一個序列）：

| 讀取塊 | backward 梯度 |
| --- | --- |
| 只有 emb（不加記憶） | 有限 |
| emb + write 的 `mem` | 有限 |
| emb + **全零 read**（128 個零向量） | **NaN** |
| emb + 小非零 read（0.001／0.02／1.0） | 有限 |

所以不是 Qwen 壞掉，而是全零 embedding 在 RMSNorm 路徑上讓 backward 出現
NaN（0 × inf）。修法：新增 `empty_init ∈ {zeros, mem}`（預設 `zeros`＝歷史行為
逐位元不變）；`mem` 用模型自己的記憶先驗填滿空槽，`slot_keys` 仍從零開始，
所以「空槽偵測」與內容定址不受影響。

**重試**：`read_address + empty_init=mem`，10 步 smoke 的 loss 5.5–10.6、無 NaN。

**500 步重試結果**（`qwen_rmt_read_address_train_v2.json`，4,689 秒；loss
5.48 → 2.54，無 NaN）。訓練後的 probe
（`state_accumulation_read_address_v2.json`，30 samples）對照歷史臂：

| 指標 | 歷史臂（proj，未訓練讀取） | read-address 500 步 |
| --- | --- | --- |
| R1 | 0/30（集合外 29/30） | **15/30（集合外 1/30）** |
| R2 | 4/30（24/30） | 4/30（**2/30**） |
| R4 | 1/30（15/30） | 4/30（**2/30**） |
| R6 | 3/30（17/30） | 3/30（**3/30**） |
| CORR | 1/30（24/30） | 4/30（**3/30**） |

**判定：部分（有實質改善，但未過門檻）。** R4 4/30 < 12、R1 15/30 < 24；
沒有全過。但這是多事實線第一次看到機制真的在運作：

- R1 從 0 到 15，集合外答案從 29/30 掉到 1/30；
- 所有臂的集合外答案都從 15–29/30 掉到 1–3/30；
- R4／CORR 各 +3。

限制：500 步只是 smoke；R4 仍低，代表「讀取端會依問題選槽」不等於「多筆事實能共存」。
是否用更多步數或調整寫入端，是需要裁決的新一輪，不在本 prereg 內。

**讀取權重診斷（2026-12-11，未預先登記，僅描述性）**：記錄每個問題第一次
forward 的讀取 top-1 slot，與目標事實的最後寫入槽比較
（`state_accumulation_read_address_v2_diag.json`）：

| 臂 | 答案 | 讀取 top-1 |
| --- | --- | --- |
| R1 | 15/30 | **30/30** |
| R2 | 4/30 | 30/30 |
| R4 | 4/30 | 30/30 |
| R6 | 3/30 | 30/30 |
| CORR | 4/30 | 30/30 |

**選槽不是瓶頸。** R1 是最乾淨的：只有一筆寫入，槽一定含該事實，讀取 top-1
30/30，但答案只有 15/30 → 問題在**值的保留／解碼**，不是定址。

同時發現一個真實缺陷：`slot_keys`／`slot_lru` 是**模組級 buffer**，`state=None`
開始新 session 時 bank 會重置，但這兩個地址簿**不會**。因此跨 session 共享地址、
空槽偵測在第二個樣本之後就失效。R1 不受影響（單一寫入）；R4／R6／CORR 的
top-1 只能當描述性（目標槽可能已被覆寫）。修法是把地址簿放進 state 或做成
per-session，屬於後續任務。

**延伸 1000 步（v3，共 1500 步，10,156 秒，loss 5.80 → 1.16）**：

| 指標 | 500 步 | 1500 步 | 讀取 top-1（1500） |
| --- | --- | --- | --- |
| R1 | 15/30 | 14/30 | 30/30 |
| R2 | 4/30 | **11/30** | 27/30 |
| R4 | 4/30 | **7/30** | 26/30 |
| R6 | 3/30 | **10/30** | 26/30 |
| CORR | 4/30 | 4/30 | 21/30 |

**判讀：多筆保留確實隨訓練改善（R2/R4/R6），但 R1 停在 ~50%、CORR 不動
（top-1 反而 30→21），全部仍低於 done_when（R4 12、R1 24）。** 這條路線單靠
更多步數不會關閉任務；下一個問題是「單筆的值為何只有一半解得出來」，那是值端
（mem_write／readout）而不是定址。
