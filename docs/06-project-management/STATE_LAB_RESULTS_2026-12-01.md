# 從 0 開始的狀態實驗室：寫規則決定什麼（2026-12-01）

這一輪不是又一個 Qwen 探針。它把「多筆共存」拆成可以在 CPU 上一次跑完、且每一步都能直接檢查的量，然後用跑前登記的門檻裁決。四個產出：

1. `tiered_state`
   的三個容器硬傷修掉，並證實原本的「26/30 可讀」是**查表**，不是表徵。
2. `state_lab`：同一個任務、同一個控制器，只換寫規則 → 容量曲線與 rebind 行為。
3. 對「不同大小的模型是否需要不同容量／甜點」給出可測的形狀，以及對 0.6B 線的含義。
4. 同一個寫入規則接進生產類
   `SlotMemoryCore`（默認關、舊路徑逐位元不變、行為測試守住），並讓那個類自己在同一格上拿到分數（附錄 A、附錄 B）。附錄 A 同時記了一個 null：round-7 的 char-level 任務在 100
   epochs 內沒學會拼值，所以那個任務上換寫規則分不開。

---

## 一、P0：容器（`apps/backend/src/ai/core/tiered_state.py`）

三個缺陷都無法從任何分數看出來，只能讀代碼：

| 缺陷                    | 原狀                                                                   | 修法                                                                                                                                                      |
| ----------------------- | ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 槽位是**位置**定址      | `for slot, i in enumerate(fine)`：同一組 item 換插入順序 → 不同 tensor | 以內容位址（`hash(key) % 16`、再 hash、再 key/value）排序後探測填空；`state_digest` 可驗證「同集合 → 同 tensor」                                          |
| 壓縮區**只寫不讀**      | `decode` 只掃 16 個精細槽；第二層是死代碼                              | 壓縮區 item 也登記進 codebook；解碼回傳**候選**（`source="container:compressed"`、`confidence ≤ 0.5`、撞 bin 標 `contradiction`），因為 hash 累加本質有損 |
| 未知 hash **偽造 item** | `reverse.get(pair, ("unknown","unknown"))` 回傳兩個看起來像資料的 item | 預設拋 `TieredStateError`（codebook 沒跟著 state 走＝可攜性失敗）；`strict=False` 才回 `unknown:<hi>:<lo>` 標記                                           |

`tests/ai/test_tiered_state.py`
由 4 個測試增到 7 個（順序不變性、壓縮層可讀且有標記、未知 hash 必須拋錯）。

### 讀出探針的真 hold-out（`scripts/probe_tiered_gru_readout.py`）

原本訓練與評估都抽同一個 4×4＝16 個 `(key,value)`
配對，所以「26/30」量到的是**記住 16 個輸入向量**。現在把配對切成 12 訓練 /
4 未見（同 key 詞表、同 value 詞表，只有組合是新的），chance = 1/4：

| 條件                             | 結果                                                                 |
| -------------------------------- | -------------------------------------------------------------------- |
| seen（訓練見過的配對，30 抽樣）  | **30/30 = 1.000**                                                    |
| unseen（同 vocab、未見過的配對） | **0/30 = 0.000**（chance 0.25）                                      |
| 裁決                             | **lookup-table：容器存的是指向外部 codebook 的 hash 指標，不是內容** |

這不是「GRU 不行」：seen
100% 證明狀態格式可被真實引擎讀取。問題在**格式本身**——hash 之後每個值都是不透明碼，沒有任何可組合結構，所以「學到讀 state」不會遷移到新事實。原 26/30 應降級為「16 項 codebook 讀表」。

---

## 二、state_lab：任務與儀器（`scripts/state_lab.py`）

MQAR 式 episode：`k` 個 key 各綁一個 value，中間夾從未提問的 filler key，最後
`Q, key` → 輸出該 key 的 value（只評最後位置）。`V=16`（chance
1/16＝0.0625）、`K=32`。

五個臂共用同一個控制器與同一個 gate，**只有寫規則不同**：

| arm        | 規則                                                        | 狀態浮點數 |
| ---------- | ----------------------------------------------------------- | ---------- |
| `none`     | 提問步把 `h` 與 read 都清零                                 | —          |
| `gru`      | 只有 GRU hidden（`--binding h`）                            | d          |
| `additive` | `S ← (1-g)S + g v kᵀ` / token 模式 `S += v kᵀ`，read 正規化 | d²         |
| `delta`    | `S ← S + g(v − S k)kᵀ`                                      | d²         |
| `slots`    | `width//2` 個槽，內容定址＋命中原地覆寫（上限語義）         | d²         |

**跑前登記**（寫在檔案 docstring，未事後改動）：`none`
每個 k 都必須 ≤0.15；`delta` 容量至少要是 `additive`
的 2 倍，否則記「容量不是規則問題」。

### 儀器錯誤一：`none` 不是「無記憶」

第一次跑，`none` 在 k=1 得
**1.000**，登記規則因此宣告整個網格作廢。規則錯了，不是跑錯了： `r=0`
時 GRU 的 hidden 仍把那一筆 value 帶到提問步。於是拆成 `none`（提問步清零
`h`，純泄漏斷言）與 `gru`（只有循環狀態，量 width 個浮點自身的容量）。修正後
`none` 在四個寬度、三個 k 的最大值是 **0.0771**（chance 0.0625）→ 任務不漏答案。

### 儀器錯誤二：單測抓到兩個真 bug

`tests/test_state_lab.py` 的不變量測試逼出兩個實作錯誤，兩者都會讓整張表失真：

1. **讀取方向反了**：`q·S`
   取到的是「v 在 q 上的投影」（純量方向），不是存進去的 v。正解是 `S q`。
2. **delta 寫成插值**：`(1-g)S + g(v − Sk)kᵀ` 在 `g=1` 時把整個狀態丟掉。正解是
   `S + g(v − Sk)kᵀ`。

現在單測釘住：單筆綁定兩臂都精確；`g=1`
時 delta 對同一 key 重綁回傳新值、且舊 key 仍在；additive 在 `g=1`
會忘記舊 key（這正是它需要學習 gate 的取捨）。

---

## 三、容量：狀態寬度，不是訓練預算

token 直寫模式（key/value 直接來自 embedding，控制器不介入），400 步、batch
32、2 seeds、recall 門檻 0.90：

| arm      | d   | k=4   | k=16  | k=32  | 容量 k* |
| -------- | --- | ----- | ----- | ----- | ------- |
| none     | 8   | 0.056 | 0.065 | 0.057 | 0       |
| none     | 16  | 0.066 | 0.060 | 0.076 | 0       |
| none     | 32  | 0.053 | 0.073 | 0.055 | 0       |
| none     | 96  | 0.057 | 0.065 | 0.077 | 0       |
| additive | 8   | 0.954 | 0.597 | 0.356 | **4**   |
| additive | 16  | 0.998 | 0.974 | 0.868 | **16**  |
| additive | 32  | 1.000 | 1.000 | 0.989 | **32**  |
| additive | 96  | 1.000 | 1.000 | 1.000 | **≥32** |
| delta    | 8   | 0.929 | 0.480 | 0.240 | **4**   |
| delta    | 16  | 0.999 | 0.916 | 0.606 | **4**   |
| delta    | 32  | 1.000 | 1.000 | 0.998 | **32**  |
| delta    | 96  | 1.000 | 1.000 | 1.000 | **≥32** |

> `k*` 的定義：最大的 k 使**所有 seed** 的 recall 都 ≥ 0.90（不是均值）。所以
> `delta@d16` 的 k=16 均值 0.916 但 min 0.898，不計入容量；`additive@d32`
> 的 k=32 min 0.988 才算進去。

讀法：

- **additive 的容量跟著寬度 d 走**（k* = 4／16／32／≥32 對 d =
  8／16／32／96；d≥16 時 k* ≈ d，d=8 時退化到 d/2）。與 ACL 2025 的 state-size
  scaling（recall 近線性隨 state
  size）一致；也與 2610.34553 的「容量隨寬度上升」同向。
- **delta 沒有容量優勢**：d≤16 反而更差（0.480／0.606），d≥32 才追平。它在低維把高度相關的 key 互相扣掉，代價是幅度資訊。所以「delta 提升容量」是誤讀；它提升的是 rebind（下一節）。
- **穩定性貼著容量邊界惡化**：2
  seed 的 spread 在遠離邊界時是 0.000–0.018，在邊界（d=8、k=32 additive）是
  **0.103**。這與 2610.34553 的「跑到 100% 但保不住」是同一個現象：不穩定不是全域常數，是「在容量邊界附近」。

### 槽式存儲：容量等於槽數

內容定址 + 命中原地覆寫（上限語義；不換出、不淘汰）：

| d   | 槽數 | k=4   | k=16  | k=32  | 容量    |
| --- | ---- | ----- | ----- | ----- | ------- |
| 8   | 4    | 1.000 | 0.285 | 0.149 | **4**   |
| 16  | 8    | 1.000 | 0.532 | 0.271 | **8**   |
| 32  | 16   | 1.000 | 1.000 | 0.516 | **16**  |
| 96  | 48   | 1.000 | 1.000 | 1.000 | **≥32** |

recall ≈ `min(1, 槽數/k)`：8 槽在 k=16 是 0.532 ≈ 8/16、k=32 是 0.271 ≈
8/32；16 槽在 k=32 是 0.516 ≈
16/32。**槽數就是硬容量，容量不隨訓練或寬度之外的任何東西移動。**

### 槽式的失敗版本（同樣重要）

同一支臂改用「學習式軟尋址」時（`addr` 投影 +
softmax 權重寫入，scale=4），k=4 只有
**0.299–0.348**，且**完全不隨寬度改善**（d=8→96 都是 ~0.3）。原因有兩個，都可驗證：
`mem_k`
全零時第一個 softmax 是均勻的，第一筆被攤到所有槽；寫入權重 <1 時是**混合**而非覆寫。這正是「soft
write 不覆寫」的機制指紋，也是 rebind 那節的伏筆。

> 出處說明：這組 0.299–0.348 存在 `state_lab_capacity.json` 的 `slots@*`
> 列，是**修正前**的軟尋址版本跑出來的，HEAD 的 `slots`
> 臂已改成硬覆寫，因此那一列是存檔證據、不能由現在的代碼重現。兩組並列時請看臂名：`slots（軟尋址）`
> vs `slots（硬覆寫）`。

---

## 四、rebind：只有會「覆寫」的機制存活

同一 key 先綁 `v1`、後綁 `v2`，答案是 `v2`：

| arm             | d=16, k=4 | d=16, k=16 | d=96, k=4 | d=96, k=16 |
| --------------- | --------- | ---------- | --------- | ---------- |
| additive        | 0.516     | 0.517      | 0.547     | 0.561      |
| delta           | **1.000** | **1.000**  | **1.000** | **1.000**  |
| slots（硬覆寫） | **1.000** | **1.000**  | **1.000** | **1.000**  |

additive 的 ~0.52 不是 chance（0.0625），而是「兩個值都留著、無法說哪個是現在」→ 近似丟硬幣。這與 DeltaNet（arXiv
2406.06484 一系）的機制主張一致：delta 修的是**重綁**，不是容量；而硬內容定址的槽之所以也全對，是因為命中同一位址就是覆寫。**只有「累加式」寫法在這格掉一半。**

---

## 五、控制器模式：k≥8 的斷崖（判讀已由第六節更正）

`--binding h`（key/value 由 GRU hidden 投影產生，生產的形狀）：

| d=96 設定              | additive                            | delta                  |
| ---------------------- | ----------------------------------- | ---------------------- |
| k=4, 1,200 步, lr 3e-3 | **0.638**（2 seeds，min **0.320**） | **0.980**（min 0.971） |
| k=8, 1,200 步, lr 3e-3 | 0.188                               | —                      |
| k=8, 3,000 步, lr 1e-2 | 0.195                               | —                      |
| k=8, 3,000 步, lr 3e-3 | 0.293（spread 0.145）               | —                      |

兩件事同時成立：

- **k=4 的 additive 是雙峰的**：2 seeds 平均 0.638，min
  0.320——一個跑到接近滿分、另一個失敗。7620.34553 報的「2.9%→10.3% 不穩定」在這個尺度上就是這幅景象：不是均值低，是**有一部分 run 直接沒學起來**。delta 在同一格 min
  0.971，沒有這個雙峰。
- **k=4→k=8 是斷崖**，而且救得有限：步數 ×2.5 只從 0.188 升到 0.293（距 0.90 很遠），lr 提到 1e-2 反而更差（0.195）。這與倉庫 §52–§54 同一個結論：**斷點是信用分配效率，不是容量**（原判讀，已被下方更正；§54 補到 1,600 複習/段就把 31/32 救回來）。因此控制器模式在本輪預算內不能用來讀容量；容量由 token 直寫模式讀，控制器模式只回答「路由學不學得會」。原始數據：`data/intelligence_reports/state_lab_controller.json`。

> ⚠️
> **2026-12-01 晚補跑更正**：上面「斷點是信用分配效率」這句**是錯的**。同一個控制器、同樣步數與 lr，只把寫入從「軟混合」換成「單槽覆寫」（`slots_hard`），k=8 從 0.231 升到 0.963。斷點是**寫入規則**，見第六節；本節的 additive/delta 數字仍然有效，但它們量到的是寫入規則的上限，不是信用分配的上限。

---

## 六、寫入規則才是 k≥8 的牆（2026-12-01 晚補跑）

### 6.1 先看生產的寫入到底是什麼

兩條路徑都不是「內容定址」，而且失敗的方式不同：

- `apps/backend/src/ai/core/stateful_decoder.py` 的 `SlotMemoryCore.write`：
  `share = strength * softmax(write_weights(h))`，然後
  `keys = keys * (1 - share) + share * new`。每一次寫入同時做兩件事——把所有槽按
  `(1 - share_i)` **衰減**，再把它新內容按 `share_i` **攤到每一個槽**。
  `write_strength="force"` 只把 `strength` 設成 1，`share`
  仍然是 softmax 權重，所以 force 也只保證「總量為 1」，不保證「寫進一個槽」。
- Qwen RMT 線（`scripts/train_qwen_rmt.py`、`train_qwen_rmt_gate.py`）：
  `new_state = self.mem_write(hs[:, self.memory + n :, :])`——32 個固定位置由**當前這一段整塊重編碼**，舊 state 只是被注意力讀到的前綴。這裡沒有槽、沒有位址，「命中就地覆寫」無處可掛。

因此第五節之後對 R4 的歸因要更正：0.6B 那條路不是「共享加法」，是「32 個位置每輪重壓縮」。兩者都會讓多筆事實互相污染，但不是同一個機制，修法也不同（前者改寫入規則，後者要一個 LM 之外的定址帳本）。

### 6.2 儀器：`slots_hard`

第三節的 `slots` 是學習式軟尋址（生產形狀）。新增的 `slots_hard`
用**同一個控制器、同一組投影、同一個 gate、同樣的狀態預算**，只把寫入位址從「分佈」改成「一個槽」：cos
≥ 0.9 視為同一個 key（就地覆寫，即 rebind），否則填第一個空槽。

跑之前寫下的預登記：`slots_hard` 在 k=8、d=96、`--binding h` 下必須比 `slots`
高 ≥ 0.15；否則結論是「學習式尋址本身是瓶頸」，不得把這個機制搬到 Qwen 線。

第一次跑就失敗：`slots_hard` 在 k=4 是 **0.061**（chance
0.0625）。原因不是機制，是儀器—— `mem_k` 每一步都 `F.normalize`，而 `g≈0.01`
的寫入會被放大成**單位 key**，於是每個 filler
token 都「佔滿」一個槽（每個 token 吃一個新槽，k=4 的 episode 只 18 個 token，48 槽約三輪就滿）。改成「只歸一化 norm >
0.1 的槽」後重跑。

### 6.3 結果（d=96、1,200 步、lr 3e-3、2 seeds、`--binding h`）

k=8：

| 臂                          | recall    | 說明                                   |
| --------------------------- | --------- | -------------------------------------- |
| `none`                      | 0.065     | 洩漏 null（chance 0.0625）→ 任務不洩漏 |
| `gru`                       | 0.191     | 96 維 hidden 自己裝不下 8 筆           |
| `additive`                  | 0.188     | 第五節原值（3,000 步時 0.195–0.293）   |
| `slots`（軟尋址，生產形狀） | 0.231     | spread 0.002                           |
| **`slots_hard`**            | **0.963** | spread 0.051（min 0.938）              |

k=4 同配置：`slots` 0.333、`slots_hard` 0.989、`additive` 0.638（min 0.320）。

預登記門檻（k=8 上 ≥ +0.15）以 **+0.73** 通過。

### 6.4 這張表贏了什麼，又推翻了什麼

同一個控制器、同樣步數、同樣 lr：能「覆寫」的寫入把 k=8 從 0.19–0.23 拉到 0.96。所以 k≥8 的牆是**寫入規則**，不是信用分配效率。第五節「步數 ×2.5 只升到 0.293」那組觀察因此要重讀：在混合式寫入下，控制器不管怎麼學都在跟
`(1-g)` 的累積衰減對抗——每寫一次，先前所有事實乘上
`(1-g)`，gate 被迫在「寫進去」與「保住舊的」之間選一個。這就是 additive 在 k=4 仍是雙峰（0.320
/ 0.96）的原因。

軟槽式也是同一個簽名：k=4（要同時保 4 筆）0.333，rebind（只要保最後一筆）1.000。那不是「8 筆共存」，是
**last write wins**。

### 6.5 rebind 在控制器模式失效（儀器的第二個限制）

`--binding h --rebind --arms additive,slots,slots_hard`：三個臂全部 1.000（spread
≤ 0.002）。原因：`make_batch(rebind=True)`
只查詢被重綁的那個 key，所以「每寫一次就把整個狀態重置、只留最後一筆」就能滿分，而控制器有 gate，正好學得會這件事。結論：**rebind 的判別力只在 token 直寫模式成立**（additive
0.516 vs
delta／硬槽 1.000），控制器模式不能拿來驗「覆寫」。原始數據：`state_lab_slots_hard_h.json`、`state_lab_h_control.json`、`state_lab_h_rebind.json`。

---

## 七、直接回答三個問題

**Q1「是不是不該直接用現有模型推進？」**
是，而且這個倉庫自己已經證明過兩次（§52–§54 的斷點、本輪的 rebind 表）。Qwen
RMT 的位置應該是**驗收關**（機制搬到真語言模型上還在嗎），不是發現問題的儀器。

**Q2「從 0 開始能找出哪些設計問題？」**
這一輪就抓到六個，全部不需要看模型輸出：容器三個（位置定址、壓縮層死代碼、未知 hash 偽造 item）、探針一個（訓練/評估同一組配對）、寫入語義一個（soft
write 是混合，rebind 只能丟硬幣）、儀器一個（歸一化把近零寫入放大成單位 key，讓 filler 佔滿槽，見 6.2）。前五個在第一輪就寫下，第六個是補跑時自己撞上的。

**Q3「不同大小的模型需要不同容量嗎？穩定性／甜點也不同嗎？」**
需要，而且形狀可測：

- 容量跟著**狀態寬度**（additive k* ≈ d（d≥16），d=8 時降到 d/2；槽式 k*
  = 槽數），不跟參數量、也不跟訓練步數。
- 穩定性在**容量邊界附近**才崩（spread 0.000 → 0.103），不是全域常數。
- 「甜點」不是一個數字，是 `min(state dim, slots)`
  減去干擾，再加上「寫規則是否覆寫」。目前的 `f3_packed=7`
  是這條曲線上未經測量的一個點。

---

## 八、對 0.6B 線的含義

1. **16 槽不是 4 筆的瓶頸**：槽式存儲在 k=4 是 1.000（任一寬度）。R4
   6/30 不能用「槽不夠」解釋。
2. **兩個寫入缺陷已定位，且不是同一個**（第六節）：`SlotMemoryCore.write`
   是「每寫一次就衰減所有槽，再把新內容攤到所有槽」；Qwen
   RMT 是「32 個固定位置每輪整塊重壓縮」。前者靠在同一個控制器上換寫入規則就能修（k=8：0.231
   → 0.963），後者需要一個 LM 之外、能定址的帳本。
3. **下一個該做的不是加大模型，也不是先重訓 0.6B**：先在 `SlotMemoryCore`
   上做同一個替換（單槽定址 + 佔用感知 + 覆寫），用現有測試守行為；等它在 0.6B 的 R4 上量到效果，再談換寫入的 Qwen 重訓。直接跳去重訓會在一個已知壞掉的寫入上花數小時 XPU。這一步已做完（第十一節）：改動在生產類裡、默認關、舊路徑逐位元不變，但**端到端分數仍未量到**，原因也不是寫規則（第 11.4 節）。

---

## 九、局限（必須與上面的數字一起讀）

- **token 直寫模式沒有控制器**：它量的是「存儲本身能裝多少」，不是「語言模型能不能把事實寫進去」。後者由第五、六節回答；第六節解掉了 k=8，但**只量到 k=8**，k=16/32 的控制器模式尚未跑。
- **`slots_hard`
  的「空槽」策略是 FIFO 的前身，不是淘汰策略**：填滿之後只能靠 cos ≥
  0.9 命中，否則新內容會擠掉相似度最高的那個槽。真實會話裡「寫什麼算一個 key」還沒有人決定。
- **rebind 在控制器模式不具判別力**（第六節 6.5）：三個臂全部 1.000。任何「控制器模式也證明覆寫有用」的說法都不成立；那一條證據只在 token 直寫模式（0.516
  vs 1.000）。
- **`slots_hard` 只有 2
  seeds、k∈{4,8}、d=96**：門檻是 +0.15，實得 +0.73，餘裕夠大，但邊界格與更大的 k 仍需重跑（且要 ≥5
  seeds）。
- **2 seeds**：spread 已一併報告（0.000–0.103），但不足以談分佈；邊界格需要 ≥5
  seeds 才能下結論。
- **V=16、400 步、filler=2**：容量數字是這個配置下的，不是常數；換 V 或序列長度要重跑。
- **槽式的 1.000 是上限語義**（精確 key 匹配、無換出、無淘汰）。學習式尋址在 token 直寫模式 400 步內學不會（0.30 平坦），但第六節證明那不是尋址本身的極限：同一個學習式尋址，只要寫入是單槽而不是分佈，控制器模式在 k=8 就到 0.963。差別在寫入形狀，不在尋址是否可學。
- **容器修好了，但「壓縮層」仍是有損的**：它回傳候選不是事實，任何用它做決策的地方都必須看
  `source`/`contradiction`。

---

## 十、復現

```bash
# 容器 + 探針
./.venv/bin/python -m pytest tests/ai/test_tiered_state.py tests/test_state_lab.py -q
./.venv/bin/python scripts/probe_tiered_gru_readout.py

# 容量（additive/delta/none，約 14 分鐘）
./.venv/bin/python scripts/state_lab.py --binding token --arms none,additive,delta \
    --pairs 4,16,32 --widths 8,16,32,96 --seeds 2 --steps 400

# 槽式上限（約 6 分鐘）
./.venv/bin/python scripts/state_lab.py --binding token --arms slots \
    --pairs 4,16,32 --widths 8,16,32,96 --seeds 2 --steps 400 \
    --out data/intelligence_reports/state_lab_slots_keyaddr.json

# rebind（約 3 分鐘）
./.venv/bin/python scripts/state_lab.py --binding token --rebind --arms additive,delta,slots \
    --pairs 4,16 --widths 16,96 --seeds 2 --steps 400

# 控制器模式（慢：k=8 一格約 40–100 秒）
./.venv/bin/python scripts/state_lab.py --binding h --arms additive --pairs 8 --widths 96 \
    --steps 1200 --lr 3e-3

# 寫入規則對照（第六節，約 7 分鐘）
./.venv/bin/python scripts/state_lab.py --binding h --arms slots,slots_hard \
    --pairs 4,8 --widths 96 --seeds 2 --steps 1200 --lr 3e-3 \
    --out data/intelligence_reports/state_lab_slots_hard_h.json

# 同一格的對照（none/gru/slots/slots_hard，約 4 分鐘）
./.venv/bin/python scripts/state_lab.py --binding h --arms none,gru,slots,slots_hard \
    --pairs 8 --widths 96 --seeds 2 --steps 1200 --lr 3e-3 \
    --out data/intelligence_reports/state_lab_h_control.json

# rebind 在控制器模式（不具判別力，保留作為記錄）
./.venv/bin/python scripts/state_lab.py --binding h --rebind --arms additive,slots,slots_hard \
    --pairs 4 --widths 96 --seeds 2 --steps 1200 --lr 3e-3 \
    --out data/intelligence_reports/state_lab_h_rebind.json

# 生產核心（第十一節）：行為測試 + 兩條路徑逐位元比對
./.venv/bin/python -m pytest tests/ai/test_slot_memory_core.py -q
./.venv/bin/python scripts/train_state_binding.py --core slots --write-rule content --smoke
```

原始數據：`data/intelligence_reports/state_lab_capacity.json`、
`state_lab_slots_keyaddr.json`、`state_lab_rebind.json`、`state_lab_controller.json`、
`state_lab_slots_hard_h.json`、`state_lab_h_control.json`、`state_lab_h_rebind.json`、
`tiered_gru_readout.json`。

---

## 十一、附錄 A：把寫入規則接進生產核心（默認關）

第六節是在實驗室模型上量的。這一節把它搬進真正的生產類
`apps/backend/src/ai/core/stateful_decoder.py::SlotMemoryCore`，並且**不加任何新的學習參數**。

### 11.1 改動（三處，全部默認關）

- 新增 `write_rule: str = "blend"`，可選 `"content"`；模組常數
  `CONTENT_HIT_COS = 0.9`。
- `content`
  只換「寫哪個槽」，讀取、投影、gate、狀態形狀全部不動：cos(新 key, 已存 key) ≥
  0.9
  → 那個槽（**原地覆寫**，rebind 靠這條）；否則第一個從未寫過的槽；全滿 → 最相似的槽。寫入強度仍用學到的
  `write_gate`，不強制覆寫。
- 佔用狀態由 `slot_k`
  的範數推出來，state 不加欄位，所以舊 checkpoint 與舊 state 照樣載入。
- `config()` 帶上 `write_rule`；`load_weights`
  把它當**身分**的一部分。理由：兩條規則的參數形狀完全相同（同一個
  `write_logits`、同一個 `write_gate`），少了這個檢查，一份 blend
  checkpoint 載進 content 模型會靜默地改變寫入語義，而 weights
  hash 一點都不會變（§73/§76 的先例）。

默認路徑的不變性是逐位元驗過的（同 seed、`git show HEAD:` 取出的舊版 vs 新版）：
`logits`、`slot_k`、`slot_v`、`h`、`trace["read"]`、`trace["attention"]` 全部
`torch.equal` 為 True， `weights_hash` 相同。

### 11.2 生產類上的機制證據（隨機初始化，8 個 token 寫進 8 槽）

| 寫規則    | 佔用槽 | 互不相同的 key |
| --------- | ------ | -------------- |
| `blend`   | 8 / 8  | **1**          |
| `content` | 7 / 8  | **7**          |

判讀：`blend` 讓 8 個槽全部非零，但它們彼此 cos ≥
0.9——整庫只有**一個地址**，不管有多少槽； `content`
得到 7 個不同地址，第 8 次寫入命中了既有地址並原地覆寫（那正是 rebind）。這與第六節同因，只是這次直接量在生產類上，不需要 lab。

### 11.3 行為測試

`tests/ai/test_slot_memory_core.py`：**17
passed**（原 12 + 新增 5）。新增的五項各守一件事：默認仍是 `blend`；`blend`
一寫碰全部槽而 `content`
只碰一個（同參數量）；命中時覆寫第 2 槽且權重和為 1；空庫首筆落槽 0、第二筆落槽 1；blend
checkpoint 載不進 content 核心。

### 11.4 端到端：仍然沒有數字，而且這次不是寫規則的錯

- 現有的 round-7 checkpoint（`state_binding_slots_both_20261113-194934.pt`，100
  epochs、20 000 episodes）本身 dev exact = **0.001**、both_exact = 0.000。
- 同一組權重、只改推論期的寫規則：`blend` 0.0007 / `content`
  0.0003（heldout 兩者皆 0.0000、other_value_rate 皆 0.0003）。
- 判讀：這一輪的 char-level 任務在 100
  epochs 內**根本沒學會拼出值**，所以「寫什麼進槽」在分數上無從分開。要拿生產核心量寫規則的收益，必須先有一個**核心學得會**的任務（token 直讀、像 state_lab 的 readout），或先修訓練／解碼那一層。
- 所以能說的只有：機制已進生產類、默認關、逐位元不變、有行為測試；第六節的
  **+0.73** 仍然是 lab 上的數字，不是生產分數。**不能說 R4 修好了**。

### 11.5 尚未做（現況見附錄 B）

- 生產核心上的受控任務（k=4/8、token 直讀）：附錄 B 已建立並跑完，結論是**寫規則不是牆**。
  `scripts/train_state_binding.py` 的 `PAIRS_PER_EPISODE = 2`
  是固定下來的輪次規格，沒有動。
- 0.6B R4 未重測；Qwen RMT 的「32 個固定位置每輪整塊重壓縮」完全沒動。
- `slots_hard`
  的淘汰策略仍是「填滿後取最相似者覆寫」，沒有 LRU／重要性，也還沒決定「什麼算一個 key」。

## 十二、附錄 B：生產核心自己的第一格分數（寫規則不是牆，讀取先塌）

附錄 A 的 null 說的是「round-7 任務沒學會，所以分不開」，它沒有回答另一個問題：若換成一個
**核心學得會的任務**，生產類上的 `content`
會不會重現第六節的 +0.73？這一節就是那一格。

### 12.1 設計：只留一個變數

`scripts/probe_slot_memory_write_rule.py`。任務**直接 import
`state_lab.make_batch`**（不是重寫），所以 episode、key/value/filler 佈局、查詢位置與第六節完全同一批；readout 也同一形狀（最後一個位置的 logits 取
`[VAL0:VAL0+N_VALUES]`，CE 16 類，chance = 1/16 = 0.0625）。訓練同 lab：AdamW lr
3e-3、batch 64、grad clip 1.0、1200 步、eval 512
episodes。唯一的變數是**存放的類別**：`blend` / `content` 是生產
`SlotMemoryCore`，`ablated` 是同一類
`memory=False`（參數全留、讀取歸零、不寫入），用來量「答案是不是儲存給的」。

### 12.2 預登記，以及預登記本身的兩處缺陷（跑完才發現，照記）

跑前寫進 docstring 的門檻：k=8 上 `content − blend ≥ 0.15`
**且兩個 seed 都要**； `content` 在 k=8 需 ≥ **0.60**
才算「可用」；k=4 為儀器對照；不調參、不過門檻不改超參。

兩處缺陷：

1. **幾何寫錯**。第一次啟動用 `slots = 8`（=
   k）。k=8 的一集長 34（`8 × (2 + 2 filler) + 2`），其中
   **32 個是查詢之前的 key/value/filler**，每個都會寫一次——單槽寫入必然在集內自我覆蓋，那一格量的是**容量**，不是規則。發現時沒有任何
   `content` 格完成（log 停在 `blend` k=4），所以沒有數字被引用。改成 lab 的
   `slots = width // 2 = 48`、`slot_dim = value_dim = width = 96`（狀態 9,216
   floats，與 lab 相同），然後重跑。這個修正寫在 `geometry()` 的 docstring 裡。
2. **k=4 對照的措辭錯**。原文寫「`blend`
   必須能記住 4 個事實，否則格子作廢」。它把「任務可學」和「這個臂成功」混成一件事：lab 同一格
   `slots` 也只有 0.333，而任務本身在 `slots_hard`
   上能到 0.989。所以 k=4 只能讀成**差值對照**，不作為作廢條件。這句不改寫原文，只在此更正。

### 12.3 結果（3 臂 × k∈{4,8} × 2 seeds，1200 步，width 96、48 槽）

| k   | ablated（無儲存）         | blend                         | content                       |
| --- | ------------------------- | ----------------------------- | ----------------------------- |
| 4   | 0.313 / 0.342（均 0.327） | 0.320 / 0.328（均 **0.324**） | 0.307 / 0.330（均 **0.318**） |
| 8   | 0.227 / 0.205（均 0.216） | 0.232 / 0.221（均 **0.227**） | 0.209 / 0.238（均 **0.224**） |

- 門檻：k=8 逐 seed 差 = **−0.023 / +0.018**，最差 **−0.023**（需 ≥ +0.15）→
  **未過**。
- 可用性：`content` k=8 最低 **0.209**（需 ≥ 0.60）→ **未過**。
- **探針本身是有效的**：`blend` 在 k=8 拿到 0.2324，lab 的 `slots`
  同格是 0.231。不同類、同一格、同一個數字——任務與預算接得起來。
- **三臂互相不可分**：k=8 上 0.216 / 0.227 / 0.224，最大差 0.011；k=4 上 0.327 /
  0.324 /
  0.318。也就是說：**儲存有沒有開，分數一樣**。這不是「content 比 blend 差」，是「兩個都沒用上儲存」。

### 12.4 機制：儲存沒有被可靠地用上（量測，不是推論）

`store_shape()` 在每格 eval 後量查詢位置的 `slot_k`
範數、互異地址（cos<0.9）與讀取注意力。k=8 的四格（兩規則 × 兩 seed）：

|            | 佔用槽 /48 | 互異地址 | attn_max | entropy | read_scale |
| ---------- | ---------- | -------- | -------- | ------- | ---------- |
| blend s1   | 48.0       | 0.2      | 0.033    | 3.768   | 2.58       |
| blend s2   | 48.0       | 0.5      | 0.992    | 0.046   | 4.11       |
| content s1 | 15.5       | 13.6     | 0.028    | 3.852   | 2.49       |
| content s2 | 9.7        | 7.2      | 0.777    | 0.995   | 3.19       |

均勻讀取參考：`1/48 = 0.021`、`ln 48 = 3.871`。

能確定的事：

1. **寫入規則本身在動**。`content` 寫出了互異地址（13.6 / 7.2），`blend`
   把所有槽壓成同一混合（互異 0.2 / 0.5）——這與附錄 A 的隨機初始化佔用證據一致。
2. **儲存沒有帶來可靠增益**。三臂在 k=8 幾乎重合（ablated 0.216、blend
   0.227、content 0.224），且讀取變尖也不保證分數：blend s2 attn_max
   0.992 但 recall 0.221，content s2 0.777 但 0.238。
3. **讀取先驗與寫入強度偏軟**。生產類的 `log_read_scale`
   初值 4.0（學到 2.5–4.1）、寫入 share 上限 `sigmoid(write_gate)` 以 bias
   −2 初始化（≈0.12）；`slots_hard` 對照則是單位範數 key、初始倍數
   `exp(log(width)/2)≈9.8`、硬單槽寫入。兩個 seed 的行為分叉（有的變尖、有的變平），說明讀取是否成形高度依賴初始化與早期梯度，而不是由任務穩定驅動。

診斷性掃描（不屬於預登記格，不回填門檻）：在 content k=8 seed1 上強制
`--read-scale 800` 得到 attn_max 0.996、entropy 0.009，但 recall
0.199、佔用 4.5/48、`slot_k`
平均範數 0.054——讀取得以變尖時，寫入閘門已關，槽裡沒有可讀的東西。這支持「讀取先驗/寫入強度與寫入規則互相牽制」的方向，但它不是一個乾淨的因果分離；要分離還需要單獨改讀取先驗或寫入閘門 bias 並重跑本格。

### 12.5 結論

1. 第六節的 **+0.73 在生產類上沒有複現**。如實記：worst-seed
   **−0.023**（需 +0.15）、usability
   **0.209**（需 0.60）。沒有降門檻，也沒有為了過門檻改超參；後面的 `read_scale`
   掃描標為**診斷**，不回過頭去救門檻結論。
2. 生產類上有一道**比寫入規則更靠前**的牆：讀取先驗（軟 softmax，倍數初值 4.0）與寫入強度（share 上限
   `sigmoid(write_gate)`，bias 初值 −2.0
   ≈0.12）。它會把「儲存沒學會用」偽裝成「寫入規則沒用」，也會讓任何以 R4 分數做的寫規則比較都變成 null。
3. 因此到目前為止，寫入規則的證據只到 lab：**機制**在生產類裡（第六節的地址分佈、附錄 A 的逐位元不變與行為測試），
   **收益**只在 lab（0.231 → 0.963）。生產分數仍是 **core 0.00 / adapted 4.94 /
   system 6.41**，沒有動。

### 12.6 下一步（要先裁決，不順手改）

- **A｜把 lab 的讀取搬進生產核心**：寫入鍵正規化、讀取倍數與 key 範數匹配（lab 是單位範數 key +
  `exp(log(width)/2)≈9.8`，生產類是未歸一化 key + 初值 4.0 且學著下降）。會改數值路徑，必須新一輪並重跑逐位元基線。
- **B｜只改先驗**：`log_read_scale` 初值 → `log(width)`、寫入閘門 bias −2 →
  0。舊 checkpoint 的權重不受影響，但新訓練行為會變，需要記錄為一次先驗變更。
- **C｜把「儲存可用性」變成可測指標**：`attn_max`／地址互異數進 eval 報告（現在只有本腳本量），否則下一個 null 還是分不清是規則、讀取、還是任務。
- **明確不做**：拿 k=8 的 `read_scale`
  掃描去宣稱寫規則有效；那格原本就沒過門檻。

### 12.7 復現

```bash
# 預登記的那一格（12 分鐘左右，CPU）
./.venv/bin/python scripts/probe_slot_memory_write_rule.py \
    --pairs 4,8 --seeds 2 --steps 1200 --width 96
# 產出：data/intelligence_reports/slot_write_rule_production.json

# 機制診斷（各約 1 分鐘；後兩條是診斷，不是門檻的一部分）
./.venv/bin/python scripts/probe_slot_memory_write_rule.py --arms blend,content \
    --pairs 8 --seeds 1 --read-scale 50
./.venv/bin/python scripts/probe_slot_memory_write_rule.py --arms content \
    --pairs 8 --seeds 1 --read-scale 800
```

### 追加跑 delta rule @ k=8（控制器模式，2026-12-01）

同一個控制器、同樣步數與 lr，把寫入從「軟混合」換成「delta 規則」（S <- S +
g(v - Sk)k^T），k=8 的 recall 達到 **0.9717**（spread
0.002），**容量 capacity=8**（holds_at=[4,
8]）。這與 additive 在 k=8 只能得到 0.1885 形成強烈對比。

這證明了文件 §5 結論的更正：關於 k=8 的牆，是 **write
rule 的衰減機制**（additive 的 (1-g) 會在 k=8 時把所有舊 key 壓到 36% 以下），而非純粹的「信用分配效率」。

具體來說：

- delta
  rule（delta）在 k=8 達到 0.9717，因為它不會在每次寫入時把所有舊 key 乘上 (1-g)
- slots_hard（單槽覆寫）同樣在 k=8 達到 0.9629
- additive（(1-g)S + gv k^T）在 k=8 只能得到 0.1885，因為每次寫入都衰減所有 old
  key

因此更精確的定論是：牆是「寫入時是否衰減所有 key」——blend 與 additive 是，delta 與 slots_hard 不是。這解釋了為什麼在 token 直寫模式下，delta 也能拿到 k*=32 的容量，而 additive 只能拿到 k*=32（但臨界點不同）。

### 追加跑 k=16/32 控制器模式（2026-12-01）

**增量模式（incremental, controller binding h, d=96, 1200 步, lr 3e-3, 2
seeds）：**

| k   | additive | delta                       | slots_hard |
| --- | -------- | --------------------------- | ---------- |
| 8   | 0.188    | 0.972                       | 0.963      |
| 16  | 0.156    | 0.549 (bimodal 0.961/0.137) | 0.148      |
| 32  | 0.109    | 0.122                       | 0.116      |

**Rebind 模式（controller, d=96, 1200 步, 2 seeds）：**

| k   | additive | delta | slots_hard |
| --- | -------- | ----- | ---------- |
| 16  | 1.000    | 1.000 | 1.000      |
| 32  | 1.000    | 0.998 | 1.000      |

**關鍵發現：**

- k=8：写入規則是牆（additive 失敗，delta/slots_hard 通過）
- k=16+：增量模式下所有規則皆失敗 → **控制器路由能力**是新牆，而非写入規則
- Rebind 模式下所有規則在 k=32 皆通過 → rebind 模式在控制器模式下**不具判別力**
- 方法論差異：增量模式（無明確覆寫）vs rebind 模式（明確覆寫）測試的是不同能力
- 完整容量曲線（增量控制器）：k=4 additive 0.638/delta 0.980，k=8 additive
  0.188/delta 0.972，k=16+ 全失敗

**最終結論（修正版）：**

1. k=8 的牆 = 写入規則（additive 的 (1-g) 衰減）— 可透過 delta/slots_hard 修復
2. k=16+ 的牆 = 控制器路由能力 — 非写入規則可修復
3. Rebind 模式在控制器模式下不具判別力（所有規則皆 1.000）
4. Token 模式提供容量測量（additive k*=4/16/32/≥32，delta 4/4/32/≥32）

## 13. 容器可攜性與 hash 碰撞修正（2026-12-01 補記）

背景：外部審查指出 Tiered State 的 codebook 只活在 `TieredAdapter`
實例內，tensor 交給新模型／新程序時無法還原。查證後確認，而且同一個地方還有一個
**沒被任何分數暴露的缺陷**。

### 13.1 兩個缺陷

| 缺陷                     | 舊行為                                                              | 影響                                                          |
| ------------------------ | ------------------------------------------------------------------- | ------------------------------------------------------------- |
| codebook 不隨狀態走      | `reverse` 是 adapter 的私有 dict；新實例解碼一律 `TieredStateError` | 容器只能在「原程式實例」內 round-trip，違反跨模型／跨程序目標 |
| pair hash 碰撞被靜默合一 | `reverse[hv] = pair` 直接覆蓋前一個 pair                            | 解碼回傳**錯誤的 key/value 且看起來確定**，比報錯更危險       |

### 13.2 修正

- **codebook 可匯出／匯入**：`export_codebook()` / `from_codebook()`，
  `codebook_version=1`、format 綁定 `model_kind`/`weights_hash`/`dim`、
  `sha256:` checksum；版本或 checksum 不符直接拒收，不做隱性遷移。
- **容器目錄化**：`TieredAdapter.save(dir, state)` 寫 `meta.json` +
  `tensors.npz` + `codebook.json`（原子替換）； `TieredAdapter.open(dir)`
  由目錄重建 adapter 與 state，無需原物件。
- **碰撞保留候選**：`reverse` 改為 `hv -> [pair, ...]`；`decode` 遇多候選時
  `strict=True` 拋 `TieredStateError`，`strict=False` 回
  `source="container:collision"`（`contradiction=True`、confidence
  0.25），不再假裝確定。

### 13.3 驗證

`tests/ai/test_tiered_state.py`：**12
passed**（新增 5 條：codebook 隨容器走、checksum 擋竄改、缺 codebook 報錯、版本不符拒讀、碰撞不靜默解）。
`flake8` 0。相關套件
`tiered_state + slot_memory_core + state_lab + state_binding + qwen_rmt_slot_write`
共 **79 passed**。

### 13.4 仍未解（不要混淆成已解決）

- hash 單向 →
  **tensor 本身仍不含語意**；現在的可攜性是「目錄級」，不是「tensor 單獨」。要讓 tensor 自帶語意，得換表示（學到的 codebook／向量量化），不是加欄位。
- 未見組合的跨模型讀取仍 0/30（`tiered_gru_readout.json`，chance
  0.25）：容器把資料放到手上，模型還讀不出組合關係。
