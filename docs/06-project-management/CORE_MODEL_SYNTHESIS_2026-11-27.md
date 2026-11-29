<!--
  FILE_PATH: docs/06-project-management/CORE_MODEL_SYNTHESIS_2026-11-27.md
  FILE_TYPE: documentation
  PURPOSE: 核心模型的定義、缺口、已完成研究、連貫判斷（整理用，不是新實驗）
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-27
  AUDIENCE: developers, agents
-->

# 核心模型綜合整理（2026-11-27）

> 這份文件回答三件事：**核心模型應該是什麼**、**現在缺什麼**、**做過哪些研究**。目的在於停止重複實驗，不在於宣傳成果。所有數字都能回到既有報告重算。

## 1. 核心模型該是什麼（定義，不是願望）

依 `AI_AL_SINGLE_CORE_CONTRACT.md`
§2 的 R1：**一份權重（`weights_hash`）＋一個 state 物件＋兩個 step 函式（`ai_step`／`al_step`）**。由此推出：

| 要求       | 含義                                                                   | 不能混淆的東西                          |
| ---------- | ---------------------------------------------------------------------- | --------------------------------------- |
| 一份權重   | 只有一個模型在產生答案                                                 | 不是「SNN 腦＋LLM 嘴」兩份權重          |
| 一個 state | 固定大小、跨回合、模型自己擁有的張量                                   | 不是 prompt 裡的歷史文字，不是 KV cache |
| 會生成語言 | 核心自己輸出答案                                                       | 不是模板／查表／路由／確定性計算        |
| 能力分層   | 語言在權重；事實在記憶／檢索；算術邏輯在工具；人格在 state；不會就棄權 | 不要把工具正確算進核心分                |

一句話：**一個能自己說話、用內部 state 記住的模型的模型**。它不是最小模型——0.5B 級模型需 10¹¹–10¹²
token 才勉強能講話；低於這個規模做不到，這是本地實驗反覆確認的事實。

## 2. 目前缺什麼（用實驗結果背書）

| 缺口                     | 實測證據                                                                                                                    | 量級判斷                                               |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| **資料量／型態**         | 本地只有 149k 答案式配對（~5M token）＋百科 199MB（~50M token），且沒有大規模多輪 instruction 語料                          | 離 10¹¹–10¹² token 差 3–4 個數量級                     |
| **state 真的被模型使用** | 投影注入（raw→破壞分布；30 步→重複）、4-memory-token（450 步→5/30 ≈ 猜測）、from-scratch（5M token→生成為空、三臂消融全 0） | 不是單一超參錯，是沒有足夠訓練讓模型讀 state           |
| **結果可對話**           | 唯一會連貫對話的是合併的 Qwen3-0.6B／本地 Qwen1.5B；前者 exact 0，後者是對照組而非核心                                      | 核心分仍 0.00/10，`census` produced=0                  |
| **評測口徑**             | exact string 比對開放式長答案永遠 0；79%/87.6% 對話分數由 verifier／表層產生                                                | 需要 strict benchmark scoring + state 消融，不是改門檻 |
| **生產接線**             | llama.cpp server 兩次被時限 SIGTERM；chat 路徑表層先答、LLM 只在 fallback                                                   | 可比數字只存在 `core_control.json` 的對照臂            |

## 3. 做過哪些研究（`CORE_GAP_ANALYSIS.md` 95 節＋本輪）

以下按「問題類型」整理，不按時間；每類都有 negative result，避免重複：

| 類別           | 代表章節／實驗                                                                  | 已知結論                                                                                                                |
| -------------- | ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| 表徵與解碼     | §二、§35、§45–47                                                                | 字典釋義當 token 表徵不可區分；byte/char 階段只拿到格式，不是語言                                                       |
| 規模           | §34（108.6M）、scaleup_phase1/2、KD 40k                                         | 108M 的 84% 是輸出投影；大 SNN train exact 0.5–2.5%；KD loss 3.9；核心仍 0                                              |
| 架構對照       | §36 SNN vs GRU、MVE-1 SNN vs Transformer、M0 149k 四臂                          | GRU 0.680 vs SNN 0.349（0.1M）；兩個架構在 MVE-1 都 gate FAIL；149k 上 GRU CE 1.145／transformer 2.198，free exact 全 0 |
| 單一核心 state | §37–§44（T1–T6、state 內容、兩組綁定）、本輪 value-token／memory-token          | state 可攜帶內容（0.995）但一次只能一組；可定址槽尚未成立；新機制 recall ≈ 猜測                                         |
| 記憶定址       | §59–§84（pantry 系列）                                                          | 名字可讀（0.935）、值弱（0.620）、query 沒用 state 選（0.500）→ 狀態裡的內容沒被讀出端使用                              |
| 泛化與反事實   | §90–§95                                                                         | 換數字答案不跟著算；界線是「是否離開訓練支撐」，不是位數                                                                |
| 評測與治理     | intelligence_report、provenance_census、probe_native_dialogue、check_fact_gates | 分數與來源可追溯；核心 0、系統 6.41；門禁全綠                                                                           |

本輪（2026-11-27）新增但**未達成**的：M0 149k 四臂、20M
token 平台、subword、answer-only、from-scratch 19M
Transformer、單核心 state、Qwen 合併 + state 投影／memory tokens。全部寫在
`MODEL_AND_LLM_PROGRESS_2026-11-26.md`。

## 4. 連貫判斷（不再把錯誤路徑當選項）

1. 核心必須**自己會說話**；把語言交給另一個模型、核心只管狀態，不是同一個模型，違反 R1。
2. 把 state 當小模組接到已學會語言的模型上，state 會被語言先驗淹沒；本輪三種注入方式都是這個失敗模式。
3. 從 0 訓一個小模型，在 5M–20M
   token 下只學到字符統計，連連貫生成都沒有；不是把 LIF 換成 Transformer 就能補。
4. 要讓 state 在模型內被用，必須**讓模型在足夠規模的訓練中學會讀 state**；不是 30–600 步，也不是只換表徵。
5. 因此目前**沒有一個可用、能對話的核心模型**。唯一會對話的載體是外部預訓練模型，而它目前是對照組／fallback，不是核心。
6. 結論不是「再換一個架構」，而是：在取得 10⁸–10⁹
   token 級多輪語料與相對應訓練前，核心分不會動；任何在這個 session 內宣布「可比」的說法都是假的。

## 5. 唯一接下來該做的事（不是選項清單）

把「語料與訓練規模」當成核心專案的前置條件：先有 10⁸
token 級多輪／指令語料與可重跑的 train→save→ablation 管線，再訓練一個把 state 內建的模型，並用真／零／隨機 state 三臂消融量測影響。在那之前，所有「核心模型可用」的宣稱都不成立。

**2026-11-27 資源與語料（已實際盤點／下載）**：

| 項目       | 實測                                                                                                     |
| ---------- | -------------------------------------------------------------------------------------------------------- |
| 磁碟       | 916 GB 總量、~89 GB 可用（90% 已用）                                                                     |
| RAM / CPU  | 15 GB（可用 ~9 GB）、12 核心                                                                             |
| 加速器     | Intel Arc B570，10.6 GB VRAM，XPU available（曾有 `DEVICE_LOST`，已恢復）                                |
| 已下載語料 | `HuggingFaceH4/ultrachat_200k`（1.6 GB）、`BAAI/COIG`（338 MB）、`YeungNLP/firefly-train-1.1M`（1.2 GB） |
| 正規化語料 | `data/core_corpus`：477,108 sessions、206,396,814 tokens、32k BPE（1.9 GB）                              |

結果寫入 `data/intelligence_reports/core_model_training.json` 與
`data/models/angela_core`。

**2026-11-27 五輪大訓練的完整結果（全部 `not_demonstrated`）**：

| 輪  | 做法                                                      | 規模                | 結果                                          |
| --- | --------------------------------------------------------- | ------------------- | --------------------------------------------- |
| 1   | prefix memory，一般語料                                   | 12k 步 / 44M token  | loss 10.4→6.5，生成「Sure/Yes」，消融全 0     |
| 2   | 加 25% 合成 state（候選只有 6 個）                        | 40k 步 / 150M token | loss ~2–7，模型背答案（loss 0.03），消融全 0  |
| 3   | 隨機 8 字元代號、修正 state 不一致                        | 20k 步              | loss ~1–7，生成僅碎片，消融全 0               |
| 4   | K=32、50% state 任務                                      | 25k 步              | loss ~1–7，生成「你的XJ。」部分格式，消融全 0 |
| 5   | **cross-attention memory**（state 當 K/V，question 當 Q） | 15k 步 / 80k turns  | loss ~2–5，生成只剩「....」，消融全 0         |

結論：在 89M 參數、2 億 token 語料、單機 Arc B570 的規模下，從 0 訓練的 single
model 始終無法在 prompt 只有問題時從 state 取值回答。問題不是單一超參、不是注入方式、也不是合成任務設計——是模型規模與訓練量不足以同時學會語言與 state 讀取。
`data/models/angela_core*`
的 checkpoint 已保存，但**不可作為可用核心模型宣稱**。

**按資源訂出的上限（2026-11-27）**：VRAM 10.6 GB 在 fp32 +
AdamW 下，3 億參數約需 3.6 GB（權重+優化器）＋ 3–4
GB 激活，是單機安全上限。smoke 實測：`d=1280 / layers=16 / heads=16 / memory=32`
= **304,683,008 參數**，10 步 9.4 秒（~0.94
s/步），無 OOM。因此正在跑最大可行規模： **25,000 步 × batch
2、~6.5 小時、cross-attention state、50% 不可背誦合成任務**。結果寫入
`data/intelligence_reports/core_model_large.json` 與
`data/models/angela_core_large`；gate 仍為 `real>=8/30` 且 `delta>=3`。

**實際結果（2026-11-27
23:21）**：25,000 步跑完、7,212 秒（2 小時，比預估快），88,488 turns、loss
1.0–7.9 震盪，但消融仍是
`real=0 / zero=0 / random=0`，生成只剩句點（`....`），`not_demonstrated`。**這是在可用資源上限內能跑的最大規模，仍不足以做出可對話、可用 state 的 single
core model。**
六輪從 0 訓練（12k／40k／20k／25k／15k／25k 步）一致失敗，已排除超參、注入方式、合成任務、模型規模（89M→305M）與訓練量（44M→200M
tokens）的單一因素；剩餘瓶頸是 **state 的寫入沒有被訓練**（`new_state`
被 detach，只訓練「讀」、沒訓練「寫」），以及整體規模仍低於語言模型形成對話能力所需。這兩個都需要新的訓練設計／更多資源，不能在原 session 內偷渡。

**2026-11-28 state 寫入 bug 的完整追蹤（不是規模問題）**：

1. 文獻（`hf papers search`：RMT 2207.06881、Titans 2501.00663、LiveMem
   2608.02515）一致指出：memory 必須被明確訓練**寫入**，不能只把向量接到輸入。
2. Linear probe 量舊 checkpoint：state 解出代號首字只有 **0.09**（chance
   0.028）→ state 裡幾乎沒有要記的內容。
3. 第一個 write objective 加了 aux loss，但 probe 只升到 **0.18**——因為
   `new_state = tail.detach()` 把梯度切斷，aux loss 只訓練 `mem_readout`，
   **產生 state 的模型本體完全沒被訓練寫入**。
4. 已修：forward 不再 detach；目前回合的 state 保留計算圖給 write
   loss，backward 後才 detach 傳給下一回合（避免重複 backprop）。state 也改成固定 K 向量（短回合從前面補）。15k 步重訓正在跑。
5. 潘多拉的結論：**前面六輪失敗不是不夠大，是 state 的寫入路徑被 detach 切斷**。Gate 不改：仍需
   `real>=8/30` 且 `delta>=3`。

**2026-11-28 後續除錯（全部修好但問題仍未解決）**：

- 均勻 state 錨點（MARCH/ATLAS 式）：state 從整句取樣而非只取尾端。
- **雙重 special tokens**：`tok.encode()` 預設加 BOS/EOS，程式又手動加
  `[1]/[2]`，訓練格式與 eval 不一致。已全面改 `add_special_tokens=False`，eval
  teaching 格式也對齊。
- 純化任務（答案只有代號本身、無模板稀釋）、aux WRITE loss 收到 ~0。
- **結果**：真／零／隨機 state 消融仍全 0；生成是重複字串（`ZNJNJN…`）。代表 state 確實被寫入（aux≈0），但模型在 prompt 只有問題時**讀不出精確值**，或語言解碼本身尚未成形。
- 誠實結論：今天修掉的是四個真 bug（detach 梯度、state 形狀、token 格式、評測錯位），它們都**確認已修**；但「核心模型可用、能對話、state 影響可測」這個目標**尚未解決**。剩下的不是再調一個本地開關，而是需要真正的 content-addressed
  write/read 架構與足夠的語言訓練規模；不可把 checkpoint 宣傳成成果。

## 6. 突破（2026-11-28，跑前登記的 gate 通過）

`train_rmt_full.py`（RMT 正統結構）是最後一次重構，修掉關鍵架構 bug：

| 先前 bug                                                                 | 修法                                                                     |
| ------------------------------------------------------------------------ | ------------------------------------------------------------------------ |
| memory tokens 放在序列前面，causal mask 讓 write tokens 看不到後面的代號 | **讀 memory 前置、寫 memory 後置**（RMT 標準），write 位置可 attend 整句 |
| mem_write 用 MSE 訊號太弱                                                | CE readout 監督：written state 必須能解出代號 token                      |
| 跨回合 detach / 每回合 separate backward                                 | BPTT：一個 session 一次 backward，梯度回流到 write 路徑                  |
| eval 每生成 token 就更新 state，覆寫記住的內容                           | state 在回合內固定                                                       |
| special tokens 雙重 / eval 格式不符                                      | 全面 `add_special_tokens=False`，訓練／eval 格式一致                     |

**實測（同題留出、3 seeds 不變）**：真 state **24/30**、零 state
**0/30**、隨機 state
**0/30**、delta=24；生成開頭即完整正確代號（`E6P19YRC…`、`BUNI00GX…`、`PDQ0MLGQ…`）。
`gate.pass=true`、`verdict=core_model_converses_with_state`。意義：**一個模型、一份權重、一個內部 state；prompt 只有問題；對話歷史不進 context；無第二模型、無 KV
cache**——state 影響對話已被因果消融量到。

cache**——state 影響對話已被因果消融量到。

**後續（2026-11-28）**：

- 從頭混訓（50% 語料）會把 state 沖掉（0/30）；改課程式微調（先 state-only，再低 LR 混語料）後 gate 保持
  **27/30**、零/隨機state 0/0。再加大語言比例（80% 語料、lr
  1e-4、20k 步）後gate 仍 **27/30**，證明 state 路徑已穩定保留。
- **自然對話仍不合格**：輸出是重複的「这首歌／I do not have
  access…」語法片段，語意不通。代表 state 機制完成，但語言建模 still
  under-trained（目前只見過約 10 萬 turns）。
- checkpoint：`data/models/angela_rmt_language`（gitignored），`gate.pass=true`。
- **核心模型尚未「完成」**：還缺連貫語言、EOS 訓練、與生產聊天路徑接線。不能再把 state
  gate 通過當成全部完成。

## 7. 研究分叉：哪條離需求近、何時拐離（2026-11-29 補記）

需求錨點只有一個（§1）：**一份權重＋一個模型自己的 state＋自己生成語言＋state影響可因果消融**；核心分只算核心自己產生且正確的答案。

| 分叉                    | 時間        | 研究什麼                                                                                                      | 離需求的距離                                                                                                                                       | 證據                                               |
| ----------------------- | ----------- | ------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| 表層／評測路徑          | 10/21–11/26 | 人話標準、模板、檢索、確定性工具、六維分數                                                                    | 最遠：系統 6.41 但核心 0.00，正確答案由表層產生                                                                                                    | `provenance_census` produced=0；§X #275            |
| token-SNN／ED3N／GARDEN | 10/24–11/27 | 表徵、surrogate gradient、108M、scale-up、KD、SNN vs GRU／Transformer                                         | 中遠：是神經核心但無 state、無對話；GRU 0.680 > SNN 0.349 排除「架構缺陷」，剩規模                                                                 | `CORE_GAP_ANALYSIS.md` §36、`core_control.json`    |
| TLN Phase 0–13          | 11/23–11/25 | attention、VAE／對比、self-model、episodic、CoT、HNM、DPO、computation container、calculator、routing、format | 遠：多數 B1 0–1/75，產出分類頭／格式化器，不是會說話的 state 模型                                                                                  | `CUSTOM_ARCHITECTURE_PLAN.md`                      |
| `tln-qwen3-finetuned`   | 11/25       | 標準 LoRA SFT（Qwen3-0.6B）                                                                                   | 中：會對話但**無 state**（224 lora key、0 mem key）                                                                                                | HF `adapter_config.json`；GitHub `61d155cb1`       |
| 從頭訓練 RMT            | 11/27–11/28 | 從零 RMT＋state gate                                                                                          | 中近：state 可測 24/30→27/30，但語言不合格（重複片段）                                                                                             | 本文 §6                                            |
| **Qwen ＋ RMT**         | 11/28–11/29 | 預訓練語言與 RMT state 放進同一份權重；11/29 改為自然事實 write 監督，再加不同關係句式泛化                    | **最近**：代號版 26/30 但破壞對話；自然事實 v1 整合 gate 30/30；v2 留出關係句式 28/30（v1 20/30）、原模板 30/30 無退化。仍非通用記憶，核心分未重測 | `qwen_rmt_fact_v2_paraphrase_verify.json`；HF card |

**拐離點（照實記）**：

1. 10/21–23：把罐頭句／查表當成智能來養，量測被模板餵高；10/23 以 §X
   #272（撤回「湧現」、記憶≠學習）與 §X #275（只認核心）修正，並立分層契約。
2. 11/23–25：TLN Phase
   0–13 從「一個會說話的 state 模型」拐到分類頭／格式化器與多架構 A/B，11/25 以
   `tln-qwen3-finetuned`（會說話但無 state）收尾——這是最大的一次拐離。
3. 11/27：`MODEL_AND_LLM_PROGRESS`
   §8 的「產品線」（核心當腦、llama.cpp 當嘴）明確違反 R1「一份權重」；研究線才對，但必須換題目／協定。
4. 11/28：混語料把 state 沖掉（0/30）、混用兩個 tokenizer（step-0 loss
   9.45）、XPU device lost——都是實作上的小拐彎，已用 curriculum／同一 Qwen
   tokenizer／凍結 base＋小瓶頸修回來。

一句話：真正一路朝需求走的是 **11/28 之後的 RMT →
Qwen+RMT**；在此之前大半力氣花在「量測口徑」與「表徵／規模／分類任務」，TLN 那段是主線之外最長的岔路。但 11/29 的整合測試糾正了一個說法：Qwen+RMT 的 state 只會記合成代號，自然對話是在
`state=None` 下產生的；所以這條分支是**最接近**，不是「已達成」。
