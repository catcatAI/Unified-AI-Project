<!--
  FILE_PATH: docs/06-project-management/plans/DEMO_CORE_CHAT_PLAN.md
  FILE_TYPE: planning
  PURPOSE: 對話應用＋核心模型的 demo 策略：軌道、誠實邊界、階段、驗收門
  VERSION: 7.5.0-dev
  STATUS: parked
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 對話應用＋核心模型的 Demo 計畫

> **2026-12-10 裁決：不做 demo，先繼續研究。** 使用者指出本計畫只證明「可以誠實地展示」，
> 沒有回答「為什麼要展示」；沒有觀眾、沒有要改變的決定時，demo 不該實作。
> 本文件保留為決策紀錄；只有在出現明確目的（產品使用者／對外溝通／研究裁決）時才重啟，
> 且必須先回答「給誰看、要改變什麼」。以下內容是重啟時的選項，不是待辦。

> 這份計畫只回答一件事：**在目前的能力現況下，可以做哪一種 demo，而且不靠誤導。**
> 它不重新定義智能、不動門檻、不新增評測題。所有數字都要能被腳本重新產生。

## 0. 先講硬事實（demo 的邊界由此決定）

| 事實 | 數字 | 來源 |
| --- | --- | --- |
| 核心分（只認核心產生且正確） | **0.00 / 10** | `docs/06-project-management/intelligence_report.json` |
| 改裝模型分（Qwen + RMT + LoRA，sibling，不是核心） | **4.94 / 10**（facts 73.3%、math 45%、tools 30%） | 同上 `adapted_model_score` |
| 系統分（含表層：模板／查表／路由／檢索） | **6.41 / 10** | 同上 `system_score` |
| 核心在正式凍結題的表現 | 0/65，全空（sweet adapter 後 32/65 有非空答案，但仍不走官方 `backend+passed` 路徑） | `CORE_SCORE_DECISION_2026-11-29.md` §4、`open_research_tasks.json` `core-score-still-zero` |
| 學習因果（凍結協議） | L2 狀態被用：pass（in-session base precise 15/15）；L3 持續回想：fail（weights-only 0/15）；L5 權重因果：INVALID；L5 記錄層因果：pass；distractor／control 洩漏 15/15；多事實組合全為 echo | `LEARNING_CAUSAL_DIAGNOSIS_RESULTS.md` §10 |
| 對話中的核心 state 管路 | 已存在但預設關閉（`ANGELA_STATEFUL_CORE=1`），且 tokenizer 是 hash-bucket 佔位，state 內容無意義 | `apps/backend/src/ai/core/stateful_runtime.py` |
| 本機 demo 資產 | `data/models/qwen3-0.6b` 存在；`data/artifacts/` 目錄不存在（本機沒有任何 QwenRMT adapter） | 實際盤點（2026-12-10） |

一句話：**現在能做「對話應用」的 demo，也能做「核心診斷」的 demo；不能做「核心模型在對話中智能地回答」的 demo。**
任何把第三種說成第一或第二種的展示，都違反本專案的量測定義。

## 1. 決策（建議）

**建議：A＋B 兩幕 demo，不把核心接成預設回答引擎。**

- **第一幕（產品）**：對話應用照常回答，每一個答案都帶來源標籤（deterministic／template／retrieval／memory／llm）。
- **第二幕（核心診斷）**：同一批事實，用核心的凍結協議重播（cold／in-session／checkpoint／weights-only／record ablate／record restore），並同時顯示 distractor／control 洩漏與多事實 echo。
- **結尾**：一張三類分數卡（core 0.00／adapted 4.94／system 6.41），加上「要讓核心分動需要什麼」（規模化訓練或蒸餾，見 `CORE_MODEL_SYNTHESIS_2026-11-27.md` §5）。

這樣做的理由：

1. 對話應用**真的有東西可看**，而且不需要假裝核心在回答。
2. 核心**真的有因果結果可看**（state 被用、權重層沒有、記錄層有），負結果也是結果。
3. 觀眾會得到一個正確的印象：這是一個**可量測的系統**，不是又一個「SNN 大腦＋LLM 嘴巴」的展示。
4. 它不製造「demo 先過、能力後補」的壓力，因為 demo 本身就是量測的重播。

## 2. 軌道（可單選，也可組合）

| 軌道 | 內容 | 觀眾 | 可宣稱 | 不可宣稱 | 依賴 | 粗估 |
| --- | --- | --- | --- | --- | --- | --- |
| **A 產品對話** | 真實 chat pipeline：記憶、情緒、任務、路由、來源標籤 | 一般使用者 | 系統能做的事（依 `STATUS_MATRIX` 的狀態） | 智能、核心能力 | 無（現在就能跑） | 1–2 天（腳本＋字幕） |
| **B 核心診斷** | `QwenRMTStep` 凍結協議 A–F 臂＋消融＋洩漏題 | 技術／研究 | 已被凍結協議證明的因果（L2、L5 記錄層） | 智能、L3、L4 參數泛化 | QwenRMT adapter（本機缺）、CPU 推論 | 2–3 天 |
| **C 窄核心記憶** | 把 state 記憶接進 chat 的「我記得你教過的事」面板，並內建 distractor 失敗示範 | 一般使用者＋技術 | 記錄層回想、state 有被使用 | 核心智能、多事實共存 | B 的 adapter＋chat UI 面板 | 3–5 天 |
| **D 研究看板** | 把 `neural_learning_causal_protocol.json` 畫成 A–F 對照圖 | 研究 | 與 B 相同 | 與 B 相同 | 無（報告已存在） | 1 天 |
| **E 延後** | 先關閉 `open_research_tasks.json` 的 8 條任務，再 demo | — | — | — | 研究進度 | 數週 |

「核心在對話中回答」這一軌**不在表內**，因為它目前的完成條件是訓練，不是展示：
核心對正式題 0/65，且現有的 32/65 非空答案不經官方計分路徑。把它放進 demo 只會得到空答案或誤導。

## 3. 推薦腳本（A＋B，約 8–10 分鐘）

### 第一幕：對話應用（A）

1. 開場：問一個數學題 → 確定性計算（標 `deterministic`）。
2. 問一個事實題 → 知識層（標 `knowledge`／`retrieval`）。
3. 教一件關於使用者的事，過幾輪再問 → 對話記憶（標 `memory`）。
4. 說一句情緒相關的話 → 情緒層回應（標 `template`／`composed`，照實標）。
5. 每一個回覆旁顯示來源徽章；結尾顯示 `census` 的來源分布（deterministic 469／template 352／neural 246／retrieval 23）。

**第一幕唯一的一句話**：「這些是系統的能力；其中有多少由核心產生，第二幕給你看。」

### 第二幕：核心診斷（B）

用同一組事實（3 個事實 × 5 seeds，或 demo 版 3 個事實 × 3 seeds）跑：

1. **Cold**：新 state，問 → 應為 0。
2. **In-session**：教 3 個事實，問 base／paraphrase／form-change → 顯示命中。
3. **Full checkpoint**：存檔→重載→問 → 命中，但顯示 distractor／control **洩漏**。
4. **Weights-only**：只留權重，丟掉記錄 → base 應為 0。
5. **Record ablate／restore**：3 → 0 → 3（記錄層因果）。
6. **多事實組合**：問「A 和 B 各是什麼？」→ 顯示 `echo`（照實說未成立）。
7. **Chat state 管路（可選）**：開 `ANGELA_STATEFUL_CORE=1`，走兩回合，顯示 `ticks`／`state_version`／`dt_s` 與「回覆仍來自表層，未歸給核心」。

**第二幕唯一的一句話**：「state 在這一輪被使用了；權重層沒有；這不是智能。」

### 結尾：分數卡

| 類別 | 分數 | 及格線 | 意義 |
| --- | --- | --- | --- |
| 核心 | 0.00 / 10 | 六維度外部錨定（MMLU/GSM8K/PAWS/LoCoMo/FOLIO/BFCL） | 核心模型尚未產生可計分的答案 |
| 改裝模型 | 4.94 / 10 | 同上（sibling 口徑） | 預訓練模型＋LoRA/RMT 的可量測能力 |
| 系統 | 6.41 / 10 | 同上 | 含表層的完整對話系統 |

最後一頁寫「什麼會讓核心分動」：10⁸–10⁹ token 級多輪語料＋可重跑的 train→save→ablation 管線，或從 LLM 蒸餾；不是再換一個 demo。

## 4. 誠實邊界（每次 demo 都要遵守）

**可以說**：

- 「對話應用今天是可用的，來源可追溯。」
- 「核心的 state 在 in-session 回想中被使用（L2）；權重層沒有（L3 fail）。」
- 「記錄層對措辭穩健，但沒有選擇性：distractor／control 會洩漏。」
- 「核心分 0.00，改裝分 4.94，系統分 6.41，三者是不同的量尺。」

**不可以說**：

- 「核心在回答這些對話。」（表層回答不得歸給核心）
- 「演示了持續學習／L3／L4。」（未成立）
- 「改裝模型分就是核心分。」（sibling，紅線）
- 「20/20 或 15/15 表示在該基準上達到 XX%。」（協定等價性：內部的「同題型、自己出題」只是可比性下限）

每一幕的開頭與結尾都要有 `核心 0.00 / adapted 4.94 / system 6.41` 這三個數字；只有其中一個數字會被說成「提升」，其餘兩個不動。

## 5. 階段與工作量

### P0 — 邊界裁決（0.5 天，需要使用者決定）

- 選軌道（A／A+B／C／D／E）。
- 若選 B/C：批准從 HF `Lin023/angela-qwen-rmt` 取得 `adapter_sweet.pt`（或決定重訓）。
- 寫下這次 demo 的「可宣稱／不可宣稱」清單（沿用 §4）。

**完成條件**：一頁決策記錄，包含軌道、聽眾、是否下載資產。

### P1 — Demo harness（1–2 天）

新增 `scripts/demo_core_chat.py`（唯讀；不改生產路徑）：

- `--track a|b|c|d`、`--out <json>`、`--markdown <md>`、`--check`。
- 第一幕：在行程內呼叫 chat pipeline（與 `chat_routes` 相同的入口），記錄每一回合的 `reply`、`source`、`layer`。
- 第二幕：載入 `QwenRMTStep`，跑凍結協議的 A–F 臂；每題記錄 `arm`、`question`、`answer`、`precise`、`leak`。
- 結尾：讀 `intelligence_report.json`，若三類分數與 harness 現算不一致，**失敗**（不得手動更新）。

**完成條件**：`--check` 在乾淨 checkout 上 exit 0；輸出中的每個數字都由程式產生。

### P2 — 資產（0.5–1 天，視 P0 決定）

- 取得 QwenRMT adapter（HF 下載或重訓），驗 `sha256`，寫進 `gen_artifact_manifest.py` 的清單（若採用）。
- 確認 `data/models/qwen3-0.6b` 的 base 與 adapter 相容；不相容就停止，不用別的模型頂替。

**完成條件**：`QwenRMTStep(adapter, base)` 能初始化，`weights_hash()` 穩定，兩次載入一致。

### P3 — 展示層（可選，2–3 天）

- Web dashboard 或桌面端加一個「Demo」頁：左邊對話、右邊來源徽章與核心 arms。
- 只讀取 P1 的 JSON；不在前端重算分數。
- 不出現任何未標籤的答案。

**完成條件**：前端只渲染 JSON；截圖中的每個數字都能在 JSON 找到。

### P4 — 凍結與回歸（0.5 天）

- 把這次 demo 的預期摘要寫入 `data/intelligence_reports/demo_core_chat_expected.json`（含分數、arm 命中數、洩漏數）。
- `--check` 比對；不一致就紅，並印出第一個不同的欄位。
- 在 CHANGELOG 記一筆（Internal/Unreleased）。

**完成條件**：`scripts/demo_core_chat.py --track b --check` 可重跑，結果一致。

## 6. 驗收門（全部要過）

| 門 | 條件 | 為何 |
| --- | --- | --- |
| G1 數字可重算 | demo 中的每個數字都由腳本產生，無手打 | 防止「寫得比量得好」 |
| G2 來源標籤 | 每個答案有 `source`；`core` 只給 `is_core_backend()` 且 `passed` 的答案 | 防止表層冒充核心 |
| G3 消融完整 | real／zero／random 同題；缺一臂即失敗 | 契約 R4：沒有 ablation 就沒有宣稱 |
| G4 失敗要顯示 | distractor／control 洩漏、多事實 echo 必須出現在輸出 | 防止只挑成功題 |
| G5 門檻不動 | demo 前後 `report_intelligence.py --from-cache` 分數不變；不改評測題與及格線 | 防止 demo 驅動的調參 |
| G6 缺資產即停 | adapter／base 缺失時明確報「不可跑」，不得用替代模型 | 防止冒充 |

## 7. 與現有機制的關係

- `apps/backend/src/ai/core/stateful_runtime.py`：對話中的 state 管路（預設關閉、hash-bucket tokenizer）。本計畫只用它做「state 有被保存／載入」的展示，不把它說成智能。
- `apps/backend/src/ai/core/qwen_rmt_step.py`：核心的 `CoreStep` 實作；demo 直接用它，不另寫模型。
- `apps/backend/src/ai/meta/intelligence.py`＋`scripts/report_intelligence.py`：三類分數的唯一來源；demo 讀它，不改它。
- `scripts/open_research_tasks.json`：`core-score-still-zero`、`multi-fact-coexistence-r4`、`duty-week-continuity` 等任務仍是 demo 的「未完成」清單；demo 不得把它們標成完成。
- `docs/06-project-management/AI_AL_SINGLE_CORE_CONTRACT.md`：單一權重、單一 state、狀態不進 context、沒有 ablation 就沒有宣稱。

## 8. 風險與對策

| 風險 | 為什麼會發生 | 對策 |
| --- | --- | --- |
| Demo 驅動開發 | 為了畫面好看去調模板／挑題 | G1/G5；demo 只重播凍結協議，不新增題目 |
| 觀眾誤讀 | 對話介面天生暗示「模型在回答」 | 每幕前後的三個分數＋來源徽章＋一句「這不顯示什麼」 |
| 核心 arm 全空，畫面難看 | 核心真的還不能回答 | 把「空」和「洩漏」當成結果展示；第二幕的價值是診斷，不是能力 |
| 資產缺失／硬體不穩 | `data/artifacts` 空；XPU 曾 DEVICE_LOST | P2 先驗資產；demo 預設 CPU，必要時預錄 |
| 分數口徑被混用 | 三個分數放在同一張卡上 | 每張卡都寫「這是什麼／不是什麼」，adapted 標 sibling |

## 9. 待裁決（P0）

1. **軌道**：A（產品）／A+B（建議）／C（窄核心記憶）／D（研究看板）／E（延後）。
2. **資產**：是否批准從 HF 取得 QwenRMT adapter，還是先重訓？
3. **展示形式**：終端 transcript＋Markdown、Jupyter、或 dashboard 頁面？
4. **聽眾**：一般使用者、技術審查、或投資／合作方？（決定第一幕與第二幕的比例）

裁決後才進 P1；在那之前不動任何程式碼。
