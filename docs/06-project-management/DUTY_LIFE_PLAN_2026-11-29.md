<!--
  FILE_PATH: docs/06-project-management/DUTY_LIFE_PLAN_2026-11-29.md
  FILE_TYPE: planning
  PURPOSE: 職務導向數據生命 — 把持續狀態從上下文窗口轉成模型可運算的內部狀態
  VERSION: 1.0.0-dev
  STATUS: active (planning)
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 職務導向數據生命：整合計畫（2026-11-29）

> 來源：使用者引用 GPT 四段分析（Hermes/OpenClaw/LangGraph 對照、職務而非工具、四種偏移、窗口→時間維度、狀態要進入模型運算）。本文把這些想法
> **落地到本專案已有的東西**，列出可證偽的實驗與紅線，不重造既有模組。

## 1. 定位（照使用者 + GPT 修正）

不是「更好用的 AI 工具」，而是**能長期承擔職務的數據生命**：即使沒有新指令，仍處於自己的生命週期；任務是它持續生活與履行職務的一部分。與一般 Agent 的差別：

|      | 一般 Agent               | Angela 目標                         |
| ---- | ------------------------ | ----------------------------------- |
| 任務 | 收到→執行→保存→等下一次  | 持續生活，任務只是其中一部分        |
| 狀態 | 對話歷史／摘要，下次重建 | 模型可運算的內部狀態 S(t)，直接延續 |
| 模型 | 推理服務                 | 可替換的認知引擎                    |

GPT 自己的修正要一併保留：**持續存在是必要條件，不等於生命本身**；還要自主活動、經驗更新、內部狀態變化、環境互動共同形成。

## 2. 與 Hermes / OpenClaw / LangGraph 的關係（不當成要超越的對象）

| 專案      | 它做什麼                                                          | Angela 的取捨                                       |
| --------- | ----------------------------------------------------------------- | --------------------------------------------------- |
| Hermes    | 工作經驗→MEMORY.md/Skill→注入 system prompt；成熟工具/排程/跨平台 | 借鏡代理層，但不把「文字記憶注入」當成內部 state    |
| OpenClaw  | Gateway 留狀態/記憶/憑證，模型與 harness 可換                     | 系統層相似；Angela 還要模型原生狀態遷移（尚未證明） |
| LangGraph | workflow state/checkpointer/store，中斷恢復                       | 保存工作流程，不是模型神經狀態                      |
| OpenHands | 實際軟體開發 Agent                                                | 用途不同，只有工具代理相似                          |

**Angela 的辨識點不是「多了 SNN」或「多了記憶」，而是六個條件的組合**：AI 自己持有內部狀態／跨時間持續／模型可替換／跨架構接續／學習改變內部狀態與行為／不靠每次指令才運作。**第 4 點目前未解決**（`CROSS_ARCH_STATE_CONTAINER_PLAN`）。

## 3. GPT 的四種偏移 → 專案已有對應

| 偏移         | 持續狀態能否改善                 | 本專案對應                                                        |
| ------------ | -------------------------------- | ----------------------------------------------------------------- |
| 記憶偏移     | 明顯改善                         | `CoreState` + 跨回合 probe 8/12 vs 0/12                           |
| 目標偏移     | 可改善，需目標管理               | ⚠️ 弱：`AutonomousLifeCycle` 有決策，但未接 core state            |
| 行為偏移     | 部分改善                         | ⚠️ 規則執行 vs 一致性未量                                         |
| **認知偏移** | **可能惡化**（錯誤被保存、放大） | ⚠️ 需要來源追蹤／信心／矛盾／修正 → `u-state`（P1 of cross-arch） |

**關鍵誠實點**：持續性放大正確與錯誤經驗。所以 `u-state`
必須有source/confidence/contradiction/修正，而不是只把事實存起來。

## 4. 「職務結構」的新資料模型（專案目前空白）

現有 `MULTI_ROLE_PLAY_AGENT_PLAN`
是 persona/prompt 角色，不是職務承載。新增一個**職務狀態**欄位（放進
`u-state`，與 native state 分開）：

| 欄位                           | 意義                       | 目前狀態                             |
| ------------------------------ | -------------------------- | ------------------------------------ |
| identity / duty                | 我是誰、承擔什麼職務       | 無（persona 是 prompt 字串）         |
| responsibilities / permissions | 應做什麼、可自主決定什麼   | ExecutionGate 有權限，但未綁職務     |
| current_state                  | 環境／進度／未完成         | `CoreState.tensors` 是 raw，不是命題 |
| experience / growth            | 過去經驗如何改變判斷       | 弱（pantry/learning 負結果）         |
| autonomy                       | 無指令時是否仍能察覺與行動 | `AutonomousLifeCycle` 存在，未閉環   |

紅線：**職務狀態不得冒充學習**（`LAYER_SEPARATION`
第一問：刪來源還答得出來嗎）。

## 5. 核心工程假設（要測，不是宣稱）

> 把持續狀態從上下文窗口分離，轉成模型可直接運算／更新／延續的內部表示，以減少歷史反覆輸入的成本，並建立長期行為連續性。

- **省資源的條件**：狀態要保持固定/受控大小且**不展開成大量 token 再送回模型**。若每次展開成 token，只是換地方存，沒解決窗口問題。
- **代價**（照 GPT）：計算維護、反應延遲、切換自由、狀態污染、系統複雜度。這些都要量，不能假裝免費。

## 6. 後續實驗（由小而大，每一步有對照與跑前登記）

### E0 — P0 read gate 獨立驗證（✅ 已完成，見不變量 §12）

adapter_gate：fact 26/30、正式題 65/65 非空 / 26/65 正確。
**這是所有後續實驗的前置**：模型對一般題連答案都沒有時，談職務狀態沒有意義。

### E1 — 三種記憶機制的同題對照（進行中，smoke 已推翻假設）

**設計修正**：原寫「凍結 knowledge 題」是錯的——那些題不需要記憶，量不出機制差異。改為 teach→recall 題（留出關係句式），見
`scripts/probe_memory_mechanisms.py`。

三機制（同一模型、同題）：

- A 完整歷史上下文
- B 外部摘要記憶（RAG）
- C 內部 RMT state（adapter_gate）

**量測缺陷已修正**：第一版只量 prompt token，但 RMT 每次 forward 仍把 32 read +
32 write memory tokens 拼進序列。修正後量「實際送進 Qwen 的序列」。

3 題 smoke（修正後）：

| 機制         | prompt token | 實際序列 token | 延遲      | 正確 |
| ------------ | ------------ | -------------- | --------- | ---- |
| A 完整歷史   | 27.3         | 27.3           | 10.2s     | 3/3  |
| B 外部摘要   | 24.3         | 24.3           | 15.2s     | 3/3  |
| C 內部 state | 8.3          | **72.3**       | **24.2s** | 2/3  |

**結論（`supported: False`）**：C 的 prompt 虽短，但 state 展開成 64 個 memory
tokens 送回模型，實際序列比 A 長 2.6 倍、延遲翻倍、正確率下降。所以「內部狀態省下大半上下文成本」目前**不成立**——RMT 只是把歷史換地方存，沒有省掉注意力計算。這正是本計畫紅線所預期的失敗模式。跑前登記的門檻（C
seq < 60% A 且正確 ≥70%
A）未過，如實記，不調門檻。30 題全量在跑；若同方向，則 E2 之前須先解決「memory
tokens 展開成本」。

### E2 — 七日職務持續性測試（GPT 建議，但要縮小到可跑）

A 組對話歷史／摘要，B 組持續狀態；**同模型、同初始職務、同每日事件**。每天：固定職責 + 臨時委託 + 新資訊 + 矛盾資訊 + 無指令時段 + 延續情境。量：職務一致性／目標維持／記憶正確／衝突處理／行為連續／自主性／錯誤修正。控制：上下文預算、工具、任務難度相同，否則无法归因。

> 七日是目標；先做 **1 日 smoke（6 事件）** 確認管道，再放大。

### E3 — 模型可替換 + 狀態接續（接 cross-arch P2）

A 教虛構人物 → 導出 u-state + native state → 換 adapter/模型 →
B 直接問。量資料/功能/行為三層連續性（見 cross-arch plan §5）。

### E4 — 跨架構（Qwen-RMT → GRU/SSM/SNN）

native→u→native 映射 + 驗證；記錄哪些命題可轉、哪些丟失。不預期無損。

## 7. 紅線（避免跑偏）

- 不把 Hermes 當超越對象；借鏡成熟代理層，專注入部狀態。
- 不把「 Memorie.md 注入 system prompt」當成 Angela 的內部 state。
- 不把職務/persona 字串冒充持續狀態或學習。
- 不把「狀態可交接」說成主觀意識／身份連續。
- 不因 GPT 列的外部專案而開新測試維度；先完成 E0→E1→E2 的量測鏈。
- 核心分仍 0.00；任何「提升」都要經人為量測決定（`CORE_SCORE_DECISION`）。

## 8. 與既有文件的 relation

- `CROSS_ARCH_STATE_CONTAINER_PLAN`
  — 雙層容器／P0–P4；本計畫 E3/E4 與其 P2/P3 對齊。
- `RMT_LITERATURE_FIX` — read gate 的論文依據；E0 的成果來源。
- `CORE_SCORE_DECISION` — 核心分不默默改；E1/E2 是能力量測，不是評分改寫。
- `LAYER_SEPARATION` — 職務狀態不得冒充學習。
- `MULTI_ROLE_PLAY_AGENT_PLAN`
  — 既有 persona 角色，與本計畫「職務」不同，不混用。

### 9.8 兩個版本矛盾：以公平版為準（2026-11-29）

舊量測版 30 題（**有 defects，不能採信**）：C prompt 8.4 token、正確 22/30 vs A
24/30 → 腳本判 `supported: True`。但這版：

- 只量 prompt token，沒算 RMT 每 forward 的 64 個 memory token；
- C 的 state 建立成本沒計入；
- A/B 關 LoRA、C 開 LoRA → 差異不能歸因於記憶機制。

公平版（三缺陷皆修）3 題 smoke：C 實際序列 72.3、延遲 23.6s、正確 2/3 vs A
27.3/9.6s/3/3 → `supported: False`。

**結論：不採信舊版的 True。**
它不是「省資源被證明」，而是量測缺陷造成的假陽性（正好是 GPT 警告的「只看 token 數」）。公平版 30 題在跑；若仍 False，則 E1 正式否定「目前 RMT 省資源」，E2 往後。

### 9.9 E1 公平版 30 題定案：`supported: False`

`memory_mechanisms_fair.json`（同 adapter、C 含 write、量實際序列）：

| 機制             | prompt | 實際序列 | 延遲     | 正確      |
| ---------------- | ------ | -------- | -------- | --------- |
| A 完整歷史       | 26.7   | 26.7     | 3.3s     | **27/30** |
| B 外部摘要       | 23.7   | 23.7     | **2.2s** | **27/30** |
| C 內部 RMT state | 8.4    | **72.4** | 7.9s     | 22/30     |

跑前門檻（C 序列 <60% A 且正確 ≥70% A）**未過**：

- C 序列是 A 的 **271%**（不是 <60%）→ 省上下文假設不成立；
- C 正確 22/30 = A 的 81%（這部分達標），但代價是 2.7× 序列 + 2.4× 延遲；
- B 外部摘要反而最快（2.2s）且同正確率（27/30）。

**結論**：目前 RMT 把 state 展開成 64 個 memory
token 每次 forward 送回模型，不是省資源，是換地方存。E1 正式否證「內部狀態省下大半上下文成本」。這與 DUTY_LIFE_PLAN 原本的紅線一致，且 GPT 的公平性質疑被證實。

**下一個决定點（不默默開新訓練）**：

- E1b：攤提成本（10/50/100 次重用），看 state 建立成本能否攤薄；
- E1c：LRT 式「不展開 memory token」（重用既有 hidden
  state），直接對應 E1 發現的缺陷。兩者都是小實驗／設計，不開大訓練主線。
- E2 七日測試維持往後。

## 10. E1b / E1c 交叉結論（2026-11-29，三十題定案）

### E1b 攤提成本（20 題，`amortized_cost.json`）

| 重用 | 內部 state | 外部摘要 | 便宜者       |
| ---- | ---------- | -------- | ------------ |
| 1    | 0.68s      | 0.35s    | 外部         |
| 10   | 3.58s      | 3.53s    | 外部（接近） |
| 50   | 16.5s      | 17.6s    | **內部**     |
| 100  | 32.7s      | 35.3s    | **內部**     |

crossover **7.9 次**，攤提假設 **成立**。`supported: true`、跑前門檻 N*
≤100 過。

### E1c LRT 可行性（30 題，`lrt_feasibility.json`）

| 機制                           | 正確      | 實際序列 |
| ------------------------------ | --------- | -------- |
| RMT（展開 memory token）       | **25/30** | 72.8     |
| LRT（重用 hidden，0 新 token） | **0/30**  | 8.8      |

`candidate_worth_training: false`：不重訓下 hidden
state 完全不帶 fact 內容。LRT 不是「已可用」的替代，是「需訓練才有資格當候選」。

### 三個實驗合起來的正確圖象（避免單一結論誤導）

| 說法                            | 判定                 | 來源                                      |
| ------------------------------- | -------------------- | ----------------------------------------- |
| 「內部 state 省上下文成本」     | **不成立（單次）**   | E1 公平版：序列 2.7×、延遲 2.4×、正確較低 |
| 「內部 state 永遠較貴」         | **不成立（重用）**   | E1b：≥8 次後反而便宜，100 次省 ~10%       |
| 「LRT 不展開 token 可直接替代」 | **不成立（需訓練）** | E1c：0/30 vs RMT 25/30                    |

一句話：**RMT 的成本缺陷是「單次使用」，狀態能重用就划算；LRT 雖省 token 但目前不帶內容**。所以接下來不是二選一，而是「讓狀態重用起來」的工程（session 內多輪复用 state）＋ LRT 作为需訓練的長期候選。

### 下一階段（不開新大訓練，先做可證偽的小步）

1. **E2 調整**：七日職務測試現在有条件做了——但要**每個 session 內重用 state 多次**（利用 E1b 的 crossover），否则量到的是單次成本的假象。先 1 日 smoke（6 事件），每次事件复用同一 state
   ≥10 次。
2. **E1c-lite**：若要做 LRT，先只訓練一個 small
   hidden→state 投影（不開大訓練），量是否能從 0/30 上升到 ≥8/30；達不到就停，不硬做。
3. u-state 必備欄位（provenance/confidence/contradiction）維持 §9.3 要求。
4. 核心分 0.00 不變；改裝模型分 4.31 不變。

### 10.1 E2 一日 smoke 全量（12 天 × 3 題）— 誠實解讀

`duty_day_smoke.json`（12 天）：

| 機制         | 正確     | 延遲 | 序列  |
| ------------ | -------- | ---- | ----- |
| A 完整歷史   | 13/36    | 8.4s | 125.2 |
| B 持久 state | **3/36** | 9.9s | 76.6  |

腳本因跑前門檻 `B >= A - n/3 = 13 - 12 = 1` 標 `non_catastrophic: true`，
**但這是門檻訂得太寬造成的假綠燈**：B 只有 A 的 23%，是明確退化。記錄原则：機械判定為 true 時仍要讀數字，不能只看布林——與 E1 舊版
`supported: True` 是同類陷阱。

根因由 `state_accumulation` 隔離（見 §10.2）：RMT write
head 多次寫入互相干擾。一日都撐不住，七日測試在此缺陷下無意義，維持往後。

## 11. 使用者假說：write token 強度一致是否造成覆蓋？

### 11.1 機制查證（支援假說的結構面）

`train_qwen_rmt.py::forward`：

```python
new_state = self.mem_write(hs[:, self.memory + n :, :])  # 32 write tokens → state
```

32 個 write
token 各自經同一個線性層投影，**沒有注意力加權、沒有位置區分「哪個是核心 token」、沒有聚合**——所有尾端 token 強度一致。使用者直覺「一句話的核心 token 與其他 token 強度一致」在結構上成立。

### 11.2 探針（`probe_write_strength.py`，8 題）— 事後放大救不回

設計：先教目標 fact（確認 state 當下記得住，eligibility=0 跳過），再用無關 fact 覆蓋，比較：

| arm                          | 覆蓋後命中 |
| ---------------------------- | ---------- |
| baseline                     | 0/8        |
| capacity_pad（補 memory 列） | 0/8        |
| intensity_all（state ×2）    | 0/8        |
| intensity_last（最後列 ×3）  | 0/8        |

**結論**：所有「覆蓋前會、覆蓋後不會」的題目，事後放大強度或加容量都救不回來。資訊是在
**write 當下**被抹掉，不是被低估。所以修法必須在寫入時學會選擇性／加權（正好是正在跑的
`train_multiwrite` 做的事），不是事後調整 state。

### 11.3 XPU device lost（如實）

`train_multiwrite` XPU 版在 step 0 即
`UR_RESULT_ERROR_DEVICE_LOST`，已終止；改 CPU 重跑（smoke step 0
loss=4.27，可行）。這是硬體，不是方法失敗。

## 12. 多次寫入基準線（30 題，`state_accumulation.json`）— multiwrite 對照錨點

| arm               | 命中      | 答案落在教學集合外 |
| ----------------- | --------- | ------------------ |
| R1（寫一次就問）  | **30/30** | 0/30               |
| R2（+1 無關寫入） | **1/30**  | 29/30              |
| R4（+3）          | **2/30**  | 30/30              |
| R6（+5）          | **3/30**  | 30/30              |
| CORR（教後更正）  | **2/30**  | 30/30              |

這是 `train_multiwrite` 的**對照錨點**（同一 probe、種子
`20261206`）：multiwrite 完成後，R1 不得退化（≥24/30），R4 須從 2/30 升到 ≥12/30，且集合外答案下降。這是唯一判定修法有效的標準，不事後改。

根因如 §11：32 write tokens 無加權 → 新寫入抹掉舊內容，不是低估。
`train_multiwrite`
用「教 k 筆→問 k 筆」的 session 讓 CE 強迫 state 同時保留多筆，是針對根因的訓練修法（不是推論時事後調整）。CPU 重跑中（XPU
step 0 DEVICE_LOST，硬體問題）。

## 13. 資源限制（如實，2026-11-29）

`train_multiwrite` 兩次卡住都不是方法錯，是資源：

1. XPU 版 step 0 `UR_RESULT_ERROR_DEVICE_LOST`（硬體不穩，已知問題）。
2. CPU 版 `--sessions 477000`：載入 1.1GB JSON + Qwen base + 6-turn
   backward 把 15GB
   RAM 吃到 13GB，系統 swap 導致行程停滯（%CPU=0）。我 kill 的是 shell
   PID，真正 python 子進程（153654）還活著吃了 40% RAM——
   **教訓：kill 背景訓練要確認子進程，不能只 kill shell**。

可行參數：`--sessions 5000 --steps 300 --batch 1 --max-len 128`，synthetic-ratio
0.5（多筆 fact
session 才是要學的，477k 對話用不到）。每 100 步 checkpoint。若 300 步把 R4 從 2/30 提升到 ≥12/30 就足以證明「學會選擇性寫入」，不需 3000 步。

## 14. multiwrite 訓練完成（待判定，2026-11-29）

可行規模跑完：`sessions 5000 / steps 300 / batch 1 / max-len 128 / lr 1e-4 / synthetic 0.5 / facts-per-session 3`，loss
3.68→2.16，checkpoint 每 100 步正常。adapter 118 keys 含 `mem_gate`，recipe 標記
`multi-fact sessions: write k facts, then ask all k`。

**判定在跑**：`probe_state_accumulation.py --adapter ...multiwrite_adapter`
同一種子 `20261206`，對照 §12 基準（R1 30/30、R4
2/30、集合外 30/30）。跑前門檻不改：R1 ≥24/30、R4
≥12/30、集合外下降。三項全過才算修好；任一項不過就照實記「300 步不足以學會選擇性寫入」，不事後延長或降門檻。

## 15. multiwrite 判定：部分改善，未達門檻（2026-11-29）

同一 probe／種子 `20261206`，300 步 multiwrite adapter：

| arm          | 基準  | multiwrite | 跑前門檻 | 判定        |
| ------------ | ----- | ---------- | -------- | ----------- |
| R1           | 30/30 | 30/30      | ≥24/30   | ✅ 無退化   |
| R2           | 1/30  | **12/30**  | —        | 大幅改善    |
| R4           | 2/30  | **7/30**   | ≥12/30   | ❌ 未達     |
| R6           | 3/30  | 4/30       | —        | 略升        |
| CORR         | 2/30  | 9/30       | —        | 改善        |
| 集合外（R4） | 30/30 | **0/30**   | 下降     | ✅ 腐化消失 |

**三項沒全過**：R4 7/30 <
12/30。照跑前承諾：不降門檻、不因「快到了」延長訓練、不宣稱修好。如實記「300 步學會了寫 2 筆不洗掉（R2
1→12、集合外 30→0），但寫 4 筆仍撐不住」。

這是**部分成功且方向正確**：使用者的「write 強度一致→覆蓋」直覺被證實為可訓練修復的缺陷（選擇性寫入學得會），只是當前訓練量/規模不足。下一步若要继续，需人為決定『放大 training（更多步／更多 facts-per-session）是否值得』——屬新一輪訓練，不默默開。

核心分 0.00、改裝模型分 4.31 皆未變；兩份報告進 manifest critical（25 總）。

## 16. 整理 +「覆蓋式 write」假說被推翻（2026-11-29）

盤點：core 0.00／adapted 4.31／system 6.41（皆未變）；8 提交待 push；manifest 25
critical；multiwrite 部分改善（R1 30/30、R2 12/30、R4 7/30、集合外 0/30）。

思考：R4 停 7/30，我懷疑「write 是覆蓋式而非累加式」——若如此，再多訓練只是讓它覆蓋得更聰明，該換 write 機制（append/addressing）。先做便宜診斷（`probe_write_dynamics.py`）再決定，不直接開新訓練。

5 題 smoke 結果**推翻假說**：

- cos(s1, s2) = **0.90**（高度相似，不是覆蓋）
- 32/32 slot 都变，但 relative change 0.46（幅度小）
- `overwrite_dominates: false`（跑前定義 cos<0.3 且 >24 slot 大幅变化）

所以 write 是**累加式**：第二筆沒有洗掉第一筆，只是所有 slot 被小幅更新。R4 卡住不是覆蓋，是「更新太平均、沒學到哪個 slot 代表哪筆 fact」。

**因此槓桿判斷反轉**：再多訓練是合理的（不是我原先以為的「該換機制」）。若 20 題確認，下一步是邁代式加大 multiwrite 訓練（更多步／facts-per-session），而不是改 write 機制。這是一次「便宜診斷擋住錯誤方向」的實例——避免走錯没發現。

## 17. write dynamics 20 題定案 + 迭代訓練（2026-11-29）

`write_dynamics.json`（20 題）：cos(s1,s2)=0.9001、relative change 0.4675、32/32
slot 小幅变化、`overwrite_dominates: false` —
**累加式 write 定案**。R4 停滯不是覆蓋，是更新太平均（沒學會 slot 與 fact 的對應），所以槓桿是再訓練而非改機制（與 §16 的 5 題 smoke 一致）。

迭代訓練（跑前登記，門檻不改）：從 300 步 multiwrite adapter 繼續，
`facts-per-session 3→5`、`steps 300→600`、`lr 1e-4→5e-5`（低以保持已學）、
`sessions 5000 / batch 1 / max-len 128`（可行資源規模）。Smoke step 0
loss=7.16（5 facts 較難，正常）。

**判定**（完成後用同一 `probe_state_accumulation` 種子 20261206）：R1 ≥24/30、R4
≥12/30（從 7）、集合外答案下降。三項全過才算修好；不過就照實記「5
facts 仍不足」，不降門檻、不無限迭代。

## 18. 使用者的「訓練分佈／uniform prior」推測（2026-11-29）

使用者推測：關鍵不是覆蓋機制，而是**沒訓練對**——以「今天星期幾」為例，模型對一～日輸出概率平衡（uniform
prior）；訓練把一～日都當事實教，今天週一答週一；次日告知週二後，state 裡有「一～日、一、二」，其中一、二各被教兩次，模型卻沒學過「後者覆蓋前者」，於是在候選間搖擺，吐出沒教過的值。

**對應證據**：

| 現象                       | 和解釋的關係                                       |
| -------------------------- | -------------------------------------------------- |
| R1 30/30 且集合外 0/30     | 訓練全是「單一 fact→問」，分佈內                   |
| R2 1/30 且集合外 **29/30** | 分佈外；「粉紅」不在候選集合＝uniform prior 吐新值 |
| R4/R6/CORR 集合外 30/30    | 同上                                               |

multiwrite 只教「多筆共存」（沒專門教覆蓋規則），結果：R2 1→12、CORR
2→9、集合外 29-30→0-1。

→
**部分證實使用者推測**：連「同 attribute 覆蓋（CORR）」都跟著改善，代表核心是「沒練過多筆狀態的讀取」，而不是需要一套獨立的覆蓋規則。這比「改 write 機制」省得多，也與 §16-17 的「累加式 write
→ 再訓練」一致。

**判定方式**（不改門檻）：正在跑的 iteration-2（facts-per-session
5）完成後，看 CORR 是否同步上升。若 CORR 明顯落後 R2，才需專門教覆蓋規則；若同步上升，使用者的「一律是沒練過」判斷完全成立。

## 19. iteration-2 訓練完成（facts 5 / 600 步）

從 multiwrite 300 步 adapter 繼續：`facts-per-session 5`、`steps 600`、
`lr 5e-5`（低以保持已學）、`sessions 5000 / batch 1 / max-len 128 / synthetic 0.5`、每 200 步 checkpoint。loss 降到 0.37，adapter 含
`mem_gate`。

**判定在跑**（同一 probe／種子 20261206），門檻不改：R1 ≥24/30、R4
≥12/30（iteration-1 是 7）、集合外下降。關鍵判別（§18）：CORR 是否跟 R2 同步上升——若是，使用者的「一律是沒練過」判斷成立；若 CORR 明顯落後，才需專門教覆蓋規則。

## 20. iteration-2 判定：未達門檻，但揭示「覆蓋 vs 共存」的取捨

同一 probe／種子 20261206，5-facts/600-step adapter：

| arm    | 基準  | iter-1 (3f/300) | iter-2 (5f/600)   |
| ------ | ----- | --------------- | ----------------- |
| R1     | 30/30 | 30/30           | 28/30             |
| R2     | 1/30  | 12/30           | 10/30             |
| R4     | 2/30  | 7/30            | **4/30（退步）**  |
| R6     | 3/30  | 4/30            | 5/30              |
| CORR   | 2/30  | 9/30            | **11/30（上升）** |
| 集合外 | 30/30 | 0-1/30          | 0-1/30            |

門檻：R1 28≥24 ✅、集合外下降 ✅、**R4 4<12
❌**。不降門檻、不無限迭代、不說修好。

**關鍵判別（回答使用者 §18 推測）**：CORR 上升（9→11）而 R2/R4 下降——「教後覆蓋」（使用者的「今天星期二蓋掉星期一」）與「多筆共存」是**兩種不同能力，在競爭同一個 state**。單一訓練目標無法同時最好兩者：

- 使用者推測「後者覆蓋前者規則缺失」——成立了一半：CORR 确实在進步；
- 但不是「一律沒練過」：多筆共存 (R2/R4) 反而被 5-facts 訓練擠壓。

所以更準確的結論：**state 容量有限，覆蓋能力與共存能力存在取捨**。這比「單一原因」更麻煩也更真實。下一步若要继续，需人為決定：(A) 回到 iter-1（3f/300）作為「多筆共存」較佳 checkpoint；(B) 分開訓練兩個 adapter（覆蓋型 vs 共存型），用 Canonical
State 路由；(C) 接受取捨，把 R4 上限如實記為已知限制，不再刷。不默默選。

核心分 0.00、改裝分 4.31 未變；三份報告進 manifest（28 critical）。

## 21. 能力空間、甜蜜點、與多特徵訓練資料（使用者洞察，2026-11-29）

### 21.1 修正我自己的過早結論

§20 說「覆蓋 vs 共存是架構容量取捨，無法同時最好」——**下結論太快**。我同時改了四個因素（facts
3→5、steps 300→600、lr 1e-4→5e-5、起點 gate→iter1），不能歸因。把三點畫成曲線：

| checkpoint      | 共存 (R2+R4 avg) | 覆蓋 (CORR) |
| --------------- | ---------------- | ----------- |
| baseline gate   | 1.5              | 2           |
| iter-1 (3f/300) | **9.5**          | 9           |
| iter-2 (5f/600) | 7.0              | **11**      |

**不是單調取捨**：iter-1 在兩維都比基準好，iter-2 是共存退、覆蓋升 → 是訓練劑量曲線有峰值（甜蜜點），不是兩能力必然衝突。單一因素掃描才能定位。

### 21.2 使用者的「複數能力特徵數據」直覺

使用者例子：「今天星期一，用戶不想上班，昨天放假。」——一條數據同時帶時間／情緒／新舊覆蓋（昨天→今天）。目前合成 session 每條只有單一關係（「X 的 attr 是 v」），所以 state 學的是槽位填充，不是關係結構。

查證：`data/core_corpus/sessions.jsonl`
40k 取樣，帶 ≥1 個此類信號的 turn 只有 1 條，≥2 個 0 條 →
**真實語料幾乎沒有多特徵句子**，甜蜜點必須靠合成資料，不是換語料。

### 21.3 假說與下一步

假說：多特徵訓練資料（一條 turn 同時教時間/情緒/覆蓋）可能讓共存與覆蓋一起上升，而非互相擠——因為 state 學的是「關係結構」而不是「一個 slot 一個 fact」。

下一步（不默默做）：先做**單因素掃描**（固定起點/步數/lr，只變facts-per-session 或只變多特徵比例），找甜蜜點；再判斷是否需要多特徵 generator。核心分/改裝分不變。

## 22. 甜蜜點掃描設計（跑前登記，2026-11-29）

使用者指出單點測繪不可靠，要求用不同組合畫曲面。為避免重蹈 §20「同時改四因素」的錯，掃描固定：起點=gate
adapter、steps=200、sessions=3000、batch=1、max-len=96、lr=1e-4、synthetic-ratio=0.5、device=cpu。

只掃兩因素（2×4=8 格）：

- `facts-per-session` ∈ {2, 3, 4, 5}
- `packed` ∈ {False, True}
  - False = 現行：k 個分開的 teach turn
  - True = 使用者的「一條數據帶複數特徵」：k 筆塞進**一條** teach
    turn（逗號/分號連接），仍逐題問，讓同一 probe 可量

每格 train 完立刻用
`probe_state_accumulation.py`（種子 20261206）量R1/R2/R4/R6/CORR/集合外。甜蜜點定義（跑前訂）：**balanced
= min(共存, 覆蓋)** 最大者，其中 共存 = (R2+R4)/2、覆蓋 =
CORR；平手取 facts 小者。不因看到數字改定義、不補跑額外格。

8 格在 200 步下每格約 5–10 分鐘，背景跑。

## 23. 文獻對應（2026-11-30，webfetch 查證）

查了 RMT / MEMORYLLM / MemoryAgentBench / LRT / Always-On Agents，逐項對應見
`RESEARCH_LITERATURE_MAP_2026-11-30.md`。兩個過早結論修正：

1. **E1c「candidate_worth_training:
   false」錯了**：LRT 論文示範 recurrence 需專門訓練（interleaved parallel
   training,
   +0.3% 參數）才有能力。所以 LRT 不重訓 0/30 的正確解讀是「需訓練」，不是「不值得」。
2. **§20「覆蓋 vs 共存是架構取捨」錯了**：§21 三點曲線顯示 iter-1 兩維皆升，是甜蜜點不是必然取捨。

明確找不到的：跨架構 state 無損遷移（文献都在同架構內）、主觀意識、本地 0.6B+32×1024 的甜蜜點具體值（须自己掃）。不冒充有參考。

甜蜜點 8 格掃描（facts 2-5 × packed False/True）背景跑中，跑前定義
`balanced=min(共存,覆蓋)`，不看到數字改定義。

## 24. 甜蜜點 8 格掃描結果（2026-11-30，跑前定義不改）

`scripts/sweep_sweet_spot.py`：固定 gate-init/200 steps/lr1e-4/sessions3000/
batch1/max-len96，只掃 facts{2,3,4,5} ×
packed{False,True}。每格 train→同 probe（種子 20261206）。跑前甜蜜點定義
`balanced = min((R2+R4)/2, CORR)`、平手取少 facts。

| cell          | R1  | R2     | R4  | CORR | coexist  | balanced | 集合外 R4 |
| ------------- | --- | ------ | --- | ---- | -------- | -------- | --------- |
| f2_sep        | 29  | **28** | 6   | 2    | **17.0** | 2        | 1/30      |
| f3_sep        | 30  | 5      | 5   | 3    | 5.0      | 3        | 0/30      |
| f4_sep        | 30  | 7      | 5   | 7    | 6.0      | 6.0      | 0/30      |
| f5_sep        | 29  | 6      | 2   | 7    | 4.0      | 4.0      | 9/30      |
| f2_packed     | 30  | 16     | 3   | 5    | 9.5      | 5        | 12/30     |
| **f3_packed** | 30  | 12     | 6   | 7    | 9.0      | **7**    | 1/30      |
| f4_packed     | 30  | 10     | 6   | 6    | 8.0      | 6        | 0/30      |
| f5_packed     | 30  | 6      | 8   | 4    | 7.0      | 4        | 7/30      |

**甜蜜點（跑前定義）= f3_packed（balanced 7）**，接受。

誠實補充：

- `balanced=min` 偏愛平衡，掩蓋 f2_sep 的共存優勢（R2 28 全表最高）；它只是 CORR
  2 被 min 懲罰。所以「覆蓋 vs 共存」是不同能力再次確認。
- 使用者的 packed（一條數據帶複數特徵）**部分成立**：f3_packed 平衡最佳，但 f2_packed 集合外 12/30（腐化回來）——不是全面更好。
- 全部 cell 的 R4 最高只有 8/30（f5_packed），仍遠低於原門檻 12/30；所以甜蜜點是「相對最佳」不是「已解決多筆共存」。

核心分 0.00、改裝分 4.31 不變。不因看到数字改甜蜜點定義。

## 25. 一日 smoke 公平性修正（2026-11-30）

用 sweet adapter 重跑一日 12 天，初版得到 A 完整歷史 3/36、B state
8/36（看起來 B 贏）。但查 code 發現**公平性缺陷**：A 組把長 history 塞進 RMT
forward，adapter 的 write-memory 會對長 prompt 反應 →
A 被自己干擾，3/36 不可信（舊 gate 版 A 是 13/36，同模型不該差這麼多）。

修正：`answer_plain()` 用
`peft.disable_adapter()` + 直接 input_ids（裸語言路徑，無 mem），讓 A 真的是「完整上下文语言模型」對照。公平版重跑中。初版
`duty_day_sweet.json` 降為不公平快照，不作結論。

這與先前 E1c/GPT 抓到的 probe bug 同類：**先修量測，再讀數字**。

### 25.1 公平版一日結果：B 仍遠輸 A

`duty_day_sweet_fair.json`（A 改裸語言路徑）：

| 機制                          | 正確      | 延遲  | 序列  |
| ----------------------------- | --------- | ----- | ----- |
| A 完整歷史（裸 Qwen）         | **34/36** | 8.99s | 125.2 |
| B 持久 state（sweet adapter） | **8/36**  | 1.27s | 76.6  |

`correctness_non_catastrophic: false`（門檻 B ≥ A−12 = 22，B=8 未過）。

初版 B=8/A=3 是 A 組被 RMT
write-memory 干擾的假象；公平對照後 A=34（合理），B=8（22%）——真實結論：**換 sweet
adapter 只把 B 從 3 提升到 8，持久 state 在職務場景仍遠輸完整歷史**。瓶頸不是 adapter 版本，是 state 多事件累積/讀取機制（與 state_accumulation
R2/R4 腐化同一根因）。

七日測試維持不跑（一日都沒過）。登錄簿 current 已更新。

## 26. probe 名稱與實測偏差修正（2026-11-30）

查證 `probe_duty_day.py::make_day` 的 quiz：`{who}的{attr}是什麼？` —是 **fact
recall**，不是職務連續性。檔名/探針名「duty_day」容易讓人誤以為測了「Angela 維持職務」，其實只測了「多事件（含更正/idle）後的事實回想」。已在 probe
docstring、登錄簿 title/current/done_when 明確標註：

- 不可把 8/36 或任何 duty_day 數字當成職務連續性證據
- 真正的職務連續性（身份/承諾/權限/無指令活動）是另一個未做任務
- 接下來的 `train_multievent_state` 針對的是 fact recall 根因，如實命名

這是「量測與名稱不符」的又一例（同 E1 假陽性/E2 假綠燈/LRT probe bug）。

## 27. 三臂量測判讀規則（跑前登記，2026-11-30）

multievent 訓練完成（loss 25.6→2.2），用三臂 probe 量（同種子 20261205）：

| 臂                         | 路徑                                     | 回答的問題             |
| -------------------------- | ---------------------------------------- | ---------------------- |
| A_history                  | 裸語言（disable_adapter）                | 完整上下文能答多少     |
| **A2_same_lora_state_off** | 同 LoRA/write-memory，只把 read_mem 歸零 | state 讀取本身加了什麼 |
| B_state                    | 完整 RMT state 路徑                      | 持久 state 能答多少    |

跑前判讀規則（看到數字不改）：

- 訓練門檻：B ≥20/36、A ≥30/36（fact recall scope，不是職務）
- **state 真正有貢獻的必要條件：B > A2**（同 LoRA 下，關掉 state 讀取會變差）
- 若 B ≈ A2 → B 的分數來自 LoRA/語言先驗，不是 state → 不算 state 機制成功
- 若 B < A2 → state 讀取反而有害

A2 是 GPT 第三輪要求的公平對照，補上後才第一次能回答「state 讀寫本身是否真的有功能價值」，而不只是 A/B 不同 LoRA 的混淆。

## 28. 三臂裁決（2026-11-30，跑前規則不改）

`duty_multievent_threearm.json`（multievent adapter，同種子）：

| 臂                        | 正確     | 延遲  | 序列  |
| ------------------------- | -------- | ----- | ----- |
| A 裸語言完整歷史          | 34/36    | 9.1s  | 125.2 |
| A2 同 LoRA、read_mem 歸零 | **0/36** | 20.6s | 189.2 |
| B 完整 RMT state          | 9/36     | 1.5s  | 76.6  |

跑前判讀：

- **B(9) > A2(0) ✅**
  — 關掉 state 讀取答案完全消失，證明答案确实来自 state、不是 LoRA 語言先驗。這是比先前 8/36 更可靠的 state 必要性證據（有同 LoRA 對照，不是 A/B 不同 LoRA 的混淆）。
- **B 9/36 < 20/36 ❌** — 多事件回想正確認仍只有 25%，未達訓練門檻。
- multievent 訓練只把 B 從 8→9，改善有限。

結論：**state 機制必要性成立，但能力不足**。不是「state 沒用」，也不是「state 夠了」——是「答案全靠 state，但 state 只記得 25%」。七日維持不跑。ABCD 仍為 fact
recall scope，不是職務連續性（見 §26）。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 29. 根因定位：不是容量、不是覆蓋，是 representation 重疊（2026-11-30）

整理三個獨立證據：

1. `write_dynamics`：cos(s1,s2)=0.90、**不是覆蓋**（累加式，新增幅度小）
2. `state_accumulation`/`multiwrite`：R1=30、R2=12、R4=7（每多一筆就掉；再多訓練 8→9 反而降）
3. `duty_multievent_threearm`：A2=0、B=9（state 必要性 confirmed，但只 25%）

→ 瓶頸既不是「容量不足」也不是「新寫入洗掉舊的」。新診斷
`probe_slot_utilization.py`（12 題 smoke）：

| 量                  | 值       | 含義                                        |
| ------------------- | -------- | ------------------------------------------- |
| slot 利用率         | **1.0**  | 32 slot 全用了 → 不是容量沒用滿             |
| 跨 fact slot cosine | **0.78** | 不同 fact 寫進去的向量高度重疊 → **分不開** |

**根因**：write 把不同 fact 往同一方向推（representation 重疊），讀取端無法區分 → 多筆回想只有 25%。這對應 §16 的 cos
0.90（新增幅度小、無選擇性）。

**正確的下一步**（不是加 training、不是加 slot）：讓不同 fact 寫到不同子空間——寫入表徵多樣性。可驗證方式：寫入後量跨 fact
cosine 是否下降（0.78→更低），再量 R4 是否上升。兩者同時才算修好。30 題確認中；不改門檻、不跳七日。

文獻對應：RMT/MEMORYLLM 的「模型學會控制 memory 操作」——我們只學了寫的內容，沒學到「寫到哪裡」。這是 RMT 門控之後的下一個缺口。

## 30. 對準根因的修法：write 表徵去相關（2026-11-30，跑前登記）

根因（§29）：slot 全用（1.0）但跨 fact cosine 0.77 → representation 重疊。
`train_diverse_write.py`：不改模型結構，只在 CE 上加 write-direction 去相關懲罰（同 session 內不同 teaching
turn 的 state delta 之間 cosine 懲罰），從 sweet
adapter 繼續訓練 400 步、diversity-weight 0.1。

跑前雙向門檻（兩項同時才算修好）：

1. `probe_slot_utilization.py`（同種子 20261214）cross-fact cosine **<0.5**
   （從 0.77 下降 → representation 真的分開）
2. `probe_state_accumulation.py`（同種子 20261206）R4
   **≥12/30**（從 6 上升 → 多筆回想真的改善）

只有其中一項達標不算：cosine 降但 R4 不升＝分開了但讀不到；R4 升但 cosine 不降＝靠別的機制，不是本次修法。任一失敗如實記，不改門檻、不跳七日。

## 31. write 去相關修法失敗 + 量測目標不一致的洞察（2026-11-30）

`train_diverse_write.py` 400 步完成（training div -0.25→-0.57），但獨立 probe：

| 量                      | 前   | 後        | 門檻    |
| ----------------------- | ---- | --------- | ------- |
| cross-fact state cosine | 0.77 | **0.769** | <0.5 ❌ |
| R4                      | 6/30 | **3/30**  | ≥12 ❌  |
| R4 集合外               | —    | 12/30     | 下降 ❌ |

**兩項全不過** → 修法失敗，不延長、不調門檻。

**技術洞察（量測目標不一致）**：

- training penalty 量的是 **write direction**（`state-prev`，增量）的 cosine
- probe 量的是 **state 絕對位置** 的 cosine
- 兩者不同：增量被去相關了（div 降），但 state 是累加的，正交增量都加到同一 anchor
  → 絕對位置仍重疊（0.769）。

→
Optimization 了錯誤目標。更深的含義：**累加式 write 天然把 state 擠在一起，去相關增量不夠**；要讓不同 fact 真正分開，需要 addressing（每個 fact 寫到獨立子空間），不是只讓增量方向不同。這與 Always-On/LRT 的「寫到哪裡」缺口一致，也與 §29 的 representation 重疊根因吻合。

下一步若繼續，须改的是 write
addressing（寫入定址），不是再去相關增量。但這是新的機制方向，需人為決定，不默默開。分數不變：core
0.00 / adapted 4.94 / system 6.41。

## 32. 撤回 §29-31 的「representation 重疊」根因（freebuff 查證）

freebuff 指出 `probe_slot_utilization`
存的是**整體 state**（`state[0]`），叫它 "cross-fact slot
cosine" 是誤名——遞推 state 天然相似，0.77 量的是累積漂移，不是重疊。我查證屬實，重寫量測
`probe_slot_separability.json` （30 題、同種子 20261214）：

| 量                     | 值         | 正確解讀                              |
| ---------------------- | ---------- | ------------------------------------- |
| absolute_state_cosine  | 0.9533     | 累積漂移，天然高，**不是重疊證據**    |
| write_increment_cosine | **-0.257** | 不同 write 增量**已負相關（已分開）** |
| per_slot_norm_cv       | 0.117      | slot 使用均勻                         |

→
**§29 的「representation 重疊」根因結論撤回**。write 增量其實已經正交，去相關訓練（§30-31，optimization 增量）注定無效——因為增量本來就夠分開。

**R4 低的真正原因仍未定位**，但现在可以排除：不是容量（util
1.0）、不是 write 覆蓋（cos 累加）、不是 write 重疊（增量 -0.257）、不是 training 量（加了反降）。剩下最可能：**讀取端無法從 state 選出對應 fact**——與pantry
§80-84 的 `H1-read-ignores-query` / `C3-query-missing`
同類；以及 freebuff 指出的架構限制：共享 `mem_write` 無 per-slot 尋址槓桿。

這又是同一類錯誤（E1 只量 prompt token、LRT
probe 沒帶 latent、A 組被 write-memory 污染、這次把漂移當重疊）——**先修量測，再談根因**。分數不變：core
0.00 / adapted 4.94 / system 6.41。

## 33. oracle 定址診斷（2026-11-30）— 第一版作廢，公平版在跑

想用 oracle 一刀切開 read 瓶頸 vs write 瓶頸。第一版把 write
**增量**當 state 餵回去 →
0/12，但這不公平：delta 的尺度/分布和正常累積 state 完全不同，模型本來就讀不了，不能據此說「不是 read 瓶頸」。第一版作廢。

公平版：用**寫完目標 fact 當下的完整 state**（state_at_write，同分布）去問該 fact——等於完美時序定址。判讀（跑前）：

- state_at_write > final → 後續寫入稀釋早期 fact → 累加保存瓶頸
- state_at_write ≈ final → 寫入當下就沒存好 → write/encode 瓶頸

30 題在跑，不先看數字改判讀。這又是同一類紀律（先修量測再下結論）。

## 34. oracle 定址診斷結果（2026-11-30）

- 公平版 30 題：`timeout 900` 超時（exit=124），無結果，作廢（3 臂 × 4 facts ×
  40 token 在 CPU 太慢）。
- 縮小版 12 題（max-gen 24）：
  - full state = **1/12**
  - oracle_state_at_write（寫入當下完整 state）= **0/12**
  - wrong_state = 0/12
  - `temporal_addressing_helps: false`

**判讀（跑前規則）**：oracle 不優於 final
→ 不是「後續寫入稀釋早期 fact」，而是**寫入當下就沒把 fact 存成可讀形式**。但 full=1/12 與先前 duty_day 的 3/12／9/36 差异大（gen 長度 24
vs 32、target 選法不同），樣本也小，所以只記方向指向 write，不當作精確結論。

與 §32 合看：write 增量已正交（-0.257）、slot 全用、state 必要性 confirmed，但 oracle 寫入當下也讀不出 → 瓶頸在
**write 的 representation 是否可被 read
head 解碼**，不是增量重疊、不是容量、不是累加稀釋。
