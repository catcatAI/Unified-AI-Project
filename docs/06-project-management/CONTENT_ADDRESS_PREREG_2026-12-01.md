<!--
  FILE_PATH: docs/06-project-management/CONTENT_ADDRESS_PREREG_2026-12-01.md
  FILE_TYPE: documentation (pre-registration)
  PURPOSE: 內容定址＋命中覆寫＋新舊標記的門檻登記（在跑之前寫定），含尋址前置問題
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 預登記：內容定址＋命中覆寫＋新舊標記（2026-12-01）

> 本檔在**任何**新實驗開始前寫定。門檻不改；跑完照實記，不成立就不成立。前一份實驗（`SLOT_WRITE_FIX_2026-12-01.md`）的分槽寫入已證明「非衰減寫入」能把 R2/R4 拉上來，但兩個副作用讓它不能取代現行檔。本檔要處理的是那兩個副作用。

## 1. 要修的缺陷（前一份實驗量到的）

| 指標              | 現行 `adapter_sweet.pt`（slots=1） | 分槽 `adapter_slots4.pt`（slots=4） |
| ----------------- | ---------------------------------- | ----------------------------------- |
| R1 單筆           | 30/30                              | 27/30                               |
| R2                | 12/30                              | 27/30                               |
| R4                | 6/30                               | 25/30                               |
| **CORR 更正**     | **7/30**                           | **1/30**                            |
| **R4 集合外答案** | **1/30**                           | **14/30**                           |

兩個副作用的成因都是 round-robin 定址的**結構性**後果，不是訓練不足：

1. **CORR 失效**：round-robin 把「更正後的值」寫進**新槽**，舊值仍留在原槽。兩個槽都在，讀取沒有人工或學習的「哪個較新」訊號 → 模型有一半機率讀到舊值（實測 1/30）。這與 state_lab 的 rebind 結果一致：additive 寫入 rebind 只有 0.516–0.561（≈丟硬幣），而**硬內容定址的命中覆寫是 1.000、delta 是 1.000**。
2. **答案不凝聚**：同一事實散在多槽後，讀出的記憶向量混合了不同事實，答案以子字串命中（`R4`
   25/30）但整句不是規範值（14/30 在集合外）。

## 2. 前置問題：尋址（先量，不先訓）

**為什麼尋址是前置**：state_lab 的 `slots_hard`
之所以能 0.963，前提是每一步都有一個 **可比較的 key**（`self.addr(h)`
的正規化輸出），而且存進槽裡的也是同一個 key。Qwen RMT 沒有這個結構：

```python
self.mem = nn.Parameter(torch.randn(memory, d) * 0.02)
self.mem_write = nn.Linear(d, d, bias=False)
new_state = self.mem_write(hs[:, self.memory + n :, :])   # [B, memory, d]
```

`mem_write` 把寫入區塊的 hidden
states 直接壓成 32 個記憶向量，**沒有 key/value 拆分，也沒有任何「這筆是哪一筆」的帳**。所以「內容定址」在 RMT 上不是改個 index 就好，它需要先回答：**這組 hidden
states 裡有沒有一個函數，能把同一事實的寫入與提問連起來？**

`oracle_addressing` 已否證一件事：**學習式**尋址在這個規模沒學起來（12 題 full
1/12、oracle 0/12；state_lab 控制器模式 slots 0.231 vs slots_hard
0.963）。因此 stage 1 只測 **read-only（不訓練）**
的 key 函數；若連 read-only 都分不開，再談 delta 寫入就是空話，直接停。

### 2.1 候選 key 函數（三個，全部不訓練）

對每次寫入，取寫入區塊 hidden states `hs_w`（`[n_w, d]`）與提問區塊
`hs_q`（`[n_q, d]`）：

- **K1 = mean(hs_w)**：寫入的「整體語意」。問句端對應 `mean(hs_q)`。
- **K2 = 最後一個寫入 token 的 hs_w[-1]**：貼近「記住囉！」這種收尾位置的表徵。
- **K3
  = 寫入區塊中 entity 位置的 hs**（本實驗只測 K1/K2；entity 對齊需要 tokenizer
  offset，列為備援，不在本次門檻內）。

### 2.2 Stage 1 預登記門檻（先定，跑前不動）

樣本：30 組 ×
4 事實（同一個 session 內連寫 4 筆不同 entity/attr），對每個 key 函數獨立量，`scripts/probe_rmt_addressing.py`，seed
`20261201`：

| 代號 | 判準                                                                               | 門檻                  |
| ---- | ---------------------------------------------------------------------------------- | --------------------- |
| S1-a | **重述穩定性**：同一事實換一種措辭再寫一次，其 key 在 4 筆寫入 key 中的 top-1 命中 | **≥ 108/120（0.90）** |
| S1-b | 不同事實之間的平均 cos（塌陷檢查）                                                 | **≤ 0.50**            |
| S1-c | 提問 key 對「其事實」的 top-1 命中                                                 | **≥ 90/120（0.75）**  |

> **S1-a 的定義修正（跑之前，門檻數字未動）**：原稿寫成「寫入 key 對自己那筆的 top-1」，那在 cosine 上是恆等 1（`cos(k,k)=1`）的退化指標，量不到任何東西。改成**重述穩定性**：同一事實用
> `RELATIONS[attr]["train"]`
> 的兩個不同句型各寫一次（例如「記住：X的a是v。」與「X出生在v。」），第二句的 key 必須在 4 筆中命中第一句的槽。這正是「命中覆寫」成立的必要條件——同一個事實、不同說法，必須落在同一個地址。

隨機基線 1/4 =
0.25；三條門檻都遠高於基線，避免「看起來有訊號」的誤判。S1-c 是最容易死的一條（問句不會出現「記住」「是」這些寫句特徵），**不因難而放寬**。

### 2.3 Stage 1 判定規則（跑之前定）

- 任一 key 函數三條全過 → 以該函數進 stage 2（若多個通過，取 S1-c 最高者）。
- **三個函數都有一條不過 → 停止，不訓練**。記錄為「RMT 上 read-only 尋址不可行」，改走容器側外部帳本（key→slot 由
  `scripts/` 之外的容器保存），並把結果寫進任務簿。
- 部分通過（例如 S1-a/b 過、S1-c 不過）→ 記為「寫入端可分、查詢端不可分」，同樣不進 stage
  2；這是「需要學習式查詢投影」的證據，屬於另一個任務。

### 2.4 Stage 1b：去各向異性後再量（**第一次結果出來後才登記，門檻同 §2.2**）

Stage 1 第一次結果：`mean` 重述 65/120、查詢 51/120，組內 cos 0.885
vs 跨事實 0.857（間隙 0.028）；`last`
重述 58/120、查詢 32/120（隨機 30），間隙 0.027。三條門檻全不過——但失敗的方式很特定：**所有 key 在 cosine 上幾乎指向同一個方向**
（transformer hidden
state 的已知各向異性），不是「key 隨機」。所以問題從「有沒有訊號」變成「訊號被一個共同分量淹掉」。

這一步在跑之前登記，門檻與 §2.2 **完全相同**（不因第一次失敗而放寬）：

```
key = normalize( (key_raw - μ) )      μ = 其餘樣本（leave-one-sample-out）寫入 key 的平均
```

- 若 `mean_c` / `last_c` 三條全過 → 內容定址可行，stage 2 使用中心化 key，
  **μ 必須隨 payload 一起存**（d 個 float，可放進 adapter payload 的
  `addr_mean`）。
- 若中心化後仍不過 → 判定為「RMT 上 read-only 尋址不可行」，依 §2.3 停止，改走容器側外部帳本（key→slot 由容器保存，模型只負責寫入內容）。
- 中心化只用 **leave-one-sample-out** 的平均，避免把被測樣本自己算進 μ。

### 2.5 Stage 1／1b 結果（2026-12-01 晚，每次 103 秒，seed 20261201）

資料：`data/intelligence_reports/rmt_addressing.json`（`scripts/probe_rmt_addressing.py`，30 樣本 ×
4 事實 = 120 筆寫入，隨機屬性可重複）。

| key 空間      | 重述 top-1         | 查詢 top-1     | 組內 cos | 跨事實 cos | 間隙  | τ     |
| ------------- | ------------------ | -------------- | -------- | ---------- | ----- | ----- |
| `mean`（raw） | 65/120（0.54）     | 51/120（0.43） | 0.885    | 0.857      | 0.028 | 無    |
| `last`（raw） | 58/120（0.48）     | 32/120（0.27） | 0.850    | 0.823      | 0.027 | 無    |
| `mean_c`      | **90/120（0.75）** | 60/120（0.50） | 0.262    | **0.048**  | 0.214 | 0.155 |
| `last_c`      | 81/120（0.68）     | 34/120（0.28） | 0.216    | 0.072      | 0.144 | 0.144 |

門檻不變：重述 ≥ 0.90、跨事實 cos ≤ 0.50、查詢 ≥ 0.75。

> **2026-12-10 更正（舊列保留，不刪）**：上表是 2026-12-01 的快照，沒有記錄 adapter 雜湊。
> 版控中的證據 `data/intelligence_reports/rmt_addressing.json`（2026-12-02 生成，使用
> `adapter_sweet.pt`，SHA-256 `852066b4…2409eb8`）給出的是：
> `mean` 重述 73/120、查詢 53/120；`last` 61/120、32/120；`mean_c` 重述 69/120（0.575）、
> 查詢 53/120（0.44）、跨事實 cos 0.110、τ 0.177；`last_c` 66/120、34/120、cos 0.076、
> τ 0.132。2026-12-10 以同一 adapter／base／seed 重跑（輸出到暫存檔，不動版控證據），
> 逐值重現版控證據（CPU 決定性）。因此上表的 `mean_c` 90/120、查詢 60/120、跨事實 0.048
> 是**不可重現的舊快照**，已被取代。形狀不變：raw 塌陷、中心化後寫入端可分而查詢端
> 不可分、三條門檻全不過、不進 stage 2。

**判定：四組全不過 → 依 §2.3／§2.4，不進 stage 2、不訓練。**

但失敗的形狀分兩層，這個區分才是後續工作的依據：

1. **raw key 完全塌陷**：跨事實 cos 0.857、間隙 0.028
   → 未中心化時 cosine 根本不是位址空間，這也是學習式尋址（`oracle_addressing`
   12 題 full 1/12、oracle 0/12）在此預算學不起來的機制性解釋之一。
2. **中心化後訊號出現，但只夠寫入端**：跨事實 cos 掉到 0.048（塌陷解除）、間隙 0.214（所以 τ
   = 0.155 **存在**）、重述 top-1
   0.75（隨機 0.25 的三倍）。但查詢端只有 0.50（隨機 0.25 的兩倍，門檻 0.75）。這正是 §2.3 的「部分通過：寫入端可分、查詢端不可分」——**不是門檻放寬能救的差距**，而是提問句與寫入句在表徵上不對稱（問句沒有值、也沒有「記住」）。

**連帶後果**：內容定址＋命中覆寫＋新舊標記的 stage 2 **依預登記不執行**；CORR
1/30、集合外 14/30 仍然沒有已實作的修正路徑。下一步分兩條，皆為新任務：(a) 學習式查詢投影（單獨量它，不與寫入規則混在一起）；(b) 容器側外部帳本（key→slot 由容器保存，模型只管寫入內容）。

## 3. Stage 2：內容定址＋命中覆寫＋新舊標記

只有 stage 1 通過才跑。寫入規則（明確，不留解釋空間）：

```
key_i  = key_fn(hs_w)                      # stage 1 通過的函數，正規化
hit    = argmax_j cos(key_i, slot_key_j) ≥ τ
if hit and cos ≥ τ:   slot = hit            # 覆寫同一槽（rebind）
elif 有空槽:           slot = 第一個空槽
else:                 slot = version 最小的槽（LRU 驅逐）
bank[slot] = written;  slot_key[slot] = key_i;  version[slot] = t
```

**「新舊標記」的定位**：version
**不做讀取端加權**。理由：讀取端加權就是衰減，state_lab 已量到衰減型規則的容量為 0（k=8
additive
0.188）。新舊由**寫入端**表達——命中覆寫讓同一 key 永遠只有一個槽，所以「新」是覆寫的結果，不是讀取時的比較。version 只用於 (a) 槽滿時的 LRU 驅逐 (b) 診斷與容器（記載誰被取代）。

**τ 的來源**：不拍定。stage
1 量到的「不同事實平均 cos」與「同事實 cos」之間取中點，並在 stage
1 的報告裡寫出來；stage 2 不改 τ。

### 3.1 Stage 2 預登記門檻（全部成立才算修好）

同起點 `adapter_sweet.pt`、同配方（packed、facts_per_session=3、200 步、lr
1e-4、CPU、synthetic-ratio 0.5、max-len
96、slots=4），唯一差別是寫入規則（round-robin → 內容定址＋命中覆寫）。

| 代號   | 判準                 | 門檻        | 對照（slots4 / sweet） |
| ------ | -------------------- | ----------- | ---------------------- |
| P1     | R1 單筆不得退化      | ≥ 24/30     | 27 / 30                |
| P2     | R2                   | ≥ 20/30     | 27 / 12                |
| P3     | R4                   | ≥ 12/30     | 25 / 6                 |
| **P4** | **CORR 更正**        | **≥ 20/30** | 1 / 7                  |
| P5     | R4 集合外答案        | ≤ 3/30      | 14 / 1                 |
| P6     | 65 題兩面 gate：非空 | ≥ 60/65     | 見 §4                  |
| P7     | 65 題兩面 gate：正確 | ≥ 24/65     | sweet 32/65            |

P4 是本次的主要目標（前一份實驗唯一的致命傷）。P5 是**附判準**：若 P4 過而 P5 不過，記為「尋址修好、解碼仍不凝聚」，另立任務，
**不得**把 P4 的通過說成整體修好。

### 3.2 判定規則

- P1–P7 全過 → 算修好，可考慮成為推薦檔（仍需 P6/P7 的凍結題數字支撐）。
- 只有 P1–P4 過、P5 不過 → 記錄為部分成立，實驗檔上傳、`adapter_sweet.pt`
  維持現行。
- P4 不過 → 內容定址在 RMT 上沒有解決更正，如實記，不再調 τ 或步數救。

## 4. 今天的兩面 gate（stage 0，已先跑）

`adapter_slots4.pt`
的 65 題兩面 gate 在本預登記寫定前已開跑（`verify_qwen_rmt_gate.py --adapter data/artifacts/hf_upload/angela-qwen-rmt/adapter_slots4.pt`，seed
20261201），結果與判定記在 `SLOT_WRITE_FIX_2026-12-01.md`
§7 與任務簿。P6/P7 的門檻以上表為準，不隨該結果調整。

## 5. 成本與順序

1. Stage 1（尋址探針）：模型載入約 1 分鐘 +
   30×4 筆 forward，**約 5 分鐘 CPU**，不訓練。
2. Stage 2 訓練：約 17 分鐘 CPU（沿用 slots4 的配方）。
3. Stage 2 probe：約 10 分鐘。
4. P6/P7 gate：約 15 分鐘。合計約 47 分鐘；stage 1 不過則只花 5 分鐘就停。

## 6. 重跑指令（stage 1 實作後填入實際參數）

```bash
# Stage 1：read-only 尋址探針（不訓練）
./.venv/bin/python scripts/probe_rmt_addressing.py \
  --adapter data/artifacts/hf_upload/angela-qwen-rmt/adapter_sweet.pt \
  --samples 30 --facts 4 --seed 20261201 \
  --out data/intelligence_reports/rmt_addressing.json

# Stage 2：內容定址寫入（stage 1 通過後才跑）
./.venv/bin/python -u scripts/train_multiwrite.py --sessions 3000 --steps 200 --batch 1 \
  --memory 32 --slots 4 --write-rule content --max-len 96 --lr 1e-4 --device cpu \
  --synthetic-ratio 0.5 --facts-per-session 3 --packed --save-every 0 \
  --init-adapter data/artifacts/hf_upload/angela-qwen-rmt/adapter_sweet.pt \
  --save-dir data/models/content_addr --adapter-dir data/artifacts/angela_qwen_rmt_content_addr_adapter \
  --out data/intelligence_reports/content_addr_train.json
./.venv/bin/python scripts/probe_state_accumulation.py \
  --adapter data/artifacts/angela_qwen_rmt_content_addr_adapter/adapter.pt --samples 30 \
  --out data/intelligence_reports/content_addr_accumulation.json
./.venv/bin/python scripts/verify_qwen_rmt_gate.py \
  --adapter data/artifacts/angela_qwen_rmt_content_addr_adapter/adapter.pt --samples 30 \
  --out data/intelligence_reports/content_addr_gate_verify.json
```

（`--write-rule content`
是待實作的參數；實作完成後本節指令即為可重跑版本，若介面變動，只改這一段並在 §7 記原因。）

## 7. 已知風險（跑之前寫下）

1. **只覆寫槽 0**：state_lab 的 token 直寫模式量到「均勻式定址一直打槽 0（k=4 時 0.57）」。RMT 上若 key 函數塌陷（S1-b 不過），命中覆寫會退化成單槽覆寫，R2/R4 會掉回 slots=1 的水準。
2. **查詢/寫入不對稱**：問句沒有值、也沒有「記住」，S1-c 可能遠低於 S1-a。這是真實的資訊不對稱，不是量測問題；若它發生，正確結論是「需要學習式查詢投影」，不是放寬門檻。
3. **解碼不凝聚與尋址無關**：P5 可能不受內容定址影響。已在 §3.1 標為附判準，不混算。
4. **單一 seed**：沿用前一份實驗的限制；P2–P5 的差距需遠大於樣本噪音才有意義。
5. **τ 只校準一次**：若 stage
   1 的兩群 cos 重疊（同事實 < 不同事實），τ 不存在，stage
   2 直接不跑，記為「無可分的尋址間隙」。
