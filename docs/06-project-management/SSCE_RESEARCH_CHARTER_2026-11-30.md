<!--
  FILE_PATH: docs/06-project-management/SSCE_RESEARCH_CHARTER_2026-11-30.md
  FILE_TYPE: documentation (research charter)
  PURPOSE: 校正主從關係 — 數據生命是目標、SSCE 是工程主線、RMT/LRT/SNN 是候選手段
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-30
-->

# SSCE 研究章程：數據生命的工程主線（2026-11-30）

## 一句話現況（新讀者讀這裡就好，不必讀全文或 DUTY_LIFE_PLAN）

- **目標 vs 現狀**：數據生命是目標；SSCE 是工程主線。state 必要性已證明（同 LoRA 關 state
  → 0/36），但多事件回想只有 9-25%、七日未跑。
- **分數**：core 0.00 / adapted 4.94 / system 6.41（定義見
  `INTELLIGENCE_ASSESSMENT.md` §0a）。改裝分不是核心分。
- **7 條未完成任務的當前數字、證據、可重跑判定命令**：一律看
  `scripts/open_research_tasks.json`（由 `check_open_research_tasks.py` +
  `check_fact_gates.py`
  守門，禁止「之後／視情況」）。本文以下章節是歷史推導過程，不是現況來源。
- **最新撤回**：§29-31 的「representation 重疊」根因已撤回——
  `slot_separability.json` 量到 write 增量 cosine
  -0.257（已分開），0.77 是累積漂移不是重疊。R4 低的真正原因仍未定位（排除容量/覆蓋/ 重疊/training 量，指向讀取端）。
- **審計完成（2026-12-01）**：P0 21 份報告量測有效性已逐份判定，見
  `EXPERIMENT_AUDIT_RESULTS_2026-12-01.md`：2 份 VOID（duty_day_smoke、slot_utilization，已被取代且結論撤回），其餘有效。待裁決方向見
  `PENDING_DECISIONS_2026-12-01.md`（D1-D5）。

> 來源：使用者引用 GPT 兩輪分析。核心校正：**數據生命（Data
> Life）從專案一開始就是目標，不是後期產物**；RMT／LRT／SNN／Dictionary／Canonical
> State都只是沿主線尋找實現方式的候選技術。本文把主從關係寫對，並定下一個里程碑。

## 1. 兩個術語（保留，不混用）

| 層次     | 名稱                        | 回答的問題                                                                               |
| -------- | --------------------------- | ---------------------------------------------------------------------------------------- |
| 最終目標 | **數據生命 Data Life**      | 能否形成一個持續存在、累積自身狀態、自主活動、可跨模型延續的數據個體？                   |
| 工程主線 | **系統化狀態容器工程 SSCE** | 如何讓身份／記憶／經驗／目標／職務／權限／內部狀態被保存、更新、運算、驗證、遷移、恢復？ |

SSCE = Systematic State Container
Engineering。研究物件是**一套獨立於特定模型的狀態管理與運行架構**，不是資料庫，也不是單一記憶模組。

**不把狀態容器等同于資料庫**：它是狀態結構 + 狀態運算接口 + 生命週期管理 + 模型適配 + 遷移機制的系統。

## 2. 工程問題拆分（SSCE 五問）

1. **保存 Persistence**：程式停止／換機後，哪些狀態還在？— 已有
   `CoreState`（hash/schema/原子寫入）
2. **運算 State
   Computation**：狀態能否直接進模型計算，不必每次轉文字塞 context？—
   RMT 有 partial，LRT 最小版失敗
3. **演化 State Evolution**：新經驗如何更新舊狀態？矛盾／遺忘／錯誤如何處理？—
   u-state 法位 + rollback 已有雛型
4. **遷移 State Migration**：換模型／架構／環境後如何保留連續性？—
   `Native State Adapter` 介面已有，跨架構未證明
5. **生命週期 Lifecycle**：自主運行／休眠／喚醒／任務管理？—
   `AutonomousLifeCycle` 存在但未閉環

## 3. 既有基礎（不是從零開始，不重造）

| 模組                              | 對應 SSCE 問題                            |
| --------------------------------- | ----------------------------------------- |
| `ai/core/core_state.py`           | 保存（hash/schema/version/原子/拒絕）     |
| `ai/core/state_rollback.py`       | 演化/恢復（opt-in rollback）              |
| `ai/core/qwen_rmt_step.py`        | 模型接口（ai_step/al_step/attach/export） |
| `ai/core/stateful_runtime.py`     | 生命週期（opt-in、per-session lock）      |
| `LAYER_SEPARATION.md`             | 記憶/知識/思考/學習/表層判位              |
| `CROSS_ARCH_STATE_CONTAINER_PLAN` | Canonical/Native 雙層 + P0-P4             |
| `DUTY_LIFE_PLAN`                  | 職務結構 + E0-E4 + 狀態治理               |

## 4. 下一次級里程碑（人為定，不是分數）

> **「換模型後，Angela 能否延續一週的職務與狀態？」**

不是「再把改裝分從 4.94 提高一點」。對應 GPT 的三個決定性實驗：

| 實驗                     | 問題                                                      | 現況                                                            |
| ------------------------ | --------------------------------------------------------- | --------------------------------------------------------------- |
| A 七日職務連續性         | 同模型下，持續 state 是否比歷史摘要更能維持職務           | 一日 smoke 失敗（B 3/36 vs A 13/36）；七日往後                  |
| B **模型更換**（新主線） | 身份/職務/經驗能否跨引擎保留；損失是否可恢復              | 未做；文獻無現成參考                                            |
| C 內部狀態總成本         | C_total = 建立+寫入+讀取+更新+恢復，重用 1/10/100/1000 次 | 部分（E1b 攤提 7.9 次；缺 restore）；`summarize_state_costs.py` |

**實驗 B 是下一個主線**：它直接驗證「模型可換，個體不消失」，也是与其他Agent 系統最能拉開差距的地方（它们保存的是紀錄/任務/結構化記憶，不是「狀態被新引擎理解並繼續運算」）。這裡的「個體不消失」指 external canonical state 的 functional continuity 目標，**不**代表模型 hidden state、主觀身份、經驗連續或意識已實現。

## 5. 驗收條件（先把「什麼才算持續存在」定義成可測）

不先回答「SNN 算不算生命」「LLM 有沒有意識」「狀態等不等於自我」。先定可工程驗證的：

- [ ] 狀態在模型停止後仍存在（`CoreState` 已有）
- [ ] 職務不依賴對話紀錄（u-state 待補）
- [ ] 無對話時依規則活動（`stateful_runtime` opt-in 已有，未閉環）
- [ ] 經驗能轉化成新狀態（`taught_facts` 是記憶非學習，pantry 負結果）
- [ ] **換模型後能恢復主要個體狀態**（實驗 B，未做）
- [ ] 能辨別自己的記憶／推測／錯誤（u-state 的 source/confidence/contradiction 雛型）

## 6. 技術候選者的地位（不是 Angela 本身）

RMT / LRT / SNN /
Dictionary 应被視為**可替換、可比較的技術候選者**，不是 Angela 本身。不再為了提高单一測試分數反覆訓練（改裝分 4.94 已是現行最佳，甜蜜點掃描給了誠實邊界）。

不值得無限制投入：只為 RMT 分數反覆訓練／無明確假設的 SNN 實驗／與現有 Agent 重複的工具排程聊天介面／只加狀態維度不證效益。

## 7. 一句話定位

Angela 的核心研究問題：**如何讓 AI 從「由模型提供能力的單次運算」，轉變為「具有持續狀態與自主生命週期的數據個體」。**
SSCE 是把這個問題變成可驗證工程的主線；下一個里程碑是跨模型個體延續，不是分數。

## 8. 實驗 B 第一步：baseline + Canonical state 落地（2026-11-30）

### 8.1 baseline（`cross_model_baseline.json`）— 如實量到障礙

| 測試                                        | 結果                                                      |
| ------------------------------------------- | --------------------------------------------------------- |
| 跨模型 attach（gru core 接 qwen_rmt state） | **REFUSED**：`state is 'qwen_rmt' but this core is 'gru'` |
| 同 kind 但錯 weights_hash                   | REFUSED                                                   |
| 同模型 native→export→attach round trip      | OK                                                        |

**這是設計性拒絕（R3 正確行為），不是 bug**——正因如此才需要 Canonical/u-state →
Native 的映射層，不能直接搬 state。

### 8.2 u-state 落地（`ai/core/ustate.py`）

SSCE 的 Canonical State 最小資料模型，與模型無關（只 stdlib + json，不 import
ai.* 模型/記憶/知識層，分層 gate ALL PASS）：

- `UItem`：key/value/source/confidence/user_confirmed/model_inferred/
  contradiction/superseded/scope/actionability/timestamps/revision
- `UState`：identity / duties / commitments / recall 四個 bucket
- `supersede()`：新值覆蓋舊值但保留舊項供稽核（%)</+ `contradict()` 標矛盾
- `recoverable_items()`：只回傳有 provenance 且信心>0 的項（可被新引擎映射）
- save/load 原子寫入

測試 6 條 + rollback 8 + core_state 15 = **29 passed**。

### 8.3 下一步（仍未做）

u-state → Native 的實際映射（把 `recoverable_items()`
轉成某模型的 state）與功能連續性量測——才是實驗 B 的核心，不是只定義資料結構。分數不變：core
0.00 / adapted 4.94 / system 6.41。

## 9. 實驗 B 第二步：u-state → Native 序列化映射（2026-11-30）

`ai/core/state_adapter.py`（LAYER:
state-container，只 stdlib+numpy+core_state）：

- `NativeFormat`：模擬不同模型的 native 格式（model_kind / weights_hash / dim）
- `UStateAdapter.encode`：把 u-state 的 recoverable items 寫進固定槽位 h，
  **confidence / user_confirmed / model_inferred / contradiction /
  revision 都編進 tensor 本身**（不是外部 codebook）
- `decode`：只從 tensor 還原 item——容器規格自帶 vocabulary（像 tokenizer），不需要原始 UState 物件或外部記憶

測試（`test_state_adapter.py` 5 條）證明：

- 同格式 round trip ✅
- **不同 native 格式（gru/ssm、dim 128/256、weights_hash 不同）解回同一組 item**
  ✅
- provenance bits 跨 tensor 生存 ✅
- 錯格式解碼被拒絕 ✅
- tensor 單獨足夠（不需外部 codebook）✅

> **範圍更正（2026-12-01）**：上面這一條只對 `state_adapter.py`
> 成立——它用**固定 universe**，vocabulary 內建在規格裡。後來的
> `tiered_state.py`（B1 修法）改用 `hash(key,value)`
> 支援任意未見值，hash 是單向的，所以
> **tensor 本身不足以解碼**；codebook 現在是可匯出的容器內容（`codebook_version`＋format 綁定＋sha256
> checksum， `TieredAdapter.save()/open()` 寫在 `meta.json`／`tensors.npz` 旁的
> `codebook.json`）。所以現況是「**目錄級可攜**」，不是「tensor 單獨可攜」；碰撞也不再被靜默合一，而是掛
> `container:collision` 或直接拒解。詳見 `STATE_LAB_RESULTS_2026-12-01.md`
> §13 與 `open_research_tasks.json` 的 `container-codebook-portability`。

連同 u-state/rollback/core_state 共 **34 測試過**，分層 gate ALL PASS。

### 誠實邊界（不要誇大）

這是**確定性序列化**的容器可攜性證明，不是「新模型理解了舊個體的經驗」。它證明的是「個體狀態的資料（含 provenance）不依賴單一模型格式而遺失」——
SSCE 主張的必要條件，但還不是充分條件。真正的「換引擎後續職務/行為連續」（實驗 B 的行為面）仍未做。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 10. 實驗 B 行為面第一步（2026-11-30）

`probe_cross_model_behavior.py`：同一 GRUCore、同一問題、兩個不同 u-state（不同職務/經驗）經不同 native 格式映射：

| 量                              | 結果                |
| ------------------------------- | ------------------- |
| 輸出分布 cosine（state A vs B） | **0.982**（不同）   |
| L2 距離                         | 0.1005              |
| `output_changed_by_state`       | **true**            |
| top token A / B                 | 11 / 11（**相同**） |
| 容器 round trip A/B             | true / true         |

**誠實解讀**：狀態確實進入了模型運算（分布被扰動）＝SSCE「狀態參與計算」的必要條件成立。但 top
token 相同，代表還沒到「會答出差異」——這不是已訓練 reader 的答案，也不是「新模型理解了舊個體」。登錄簿 item
`cross-model-behavior-continuity`
的完成條件（兩臂 ≥24/30 且差距 ≤10pp）仍未達，需要訓練過的 reader。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 11. 實驗 B trained reader（2026-11-30，跑前登記）

`train_cross_model_reader.py`：把 u-state 的職務 item 序列化成兩個 native 格式（gru/hash
a、ssm/hash b，dim 256），共享 decoder 用兩個小投影 +
head 從任一格式讀出物品 value。題目是「key → value」讀出（16 pair、4 key×4
value），測的是**跨格式 state readout**，不是語言理解。

跑前門檻（登錄簿 cross-model-behavior-continuity 的 done_when）：A ≥24/30、B
≥24/30、兩臂差距 ≤3/30，held-out seed
20261212。400 步訓練在跑。若過，代表「同一份 canonical
state 能被不同格式的 reader 讀出相同內容」——功能連續性的最小證明；若不過，如實記並留登錄簿。

注意：這不是自然語言問答，也不是「新模型理解舊經驗」；是容器→native
→可訓練 reader 的讀出路徑是否通。核心分/改裝分不變。

### 11.1 trained reader 結果（最小版 PASS，但邊界明確）

`cross_model_reader.json`（400 步、held-out seed 20261212）：

| 格式            | 正確      | gap |
| --------------- | --------- | --- |
| A（gru/hash a） | **30/30** | 0   |
| B（ssm/hash b） | **30/30** | 0   |

跑前門檻（A≥24、B≥24、gap≤3）全過。

**這是功能連續性的最小證明**：同一份 canonical
state 序列化成兩個不同 native 格式，trained
reader 都能讀出相同職務 value。但必須誠實標：

- 任務是 4 key × 4 value 的**序列化讀出**，不是自然語言問答
- 不是「新模型理解了舊個體的經驗」，是容器格式 + 可訓練讀出路徑通
- 1.3 秒完成，說明任務簡單，不應外推成通用能力

登錄簿 `cross-model-behavior-continuity`
的 current 已更新為「最小版過、完整版（自然語言職務題）未做」，done_when 改為
`probe_duty_day --samples 12：換模型後 B_state.correct ≥24/36 且差距 ≤6/36`，任務保持開放，不冒充已完成。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 12. GPT 第三輪查證：三個「通過/失敗」的範圍修正（2026-11-30）

GPT 直接讀 code，抓到三處我沒標清楚的範圍限制，查證屬實：

### 12.1 cross_model_reader 30/30 不是真跨模型

`train_cross_model_reader.py` 的 A/B 都用**同一個 UStateAdapter**、同 dim
256，「gru/ssm」只是 NativeFormat 標籤，沒有真的載入 GRU/SSM 模型；讀取器是兩個線性投影 + 同一分類頭；universe 是固定 4key×4value，held-out 只換抽樣順序。→
30/30 證明「小型讀取器能從 16 種已知組合辨識 value」，
**不是**不同神經架構理解同一個人的狀態。登錄簿保持開放正確。

### 12.2 state_adapter 是固定規格序列化

`state_adapter.py`
用 16 固定槽位；未知 key/value 直接略過；decode 需預先共享 universe；source 原始字串被轉成 "container"（只留旗標）。→ 是「按共同規格序列化」，不是任意狀態自由遷移的通用容器。列為已知限制。

### 12.3 duty_day 公平性仍缺一臂（已修）

原 A 用 `disable_adapter()`（關 LoRA）、B 用 RMT adapter
→ 不是「只差 state」。修法：`GatedQwenRMT.forward(state_off=True)`
把 read_mem 歸零、**其餘 LoRA/base/write-memory 完全相同**；probe 新增 A2_same_lora_state_off 對照臂。這是唯一能回答「state 讀寫本身加了什麼」的公平比較。重跑在排程中。

### 12.4 研究紀律（GPT 認可）

跨模型讀取 30/30 通過後沒有宣稱跨模型個體連續性成功，仍把自然語言職務列未完成——這個「成功範圍 vs 未解決問題分開記錄」的做法被認為是好的。

## 13. BM25 鏡子（freebuff 建議，2026-11-30）— state 輸給外部檢索

`probe_bm25_mirror.py`
30 題、同種子、同一批多事件 fact 題，三臂（不訓練、不加參數）：

| 臂                          | 正確      |
| --------------------------- | --------- |
| A 完整歷史直塞              | **27/30** |
| B BM25 檢索（2 行外部記憶） | **11/30** |
| C 內部 RMT state            | **7/30**  |

`state_beats_bm25: false`（跑前規則：C≤B 則 state 價值不在檢索正確率）。

**這是全項目最便宜也最扎心的對照**：之前只比「state vs 沒有記憶」，沒比「state
vs 有記憶但用檢索」——後者正是 Mem0/Zep/Letta 的做法。結果：state 連三行 BM25 都輸。所以 state 的價值**目前不在「記得比較準」**，按跑前規則只能落在：跨會話、換模型、上下文清空後仍能延續（實驗 B）——而那正是外部系統也缺、我們 u-state + 跨模型 reader 在做的方向。

配合 oracle（§34，寫入當下就讀不出）與增量正交（§32）：

- write 端：增量已分開、slot 全用，但 representation 不可讀
- read 端：全局 gate 不是 per-slot query-conditioned
- 成本端：state 展開 64 token，比完整歷史序列還長（E1）

公平的外部對比口徑（MemoryAgentBench）下，Mem0/Zep/Letta 誠實分也只有 20–30%，所以 7/30 不算丟人；但**我們不能拿「別人也低」當進步**，跑前規則已寫死：C≤B 就是 state 價值不在檢索。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 14. 人格資料存哪：用戶假設被否證（2026-12-01）

用戶假設：人格是少數穩定值、高頻重用，正好命中 E1b「重用 ≥8 次後 state 比外部便宜」，所以人格最適合放內部 RMT
state。

`probe_personality_storage.py`（8 欄位、同模型、不訓練）：

| 方案          | 正確    | 單次延遲 | 序列 token | 寫入一次 |
| ------------- | ------- | -------- | ---------- | -------- |
| A 完整 prompt | 3/8     | 6.28s    | 70         | —        |
| B 摘要 RAG    | 0/8     | 6.26s    | 63         | —        |
| C RMT state   | **0/8** | 2.59s    | 72         | 0.42s    |
| D dict 查找   | **8/8** | **0s**   | 0          | —        |

重用 100 次累計：A 628s、B 626s、C 259s（**省一半以上**）、D 0s。

**判讀（跑前規則）**：

- 「重用省成本」**成立**——C 比 A/B 快 2.4×，正如用戶所說。
- 但 C 的正確率 **0/8**——人格寫進 state 後一個欄位都答不出。
- C 輸給 D（dict 8/8、零成本）在正確率與成本上→ 跑前規則命中：
  **人格該放 config/canonical dict，不是模型權重**。

所以用戶假設「人格最適合內部 state」**被否證**。state 的優勢是跨會話/ 換模型延續（實驗 B），但人格是固定少值高頻查找——dict 才是正確Storage，放進不可讀的 RMT
state 只會得到 0 分。這也印證 §13（state 不贏檢索）與§34（write
representation 不可讀）：state 目前不適合承載「要精確讀出的穩定值」。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 15. 人格測試 0/8 的兩次修正（2026-12-01）— 如實記錄下結論太快

用户問「0/8 會不會又是哪出問題」，查證後我**兩次下結論都太快**：

1. 第一次（§14）：直接接受 0/8，寫「人格不適合 state」→ 太快。
2. 第二次：trace 見 state norm 1442 vs mem
   4.41，判「mega-turn 耦合」，改逐欄位寫入 →
   **也錯**：`personality_storage_v2.json` 逐欄位寫入後 state norm 1507、C 仍
   **0/8**。
3. 第三次 trace（正確定位）：
   - mem norm 4.41；**寫一次 state
     norm 就 1421**，後續 1411/1415（穩定，不是越寫越大）
   - 所以不是 mega-turn、不是累加爆炸——是 `mem_write`
     訓練出的 state 尺度本來就是 ~1400（遠大於 mem anchor
     4.4），語言頭看不到可讀分布
   - read gate sigmoid ≈0.51 只把它削到 ~700，仍巨大

**最終判讀（不修 dialect）**：state 在這個 adapter 上把 write 表徵放大到語言頭不可讀的尺度 → 任何「精確讀出穩定值」（人格/fact 都一樣）都是 0。dict
8/8 是對的結論（人格該放 config），但理由不是「人格不適合 state」, 而是「這個 state 訓練目標本身就不可讀」——這是 §34
oracle 的同一根因。

**帶來的實際改寫**：下一個該修的不是 probe、不是人格 storage 策略，而是
**mem_write 的 scale 正則化**（讓 state 尺度接近 mem
anchor，語言頭才讀得到）。這是對症的訓練目標，不是再換 storage 方案。分數不變：core
0.00 / adapted 4.94 / system 6.41。

## 16. 第三次修正：對照臂本身無效（2026-12-01）

用户提醒「其他對照方案也該檢查，別讓問題主導結論」。trace A/B 臂：

- A 完整 prompt 3/8：輸出「嗯，用戶問我的稱呼是什麼。首先，我需要確定…」
- B 摘要 0/8：輸出「嗯，我需要分析用戶的問題…」

→ 三個模型臂（A/B/C）都用 max_gen=24，但 Qwen 的 `</think>`
思考還沒結束就被截斷，**根本沒進入答案**。所以 A 的 3/8、B 的 0/8、C 的 0/8 都是量測缺陷，不是能力差異；只有 D
dict 8/8 有效（不走模型）。

**§14/§15 的結論全部撤回**（人格不適合 state / mega-turn 耦合 / mem_write
scale 是根因）——都被單一异常主導，沒檢查對照臂。

修正：max-gen 24→128、剝掉 `</think>` 前導再判定，v3 重跑中。dict
8/8 保留（不受生成影響）。等 v3 才定稿「人格該存哪」。

這是同一類錯誤的第四次（E1 token、A 組污染、LRT
latent、0.77 漂移、這次對照臂截斷）——**先確認所有臂的量測都有效，再比較**。

## 17. 人格測試 v3 定稿（2026-12-01）

max_gen 128 + 去 think 前導（`personality_storage_v3.json`）：

| 方案          | 正確    | 單次  |
| ------------- | ------- | ----- |
| A 完整 prompt | 4/8     | 31.5s |
| B 摘要 RAG    | 4/8     | 49.1s |
| C RMT state   | 0/8     | 4.0s  |
| D dict        | **8/8** | 0s    |

- 確認 v1/v2 的 A/B/C 低分有 max_gen=24 截斷缺陷（A 3→4、B 0→4）。
- 但 C 在 128
  token 下仍 0/8，trace 實際輸出「老師」「性格外向」→ 不是截斷，是 state 的 write
  representation 真的不可解碼（混成別的內容）。
- §15 的「state scale 是根因、該修 scale 正則化」撤回：norm
  1507 是穩定尺度，不是可讀性的唯一因素；正確說法是 write
  representation 不可解碼（與 §34 oracle 同一根因）。
- §14「人格不適合 state」的**結論保留但理由改**：dict
  8/8 有效（不走模型），人格該放 config；但模型臂只有 4/8，所以不能說「state 比 prompt 差很多」（C
  0 vs A 4 有量測口徑差異：精確短答案不適合用生成判定）。

**人格測試的有效結論只有一條**：固定少值、高頻精確查找的資料，dict 查找 8/8 零成本是正確歸屬；不必放進模型（state 或 prompt 都打折）。

分數不變。接下來依用户要求開始全面審計（EXPERIMENT_AUDIT_PLAN）。

## 18. 「真跨模型」實驗的現實限制（2026-12-01，不冒充成果）

用户要求「你決定並繼續，不要跑偏」。我嘗試 `probe_true_cross_model.py`
用真 GRUCore + QwenRMT 讀同一 u-state，但結果 GRU 8/30（≈random 3選1）、Qwen
bound 0/8，**不作結論**：GRU reader 只 200 步/3 pair/8
token 太粗糙，而且更根本的限制是——

`state_adapter`
用 16 固定槽 + 共享 universe（`NativeFormat`/`UStateAdapter`），未知 key/value 直接略過（章程 §12.2 已記）。所以：

- 測「未見過的 identity/duty 值」→ 根本編不進 state，不是模型讀不出
- 測「已知 4key×4value」→ 就是 `cross_model_reader`
  已做的 30/30 序列化讀出，不是真泛化

**判斷**：在現有容器規格下，「真跨模型個體延續」無法被有效測試——瓶頸在容器容量/詞彙，不是模型的認知連續性。要測必須先擴充容器（可變長或 hash 定址、不需共享 universe），那是新機制開発，不是 probe 調整。

我**不把 8/30 寫進任何結論、不加 manifest、不當成果**。這支 probe 保留為「已知限制的措施」痕跡。D2（state 是否投入）的答案因此更清楚：現有 16 槽容器撐不起「人格/身份/職務」的通用跨模型延續，需先扩容器或接受限制——仍屬 PENDING_DECISIONS，由使用者裁決。

分數不變：core 0.00 / adapted 4.94 / system 6.41。
