<!--
  FILE_PATH: docs/06-project-management/RMT_EXPERIMENT_REPORT_2026-12-12.md
  FILE_TYPE: documentation (experiment report)
  PURPOSE: 2026-12-10 至 12-12 的 RMT／多事實／職務／定址實驗現況，一份可讀的細節總表
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# RMT 實驗現況報告（2026-12-12）

> 這份是**現況的描述**，不是新的宣稱。所有數字都能在指名的預登記文件與報告檔重算；
> 沒有改過任何門檻、評測題或分數定義。核心分／改裝模型分／系統分從頭到尾不變：
> **core 0.00／adapted 4.94／system 6.41**。

## 0. 一頁摘要

- **定址（addressing）**：學到的非線性投影可以在凍結表徵上穩健地改善**查詢端**
  （60 sessions LOSO，查詢 0.825，bootstrap 下界 0.783 > 0.75）；**重述端**點估計
  剛好壓線 0.900，但 bootstrap 下界 0.871 < 0.90，**不穩健**。
- **多事實（multi-fact）**：讀取端定址已訓練且 top-1 正確（30/30），但答案正確率
  仍低。單筆與多筆在**本輪的 aux 變體之間**互斥，但這**不是基本限制**：2026-12-01 的
  slots4 實驗曾同時量到 R1 27／R2 27／R4 25（round-robin 寫入），代價是 CORR 1／
  集合外 14；現行程式用同一個 adapter 重跑卻得到 R1 0／R4 1（見 §3.2）。沒有任何
  配置通過 done_when。
- **職務連續性（duty）**：三版 probe（自由生成、二選一、公平上限）都停在
  **可解性**（A 最高 39/60 = 65% < 80%），因此 `B_state` 不能裁決。
- **找到並修掉的真缺陷**：空槽全零讀取造成 backward NaN（`empty_init`）；
  `slot_key_proj` 從未收到梯度；`slot_keys`／`slot_lru` 是模組級 buffer、跨 session
  不重置。
- **仍然 0 開任務**：8 條（`scripts/open_research_tasks.json`），本報告沒有關閉任何一條。

## 1. 方法與邊界

每個實驗都先在 `docs/06-project-management/plans/` 寫預登記，再跑，跑完照實填結果。
門檻只沿用既有 done_when 或由外部基準推導，**沒有因為結果接近而放寬**。所有
adapter 都在本機 CPU 上跑；本 venv 的 torch 是 `2.15.0+cu132`，
`torch.xpu.is_available()=False`、`torch.cuda.is_available()=False`
——與 AGENTS 較早的 Arc XPU 記錄不同，這是環境事實。

## 2. 定址（addressing）

### 2.1 舊證據的更正

`data/intelligence_reports/rmt_addressing.json` 重跑逐值重現，但
`CONTENT_ADDRESS_PREREG_2026-12-01.md` §2.5 的舊表格（`mean_c` 重述 90/120、查詢
60/120、跨事實 0.048）**不可重現**。可重現的是：

| key | 重述 | 查詢 | 跨事實 cos | τ |
| --- | --- | --- | --- | --- |
| mean（raw） | 73/120 | 53/120 | 0.742 | — |
| last（raw） | 61/120 | 32/120 | 0.756 | — |
| mean_c | 69/120（0.575） | 53/120（0.44） | 0.110 | 0.177 |
| last_c | 66/120 | 34/120 | 0.076 | 0.132 |

已在原文件加帶日期的更正註記；任務簿的 `current` 同步。結論不變（全不過門檻）。

### 2.2 投影實驗

`RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md`（30 sessions）、
`RMT_ADDRESSING_NONLINEAR_PREREG_2026-12-10.md`（60 sessions）：

| 臂 | 30 sessions 重述／查詢 | 60 sessions 重述／查詢 |
| --- | --- | --- |
| identity | 0.575／0.442 | 0.542／0.404 |
| 查詢端中心化 | 0.575／0.525 | 0.542／0.517 |
| 白化 rank 16／64／256 | 0.575／0.517／0.342／0.317 | 0.542／0.438／0.354／0.342 |
| 線性 rank-16 | 0.833／0.717 | 0.863／0.792 |
| MLP-64 | — | 0.892／0.846 |
| **MLP-256** | — | **0.900／0.825** |

- 三條門檻：重述 ≥ 0.90、跨事實 cos ≤ 0.50、查詢 ≥ 0.75。MLP-256 是唯一全過的臂
  （跨事實 −0.003）。
- shuffle 對照（MLP-256）：重述 0.458、查詢 0.342、cos 0.008 → 未達 0.50 作廢線。
- **Bootstrap（10,000 次重抽 session）**：MLP-256 重述 [0.871, 0.929]、查詢
  [0.783, 0.863]；線性查詢 [0.746, 0.838]。
- 讀法：**查詢端穩健；重述端不穩健**（點估計 216/240 剛好壓線）。distance pool
  的 entity／attribute 有限，held-out session 可能與訓練共享 entity；這是原探針就有的限制。
- 這是凍結表徵上的**讀出投影**，不是模型能力，也不計入核心分。

## 3. 多事實與讀取端定址

### 3.1 修掉的缺陷

1. **空槽全零讀取 → backward NaN**。隔離實測：只有全零 read 會 NaN；小非零就有限；
   write 的 `mem` 不受影響。根因是 RMSNorm 路徑的 `0 × inf`。修法：
   `empty_init ∈ {zeros, mem}`（預設 `zeros`＝歷史），`mem` 用模型自己的記憶先驗。
2. **`slot_key_proj` 從未訓練**：slot 選擇在 `no_grad`，key 被 `detach()`，全倉沒有
   其他使用點。內容定址實際上一直用隨機投影。
3. **`slot_keys`／`slot_lru` 是模組級 buffer**：`state=None` 開新 session 時 bank 重置，
   但地址簿不重置 → 跨 session 共享、空槽偵測失效。尚未修（需把地址簿納入 state 或
   per-session）。

### 3.2 實驗總表（同 adapter 系列，30 samples）

| 配置 | R1 | R2 | R4 | R6 | CORR | 集合外 | 讀取 top-1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 現行程式重跑 slots4（proj，未訓練讀取） | 0 | 4 | 1 | 3 | 1 | 15–29 | — |
| **2026-12-01 文獻記錄 slots4（round-robin）** | **27** | **27** | **25** | 10 | 1 | （R4）14 | — |
| read-address 500 步 | 15 | 4 | 4 | 3 | 4 | 1–3 | 30／30／30／30／30 |
| read-address 1500 步 | 14 | 11 | 7 | 10 | 4 | 0–4 | 30／27／26／26／21 |
| 1500 步 + 唯讀提問 | 14 | 11 | 7 | 10 | 4 | 0–4 | 同上（逐項相同） |
| 1500 步 + content key | 14 | 11 | 7 | 10 | 4 | 0–4 | 同上（逐項相同） |
| 1500 步 + hard read（只讀 top-1） | 5 | 3 | 4 | 3 | 0 | 21–25 | 30／22／29／28／5 |
| 1500 步 + aux(bank) | **29** | 11 | 5 | 5 | 3 | 0–1 | 30／23／30／29／27 |
| 1500 步 + aux(write) | 6 | 7 | **8** | 5 | **6** | 2–3 | 30／30／30／30／30 |

done_when：R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3。**沒有任何配置全過**；aux(bank) 過
R1／集合外（2/3），aux(write) 的 R4／CORR 最高但 R1 崩。

### 3.3 怎麼讀

- **定址不是瓶頸**：R1 只有一筆寫入時，top-1 30/30，但答案 14/30。
- **hard read 全面變差**：值不是單槽局部化的，軟混合是解碼必需。
- **歷史上單筆與多筆可以並存**：2026-12-01 的 slots4（round-robin 寫入）同時有
  R1 27／R2 27／R4 25；它不是被基本限制擋住，而是死在 CORR 1／集合外 14。
  現行程式重跑同一個 adapter 只得 R1 0／R4 1，因為 slots>1 的寫入規則已從
  round-robin 改成 content addressing（且 key 未訓練）——這是行為漂移，不是能力
  消失。要回到那個起點，必須先讓現行程式重現舊規則或重新訓練。
- **本輪兩個 aux 目標是同一條曲線的兩點**（不是基本取捨）：aux(bank) 最大化單筆、
  aux(write) 稍微改善多筆／更正。
- 更多訓練改善多筆保留（R2/R4/R6），但 R1 停在 ~50%、CORR 不動。

### 3.4 2026-12-12／13 後續（全部是推論期或短訓練）

| 配置 | R1 | R2 | R4 | R6 | CORR | R4 集合外 |
| --- | --- | --- | --- | --- | --- | --- |
| 可重現基線（round-robin＋`empty_init=mem`） | 27 | 27 | 25 | 10 | 1 | 14 |
| 年齡向量進內容（訓練 500 步） | 6 | 7 | 9 | 12 | 4 | 26 |
| 讀取位置重排（最新在前） | 27 | 26 | 25 | 12 | 2 | 14 |
| 年齡進位址 key（訓練 500 步） | 12 | 6 | 4 | 6 | 4 | 24 |
| masked-read 後正常讀取 | 21 | 19 | 12 | 8 | 6 | 27 |
| 只讀最新（原 adapter） | 7 | 0 | 2 | 0 | 0 | 28 |
| 只讀最新（masked adapter） | 2 | 2 | 0 | 2 | 1 | 28 |
| 兩層記憶（2 hot＋2 取回） | 27 | 26 | 22 | 13 | 2 | 19 |
| 兩層＋版本標籤 | 27 | 25 | 22 | 12 | 1 | 18 |

### 3.5 觀察到的不變量（比任何單一結果重要）

1. **完整混合是必要條件。** 任何把讀取縮到單一 slot 的做法（hard read、
   version_top1、masked 後再 top1）都崩塌。值不是單槽局部化的；128 個記憶 token
   是一起被讀的。
2. **推論期干預沒有一次超過基線。** 位置重排、key 替換、版本遮罩最多持平；
   唯讀提問與 content key 甚至逐位元相同（開關在答案路徑上沒有作用）。
3. **每次「換到更正」都拿多筆去換。** aux(bank)：R1 29／R4 5；aux(write)：
   R4 8／CORR 6／R1 6；version_read：CORR 4／R4 4；masked：CORR 6／R4 12。
   沒有一個配置同時守住兩邊。
4. **唯一穩健的正向訊號是查詢端的讀出投影**（bootstrap 下界 0.783 > 0.75）；
   重述端（同一事實換說法）不穩健（0.871 < 0.90）。
5. **更正需要的是「身分」，不是「相似度」。** 更正句與無關事實的 cos 幾乎相同
   （0.928 vs 0.933；MLP 0.923 vs 0.922），τ=0.85 下 27/30 會誤命中。任何基於
   相似度的覆寫都會把不同事實併掉。
6. **兩層記憶保住能力、但版本標籤無處施力**：hot=2 時同一事實的兩個版本都還在
   hot，版本過濾碰不到；hot=1 則回到單槽不可解碼。

讀法：這條線的證據一致地指向「讀出端需要事實隔離」，而不是「再一個記憶開關」。
下一步若要做，是架構層（身分式 key、key-value 記憶＋copy head、或訓練讀出），
不是再跑一個推論旗標。

## 4. 職務連續性 probe

原本名為 duty 的 probe 其實在問事實回想；三版真職務 probe（事件：角色→承諾→干擾→
更正→閒置→繼續；quiz：身分／承諾／延續，且不得回答舊角色）：

| 版本 | 方式 | A_history | A2（state 關） | B_state | 判定 |
| --- | --- | --- | --- | --- | --- |
| v1 | 自由生成 | 18/60（30%） | 0 | 0 | `probe_not_solvable` |
| v2 | 二選一 logprob | 37/60（61.7%） | 25 | 30（50%） | `probe_not_solvable` |
| v3 | 公平上限（adapter＋歷史） | 39/60（65%） | 25 | 30 | `probe_not_solvable` |

三次都停在可解性（A < 80%）。`B_state` 的 50% 不能解讀成「職務不在 state 裡」；
在更強基底或更簡單題型出現前，這條線無法裁決，已停止修改同一版 probe。

## 5. 目前還開著的 8 條研究任務

`scripts/open_research_tasks.json`（皆未關閉）：

1. `multi-fact-coexistence-r4`（本文 §3）
2. `lrt-latent-state`
3. `duty-week-continuity`（本文 §4）
4. `cross-model-behavior-continuity`
5. `core-score-still-zero`（定義裁決）
6. `snn-native-learning`
7. `container-codebook-portability`
8. `rmt-address-query-side`（本文 §2；查詢端已穩健，重述端不穩）

## 6. 下一個決策點

三條都是比單一實驗大的設計決策：

- **值端**：分開的 readout（單筆／多筆各一個頭）、更大的 memory（改變 adapter 形狀、
  要重訓）、或不同的重建目標。
- **地址簿**：把 `slot_keys`／`slot_lru` 納入 state 或 per-session。
- **核心**：繼續在此架構上加壓，或轉向規模化訓練／蒸餾（`CORE_MODEL_SYNTHESIS_2026-11-27.md`
  §5 的結論）。

沒有任何 demo 被實作；`DEMO_CORE_CHAT_PLAN.md` 維持 `parked`，直到出現「給誰看、要改變
什麼決定」的答案。

## 7. 檔案索引

預登記（`docs/06-project-management/plans/`）：

- `RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md`
- `RMT_ADDRESSING_NONLINEAR_PREREG_2026-12-10.md`
- `RMT_READ_ONLY_ASK_PREREG_2026-12-10.md`
- `RMT_CONTENT_KEY_PREREG_2026-12-10.md`
- `RMT_READ_ADDRESS_PREREG_2026-12-10.md`
- `RMT_READ_ADDRESS_FOLLOWUP_PREREG_2026-12-11.md`
- `RMT_HARD_READ_PREREG_2026-12-11.md`
- `RMT_AUX_RECON_PREREG_2026-12-11.md`
- `RMT_AUX_WRITE_PREREG_2026-12-12.md`
- `DUTY_CONTINUITY_PROBE_PREREG_2026-12-10.md`／`_V2_`／`_V3_`
- `DEMO_CORE_CHAT_PLAN.md`（parked）

證據（`data/intelligence_reports/`，本機資料、未入版控）：
`rmt_addressing_projection.json`、`rmt_addressing_nonlinear.json`、
`state_accumulation_read_address_v2.json`、`_v2_diag.json`、`_v2_nowrite.json`、
`_v2_content.json`、`_v3.json`、`state_accumulation_hard_read.json`、
`state_accumulation_aux_recon.json`、`state_accumulation_aux_write.json`、
`duty_true_smoke.json`、`duty_true_mc.json`、`duty_true_mc_v3.json`。

測試：`tests/ai/test_qwen_rmt_slot_write.py`（12 passed）。門禁：
`scripts/check_fact_gates.py` ALL PASS。
