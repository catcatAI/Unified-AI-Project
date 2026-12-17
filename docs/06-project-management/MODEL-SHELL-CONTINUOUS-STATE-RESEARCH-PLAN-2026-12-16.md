<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md
  FILE_TYPE: research plan / proposal
  PURPOSE: define the research direction for a model-facing shell, solvable compressed state representations, latent state and a continuous-state runtime
  VERSION: 7.5.0-dev
  STATUS: proposal; NOT IMPLEMENTED, NOT VERIFIED
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
  AUDIENCE: developers, agents, researchers
-->

# 模型殼層、可解壓縮狀態與持續 Runtime 研究計畫（2026-12-16）

> **RESEARCH PLAN / PROPOSAL — NOT IMPLEMENTED / NOT VERIFIED**
>
> 本文件只定義研究方向、術語、假說、實驗設計、驗收條件與停止條件。
> 這一輪**沒有**修改程式、沒有載入模型、沒有訓練、沒有重跑歷史實驗、沒有碰硬體。
> 文件中的數字都來自既有報告；每個數字都保留它的條件與限制，不放大成一般能力。
>
> 標記方式：
> - **[事實]**：已有文件或程式可以直接核對。
> - **[假說]**：可被實驗否證，但尚未證明。
> - **[提案]**：本計畫建議的做法，尚未實作。
> - **[未證明]**：目前沒有足夠證據，不得當成結論。

---

## 0. 證據分級（本文件沿用 repo 的證據文化）

| 等級 | 名稱 | 可以支持什麼 | 不能支持什麼 |
| --- | --- | --- | --- |
| **E1** | 真實模型實驗直接證明 | 在該模型、資料、prompt、seed、樣本量與指標下的直接結果 | 不能自動推廣到其他模型、其他表示或其他任務 |
| **E2** | 程式測試證明 | 契約、型別、拒絕路徑、序列化、鎖、版本檢查等程式行為 | 不能當成模型語義或能力證據 |
| **E3** | 設計／推論 | 架構提案、文獻對照、責任邊界、可證偽的設計理由 | 不能寫成已觀察到的因果 |
| **E4** | 未證明／待驗證 | 明確的未知、待查或尚無實驗 | 不能被別層的結果替代 |

**一條規則**：E2 的「測試通過」不是 E1 的「模型會」。E1 的「輸出分布改變」也不是「記憶值可被可靠辨識」。

---

## A. 研究動機、核心命題、可反駁假說、非目標

### A.1 研究動機

**[事實]** 本專案已經有多條「狀態」路徑，但它們回答的問題不同：

- `CoreState` 是可持久化、帶 `weights_hash`／`schema_version`／`state_version`／`ticks` 的狀態容器；`ChatCoreRuntime` 每回合推進一次，且是 opt-in、預設關閉（`ANGELA_STATEFUL_CORE=1`）。見 [AI_AL_SINGLE_CORE_CONTRACT.md](AI_AL_SINGLE_CORE_CONTRACT.md)。
- RMT 把記憶展開成固定的 slot state；容器審計量到 state tensor 是 `[1, 128, 1024]` FP32，共 512 KiB，另有 `slot_keys` 16 KiB。見 [RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)。
- RMT 的讀出、版本、槽位與生成路徑有一長串實驗與負結果；目前沒有任何可用結果能宣稱「可靠記憶」。見 [RMT_FACTOR_TABLE_2026-12-13_v2.md](RMT_FACTOR_TABLE_2026-12-13_v2.md) 與 [RMT_DIAGNOSTIC_REPORT_2026-12-13.md](RMT_DIAGNOSTIC_REPORT_2026-12-13.md)。
- LRT 這條「重用 hidden state、不展開 memory token」的歷史路線，未訓練時 `0/30`，最小訓練版也失敗；文件同時指出 LRT 論文需要 interleaved parallel training。見 [RESEARCH_LITERATURE_MAP_2026-11-30.md](RESEARCH_LITERATURE_MAP_2026-11-30.md) 與 [DUTY_LIFE_PLAN_2026-11-29.md](DUTY_LIFE_PLAN_2026-11-29.md)。
- 跨模型狀態容器已區分 Universal State 與 Native State，但功能連續性與行為連續性尚未測試。見 [CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md](CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md)。

**[假說]** 這些路徑的共同瓶頸，不只在模型或記憶容量，而在**模型殼層（Model Shell）**：模型最先接觸持續狀態的介面。若殼層只把狀態當成普通文本、只提供 MCP 文字工具，或只在 prompt 裡塞摘要，那麼即使後面有 latent tensor、adapter 或 state store，模型也可能從未在原生運算中接觸它。

### A.2 核心命題

**[假說，非已證實因果]**

> **核心命題 H-SHELL**：模型殼層如何呈現、載入、解碼與更新狀態，會直接影響狀態能否真正參與模型運算。因此狀態表示、殼層與模型 Runtime 必須共同設計；不能先把殼層做成普通文本工具，再期待它自然支援 Latent State。

這個命題是可反駁的：如果在相同模型、相同任務、相同資訊量與相同 token/byte budget 下，純文本摘要與 latent/native 注入的 task utility 沒有差異，且 latent 注入沒有可辨識的資訊優勢，那麼「殼層設計是關鍵」在這條任務上就不成立。

### A.3 可反駁假說

| ID | 假說 | 虛無假說 H0 | 主要否證條件 |
| --- | --- | --- | --- |
| **H1 Bootstrap** | 殼層在首回合前 bootstrap 必要狀態，比「等模型自己發起檢索」有更高的 task utility 或更少回合 | 兩者無差異 | 在預算匹配下 bootstrap ≤ model-initiated；或 bootstrap 增加 stale／未授權狀態的錯誤 |
| **H2 Representation** | 在相同可驗證資訊量與 token/byte budget 下，native／continuous 注入的 information identifiability 高於 text summary 或 schema | 三者無差異 | text ≥ latent；或 latent 根本無法注入，只能模擬 |
| **H3 Decoder necessity** | 未經訓練的任意 latent vector 不可被模型穩定解碼；需要經訓練的 decoder／adapter 或架構支援 | 任意向量可不經 decoder 被解碼 | 凍結的任意向量在沒有 decoder 下仍顯著高於 chance，且 ablations 成立 |
| **H4 Continuity** | read→compute→update→persist→restore 的 state 比 append-only summary 更能保留 task-relevant information | 兩者無差異 | restore 後任務表現掉到 baseline；或 summary 同等或更好 |
| **H5 Portability** | Universal State + Native adapter 在換模型後保留的 functional continuity 高於純文本摘要 | 純文本同等或更好 | 只有 bytes／codebook 可載入，但新模型 task utility 為 0 |
| **H6 Separation** | Shell／Representation／Decoder／Runtime／Store／Host 可以用契約分離，失敗可歸因 | 失敗無法歸因 | 同一個錯誤無法判定是 store、decoder、runtime 還是 host |
| **H7 Request channel** | 目前的 DSDC observation 只有在請求通道與 producer 存在後，才能區分「模型發出的結構化請求」與「普通回傳」 | 目前即可區分 | 普通回傳被分類成請求；或請求遺失／重複 |
| **H8 Compression vs information** | 壓縮率本身不預測 task utility；在固定 budget 下的資訊損失才是中介變數 | 壓縮率越高，utility 必然越低或越高 | 同壓縮率但 utility 差異無法由資訊損失解釋；或同資訊量下壓縮率改變 utility |

### A.4 非目標

本計畫**不是**：

- 不是意識、主觀經驗或「個體身份連續」的研究；本文件不使用意識語言。
- 不是宣稱 MCP、JSON、壓縮向量或文字摘要等於 latent state。
- 不是宣稱模型讀了工具輸出，就等於狀態進入原生運算。
- 不是這一輪要實作或執行的實驗；本輪只寫計畫。
- 不是改變 RMT 分數、核心分、改裝分或任何歷史結論。
- 不是重跑任何歷史實驗，也不是要求舊資料重新產生。
- 不是擴大 State-Memory-MCP 的 Container Window Phase 1–4。
- 不是宣稱 OpenCode-Bridge 或 State-Memory-MCP 已具備 latent injection。
- 不是宣稱 DSDC observation 已能支持「模型內部主動觸發記憶」。

---

## B. 術語表與層次模型

### B.1 名詞

| 名詞 | 本計畫的定義 | 不是什麼 |
| --- | --- | --- |
| **Model Shell（模型殼層）** | Model-facing State Interface／State Compiler：模型接觸持續狀態的介面，負責 bootstrap、capability negotiation、呈現／編碼、解碼／適配、連續性更新、provenance、預算與安全邊界 | 不是一組普通 MCP tools；不是持久記憶的權威 |
| **Representation（表示）** | 狀態被送到模型前的形式：自然語言、schema、離散碼、連續 tensor、或 hybrid | 不是模型內部的 hidden state 本身 |
| **Decoder／Adapter** | 把表示轉成模型可運算形式（或反向）的元件；可能需要訓練 | 不是自動可逆的序列化器 |
| **Model Runtime** | 實際執行 `ai_step`／`al_step`、持有 hidden state 與模型權重的執行層 | 不是 state store；不是 shell |
| **Persistent State Store** | 跨程序持久保存狀態、版本、來源、可回滾紀錄的層（例如 State-Memory-MCP 的角色） | 不是 hidden-state injector |
| **Host／MCP Connector** | 提供 session、tool events、MCP transport、工具可見性與啟動掛鉤的層（例如 OpenCode-Bridge 的角色） | 不是記憶權威；不是 latent runtime |
| **Bridge** | Host／Session／tool events 與 MCP transport 的連接器 | 不擁有長期記憶語義 |
| **SMM** | State-Memory-MCP：持久狀態、記憶、revision、provenance、query／update | 不是 hidden-state 注入器 |
| **Universal State** | 跨模型可讀的語意契約：命題、關係、來源、時間、信心、矛盾 | 不是任一模型可直接運算的張量 |
| **Native State** | 特定模型可直接運算的原生表示（例如 RMT 的 memory tensor、SNN 的膜電位） | 不是跨模型可攜的語意 |
| **Admission／DCCC** | 決定一個請求是否被接受進入記憶流程的層；本 repo 尚未實作 | 不是觀測器；不是模型 |

### B.2 五類表示（必須分開）

| # | 類別 | 載體 | 模型實際看到 | 需要什麼 | 不可混淆為 |
| --- | --- | --- | --- | --- | --- |
| **1** | 自然語言記憶／摘要 | 文本 | tokenizer 後的 text tokens | prompt 預算、摘要策略 | latent |
| **2** | 結構化符號／緊湊 schema | JSON、YAML、表格、短欄位 | 仍是 text tokens | parser、schema 約定 | latent；即使很短也不是 |
| **3** | 可學習離散壓縮碼／專用 token | codebook、special tokens、vocabulary | token IDs／embedding | vocabulary／tokenizer、訓練或 decoder | 一般文字；沒有 codebook 的整數 |
| **4** | 連續 latent vector／tensor／hidden-state | float tensor、hidden state、memory slots | 只有在 runtime 支援注入時，才是模型內部的 tensor | 模型架構、adapter、訓練或 runtime 注入路徑 | 「一段比較長的文字」；任意浮點向量不是天然可解碼記憶 |
| **5** | Hybrid | Universal State（語意契約）+ Native State（模型原生張量） | 先語意、再由 adapter 轉成 native | 兩層映射、驗證、版本相容 | 只有其中一層就宣稱 hybrid |

**[事實／推論]** 任意浮點向量不是天然可解碼記憶。模型要能使用它，至少需要：
1. 一個定義好的注入路徑（hidden state、adapter、memory slot 或其他 runtime 介面）；
2. 一個 decoder／readout，或模型本身在該表示上受過訓練；
3. 一個驗證：注入前後在同一 prompt／state 上做 ablation，而不是只看輸出「有變」。

**[推論]** MCP 工具回傳的是文字或結構化資料；JSON 是文字；壓縮向量若只被當成 bytes／base64 傳遞，仍然是文字。這些都不能自動變成 latent。只有當 runtime 真的把 tensor 放進模型可運算的位置，才進入第 4 類。

### B.3 層次模型

```
Host / Session
  │
  ├── OpenCode-Bridge ...... session/tool events, MCP transport,
  │                          bootstrap hooks, tool visibility
  │
  ├── State-Memory-MCP ..... persistent state/memory, revision,
  │                          provenance, query/update
  │
  └── Model Shell .......... representation, decode/adapt,
        │                    continuity, budget, security
        │
        └── Model Runtime .. ai_step / al_step, hidden state,
                             weights, generation
```

**責任邊界**：箭頭是資料／控制流，不是所有權。Shell 可以讀寫 Store，但 Store 不因此變成模型的一部分；Bridge 可以傳遞工具事件，但不因此擁有記憶語義。

---

## C. 表示方案比較

### C.1 比較表

| 維度 | 自然語言記憶／摘要 | 結構化 schema | 可學習離散碼／專用 token | 連續 latent／native tensor | Hybrid（Universal + Native） |
| --- | --- | --- | --- | --- | --- |
| **壓縮率** | 低（通常最高 token 成本） | 中 | 高 | 高（取決於維度／精度） | 高（兩層，總成本取決於映射） |
| **可解碼性** | 高（人可讀） | 高（parser 可讀） | 需 codebook／decoder；沒有就是 ID | **需 decoder／adapter 或架構支援**；否則不可解 | Universal 可讀；Native 需 adapter |
| **注入路徑** | prompt tokens | prompt tokens | special token／embedding | hidden state／memory slot／adapter | 先語意後 native |
| **更新性** | 容易（改文字） | 中（schema 版本） | 中（codebook 漂移） | 難（張量運算、版本綁定） | 中（兩層同步） |
| **跨模型可移植性** | 高 | 高 | 中（需同一 codebook／tokenizer） | 低（模型版本綁定） | Universal 高；Native 低 |
| **主要失效模式** | token 預算、摘要漂移、被忽略 | schema 不匹配、欄位遺失 | codebook 不一致、未見碼 | 無 decoder＝雜訊、分布外、版本不相容 | 雙重記帳、native 過期、語意映射錯誤 |
| **現有證據** | 本 repo 有大量文本／memory 路徑（E1/E2），但不是 latent | 多為設計（E3） | `tiered_state` 的 hash codebook：seen 30/30、unseen 0/30（E1，證明是查表而非內容泛化） | RMT state 改變輸出分布（E1），但值不可靠辨識；LRT 未訓練 0/30（E1/E4） | 跨架構容器有設計與部分資料連續性（E3/E1），功能連續性未測 |

**引用依據**：
- RMT 容器大小與表示：[RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)
- RMT 歷史因子與可比較性：[RMT_FACTOR_TABLE_2026-12-13_v2.md](RMT_FACTOR_TABLE_2026-12-13_v2.md)
- Universal／Native 雙層：[CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md](CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md)
- 記憶／知識／學習分層：[LAYER_SEPARATION.md](LAYER_SEPARATION.md)
- LRT／MEMORYLLM 文獻與實驗：[RESEARCH_LITERATURE_MAP_2026-11-30.md](RESEARCH_LITERATURE_MAP_2026-11-30.md)
- codebook 查表結果：[STATE_LAB_RESULTS_2026-12-01.md](STATE_LAB_RESULTS_2026-12-01.md)

### C.2 壓縮收益 vs 資訊損失

**[提案]** 任何「壓縮」比較都必須同時量兩件事：

1. **資訊量**：用一組凍結的 probe 問題，從 state 重建答案；必要時加 reconstruction（value／key／relation／時間）。
2. **任務效用**：同一任務、同一模型、同一 prompt、同一預算下的答案品質。

四格判讀：

|  | 任務效用高 | 任務效用低 |
| --- | --- | --- |
| **資訊保留高** | 表示有效：壓縮沒有明顯損失 | 有資訊但模型不會用：注入／decoder／prompt 問題 |
| **資訊保留低** | 可能是捷徑或洩漏：檢查是否看到答案 | 壓縮失敗：不能說「latent 比較差」，是資訊已丟 |

**規則**：如果一個表示在 probe 上已經答不出來，它的低分不能算成「模型不擅長 latent」；那是資訊損失。只有在**相同資訊量**下比較，才能談壓縮收益。

### C.3 不是 latent 的清單

- MCP tool 回傳的 JSON／文字：不是 latent。
- 一段被壓縮的字串或 base64：不是 latent。
- 一個「看起來像向量」的 float list，若沒有 runtime 注入與 decoder：不是可解碼記憶。
- 模型讀了工具輸出後在文字上回答：是 text-conditioned，不是 native state computation。
- 把 summary 塞進 system prompt：是 context，不是 persistent state。

---

## D. 殼層生命週期與資料流

### D.1 資料流

```
[Host/Session event]
        │
        ▼
[1 Bootstrap／首接觸] ── capability negotiation ── budget／auth
        │
        ▼
[2 Store read] ── revision／provenance／uncertainty
        │
        ▼
[3 Representation select／encode]
        │
        ▼
[4 Decode／Adapt] ── shape／dtype／model hash／adapter id
        │
        ▼
[5 Model Runtime] ── ai_step / al_step ── observation at receiving point
        │
        ▼
[6 Update] ── read-modify-write／conflict resolution
        │
        ▼
[7 Validate] ── identity／checksum／version／session
        │
        ▼
[8 Persist] ── atomic write／revision／rollback
        │
        ▼
[9 Restore] ── new turn／process／session／model
```

### D.2 各階段

| 階段 | 輸入 | 輸出 | 失敗模式 | 需要的證據 |
| --- | --- | --- | --- | --- |
| **1 Bootstrap／首接觸** | session、user、task、store snapshot、capability profile | 初始狀態包或明確的「無狀態」 | 過度載入、載入過期狀態、未授權、等待模型自己想起 | bootstrap vs model-initiated 的對照 |
| **2 Capability negotiation** | runtime 支援的表示、最大 bytes/tokens、注入 API、adapter id、model hash、trust level | 可用的表示清單與上限 | 假設支援 latent 但實際只支援 text | 每個能力的拒絕路徑測試 |
| **3 Presentation／encoding** | 選定的 state、provenance、time、uncertainty | 表示（text／schema／code／tensor） | 摘要漂移、欄位遺失、把不確定寫成確定 | 重建／probe 保真度 |
| **4 Decode／Adapt** | 表示、目標 runtime | 模型可運算的 native state 或 tokens | shape／dtype／model version 不符、無 decoder | 隨機 decoder、zero state、wrong session 對照 |
| **5 Compute** | native state、tokens | logits、下一個 state、可選 observation | 模型沒用到 state、state 被忽略、OOD | state ablation、restart、cycle-switch（契約 R4） |
| **6 Observation** | 回傳信封 | 接收點紀錄（不是 trigger） | 把普通回傳當請求、請求遺失 | request channel producer／negative controls |
| **7 Update** | 舊 state、計算結果、事件 | 新 state 或明確拒絕 | 覆蓋新版本、非 idempotent、跨 session | 版本單調、衝突拒絕、重播 |
| **8 Validate** | 新 state、身分欄位 | accept／refuse | 跨 user／session、weights hash 不符、版本倒退 | 非法回傳測試（T0-E 類型） |
| **9 Persist** | 已驗證 state | 原子寫入、revision | 半寫、損毀、靜默重置 | 斷電／中斷注入、rollback、checksum |
| **10 Restore** | 新程序／session／模型 | 可用的 state 或明確拒絕 | 靜默重置、用錯 model 的 state | restart、schema mismatch、cross-model 拒絕 |

**[事實]** 契約 R1–R5 已定義：單一底層、狀態不進 context、單一寫入者、沒有 ablation 就沒有宣稱、重置是顯式操作。見 [AI_AL_SINGLE_CORE_CONTRACT.md](AI_AL_SINGLE_CORE_CONTRACT.md)。

**[事實]** `stateful_runtime.py` 的持久化狀態是 per-session 目錄＋鎖；但 RMT 的 slot metadata 仍可能在 model instance 上跨 session 共用。見 [SESSION_STATE_OWNERSHIP_2026-12-13.md](SESSION_STATE_OWNERSHIP_2026-12-13.md) 與 [RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)。

---

## E. 既有研究證據盤點與限制

### E.1 可直接引用的證據

| 證據 | 等級 | 已證明什麼（含條件） | 限制 |
| --- | --- | --- | --- |
| RMT P2 初始化 A/B | **E1** | 同一 adapter、seed 20261214、8 samples×4 facts=32 queries／臂：`zero_memory` teacher-forced value mean logprob `-15.89`；`full_memory` 在 zeros 初始化 `-4.63`、mem 初始化 `-5.63`。mem 沒有改善，EOS 反而更差。裁決：初始化不是主要解釋。 | n=32、單一 seed、單一 adapter；checkpoint 沒記錄訓練時的 `empty_init`（RC-10），所以是初始化敏感度，不是「正確 vs 錯誤設定」。 |
| RMT P3 單事實辨識性 | **E1** | n=8、5 候選值、單一 seed：`full_memory` top-1 gold `3/8`（隨機 20%）、平均 rank `2.375`（隨機 3）；`zero_memory` `0/8`、rank `3.125`；有 state 的兩臂自由生成 `7/8` 空輸出。 | n=8；`oracle_raw ≡ full`、`random_slot ≡ zero`（單一事實在 zeros 下只有一個非零槽），控制臂退化，本輪對照沒有額外資訊。 |
| RMT P4 立即 EOS 診斷 | **E1** | 有 state 時 EOS 機率 `0.75–0.955`，`10/12` 條件 rank 1；熵由無 state 的 2–6.4 降到 0.3–1.7；沒有 NaN／Inf。改變 prompt 組裝與 fact key 都沒有移除。根因層級：模型輸出／readout，不是外部停止條件。 | 4 samples；更深層來源未定；位置效應（只輪換槽位，EOS `0.750 → ~0`，argmax 變 gold）顯示 H1 距離與 H2 位置編碼共變。 |
| RMT Oracle decode 8×4 | **E1** | 32 queries／臂：free generation 命中 zero `1/32`、full `3/32`、oracle `2/32`；teacher-forced mean logprob `-11.251`／`-5.166`／`-5.082`。 | 小樣本、單一 seed、單一 adapter；oracle 臂沒有量級匹配（F1），其他槽歸零是 OOD（F7）；`empty_init=zeros`。 |
| 版本契約 probe | **E1（系統原型）** | raw current hit `26/120`；resolved `47/120`；預登記門檻 `80/120` → 部分成立。舊值洩漏 `24→14`、集合外 `72→32`、neither `59`。 | 這是 Python dict store 的系統原型，不是模型自己學會身分解析；不同量尺不可與 R4 混算。 |
| 槽位位置審計 | **E1 觀察 + E3 文獻** | 同一 state 只輪換槽位，EOS 由 `0.750` 降到約 0，argmax 變 gold；輸入佈局沒有顯式 position_ids，問題永遠從 128 開始，所以絕對位置與距離共變。 | 不能分離 H1／H2；外部文獻只提供類比，沒有解釋本專案的 EOS 塌縮。 |
| P5-A 控制組退化 | **E1 量測** | 8/8 樣本 `nonzero_slots=1`：單一事實只寫 slot 0，所以 oracle/random 與 full/zero 逐題相同。P5 乾跑已設計非退化條件。 | P5-E／P5-F 是凍結的預註冊；文件顯示尚未正式執行，不能當成結果。 |
| RMT 容器審計 | **E2/E3** | state tensor `[1,128,1024]` FP32 = 512 KiB；`slot_keys` 16 KiB；每樣本約 528 KiB＋計數器；`mem_readout` 在此 probe 路徑未被呼叫；`mem_gate` 是純量縮放。 | 容量不等於有效資訊量；1024 維能否表達事實未知；位置效應已證實但機制未定。 |
| RMT 證據索引 | **E3 provenance** | 每個數字應追到報告／預登記／adapter／seed；缺項標 unknown。 | 多數 adapter SHA-256 unknown；大量證據是 `local`（乾淨 clone 不存在），不能當 CI 可重驗證據；不同量尺不可排名。 |
| RMT 因子與待驗證總表 v2 | **E3 綜合** | 對外 `core 0.00／adapted 4.94／system 6.41`；跨 lineage 不可加總；C0–C3 可比較性分級；強／中／弱標籤暫停。 | 這是綜合與索引，不是新實驗；不能把它的排序當成新結果。 |
| LRT 歷史（未訓練／最小訓練） | **E1/E4** | E1c：RMT `25/30` vs LRT `0/30`（序列 72.8 vs 8.8，未訓練）。最小 LRT 訓練 v1 因 probe 未真正跨回合傳遞 latent 而作廢；v2 修正後仍失敗（R4 `5/30` < 門檻 12；10/30 是已作廢的 v1，見 R0 audit D-05）。文獻說 LRT recurrence 需要專門訓練。 | 小型 adapter、單一 probe、歷史資料多為 local；不能說「LRT 方向不可能」，只能說「這個最小版不足」。 |
| 跨架構狀態容器 | **E3 + 部分 E1/E2** | 資料連續性（state 檔可載入）已證；功能連續性（換模型後同任務）未測；行為連續性未測。跨模型未見組合 `unseen 0/30`。 | 沒有跨模型功能測試；不能把「可以載入 tensor」當成「新模型理解語意」。 |
| T0-C／T0-D／T0-E | **E2** | 程式契約：runtime 每回合一次 `ai_step`、gap 先 `al_step`；observation schema／task_id／step_id；replacement core 的回傳 state 會被保存；非法回傳（型別、跨 session、版本倒退、weights hash、in-place 違規）被拒絕且舊 state 保留。 | 使用 instrumented `SSMCore` 與 monkeypatch 的 replacement 包裝；**不是**真實 `QwenRMTStep` 的模型語義證據。`state_update_mode` 在 `QwenRMTStep` 的宣告沒有專屬 runtime 測試。靜態閱讀另發現：`al_step` 的回傳在 snapshot 之前被接受，未經同一契約檢查。 |
| DSDC observation | **E2** | observation 只記錄接收點信封：`receiver`、`claim`、session/task/step、`state_version`、logits 形狀、state 是否有／是否同一物件、`model_request`。 | `model_request` 永遠是 `None`；`CLAIM_MODEL_REQUESTED` 沒有 producer；沒有 admission、沒有 memory I/O。**不能**支持「模型內部主動觸發記憶」。 |
| `state_update_mode` | **E2（契約）** | `StatefulCore` 預設 `in_place`；`QwenRMTStep` 宣告 `replacement`（它的 `ai_step` 回傳新 `CoreState`，版本 +1）。 | 不是模型能力；只有 runtime 契約。 |
| AI+AL 契約 | **E3（契約）** | 同一份權重、同一個 state、`ai_step`／`al_step` 兩個入口；R1–R5。 | 契約不是已達成的能力；核心分仍 0.00/10。 |
| Session 狀態所有權 | **E2/E3（靜態審計）** | `slot_keys`／`slot_lru`／`_write_count` 掛在 model instance；正式服務單例模型會跨 session 共用；`state=None` 只重置前兩者，`_write_count` 不重置。嚴格 xfail 測試存在。 | 尚未修；不能把 xfail 當 pass；多 session 正式驗證前必須解決。 |

### E.2 研究缺口

1. **沒有模型實驗直接比較「殼層表示」**：現有 RMT 實驗比較的是模型內部的 slot／read 條件，不是 shell 的呈現與注入方式。
2. **沒有可驗證的 continuous decoder**：RMT state 是 tensor，但值端解碼不可靠；LRT 最小版失敗；沒有 held-out decoder 證據。
3. **沒有跨 session 隔離**：slot metadata 共用（RC-12），任何多 session 持續性結論都可能被污染。
4. **沒有跨模型功能連續性**：Universal/Native 只有設計與部分容器證據；unseen 0/30。
5. **沒有請求通道**：DSDC observation 沒有 `model_request` producer；模型內部主動觸發記憶完全未證明。
6. **Teacher-forced 與 free generation 落差未解**：P3 候選排序有弱訊號，但自由生成 7/8 空輸出；不能互相代替。
7. **位置／槽位混淆未解**：H1 距離與 H2 位置編碼共變。
8. **缺少「狀態參與運算」的統一判準**：目前分散在 R1–R5、core score、RMT 指標；本計畫 §M 提出可操作的定義。
9. **缺少 matched-budget 的表示比較**：text／schema／code／latent 沒有同資訊量、同 token/byte 的對照。

---

## F. 研究問題與依賴圖

### F.1 研究問題

| ID | 問題 | 對應階段 |
| --- | --- | --- |
| RQ1 | 殼層在首回合前 bootstrap 狀態，是否比模型自行發起檢索更有效？ | R2 |
| RQ2 | 在相同資訊量與 budget 下，哪種表示保留最多可辨識資訊？ | R1 |
| RQ3 | 任意 latent／native state 需要什麼 decoder／adapter 才能被模型使用？ | R3 |
| RQ4 | read→compute→update→persist→restore 能否在跨回合保留 task-relevant state？ | R4 |
| RQ5 | 跨 session 時，狀態與 metadata 是否真正隔離？ | R5 |
| RQ6 | Universal State + Native adapter 能否在換模型後保留功能連續性？ | R6 |
| RQ7 | 如何分離壓縮收益與資訊損失？ | R1、H |
| RQ8 | 目前接收點 observation 能支持什麼、不能支持什麼？ | R2、E |
| RQ9 | 整條 shell pipeline 是否比最佳單一元件有額外價值？ | R7 |
| RQ10 | 成本、延遲、失敗恢復與安全邊界如何進入驗收？ | 全階段、I、J |

### F.2 依賴圖

```
R0 證據盤點
 ├──> R1 表示最小對照 ──> R3 decoder/adapter ──┐
 ├──> R2 shell bootstrap/首接觸 ────────────────┤
 └──> R4 遞迴更新與恢復 ──> R5 跨 session ──> R6 跨模型 ──> R7 整合驗證
                                                       ▲
R1 + R3 + R4 + R5 + R6 ────────────────────────────────┘
```

**硬依賴**：
- R5 必須先解決或明確隔離 [SESSION_STATE_OWNERSHIP_2026-12-13.md](SESSION_STATE_OWNERSHIP_2026-12-13.md) 的共享 metadata 問題。
- R6 必須先有可用的 Universal/Native 映射與功能測試，不能只載入 bytes。
- R7 必須在 R1–R6 至少各有一個可判讀結果後才開始。
- DSDC request channel 屬於 R2 的觀測介面；它最多能建立「通道可攜帶請求」，不能建立「模型主動請求」。

---

## G. 分階段計畫

> **[提案]** 以下階段名稱可調整，但每個階段的「主要訊號」與「停止條件」必須在執行前凍結。
> 本輪沒有執行任何一階段。

### R0：證據盤點（document-only）

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 既有 RMT／LRT／state／contract 文件與程式；不新增模型執行 |
| **操弄** | 無；把每個 claim 分類成 E1／E2／E3／E4，並連到報告、預登記、條件 |
| **控制** | 不重跑；缺資料標 unknown；同一個數字只允許一個口徑 |
| **主要訊號** | 可追溯的 claim 數、unknown 數、互相矛盾的 claim 數 |
| **反例／停止** | 任一核心 claim 找不到來源 → 降為 E4；盤點未完成不得進 R1 |
| **產出** | 證據 ledger、缺口清單、可執行／不可執行矩陣 |
| **放行條件** | G0：所有核心 claim 已分級；沒有重跑任何歷史實驗 |

### R1：表示方案最小對照

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 一個凍結任務族、同一模型、同一資訊內容、同一 token/byte budget |
| **操弄** | text summary／schema／discrete code（若有 codebook）／latent 或 native injection（只在 runtime 支援時） |
| **控制** | 同資訊量（probe 驗證）、同預算、同 prompt／seed／task；negative controls：zero／random／shuffled state |
| **主要訊號** | information identifiability、decoding fidelity、task utility、成本 |
| **反例／停止** | latent 不優於 text（matched budget）；或 latent 無法注入 → 記「不可執行」，不得模擬 |
| **產出** | 每臂 x/n、比例、CI、條件表 |
| **放行條件** | G1：至少兩個表示可比；沒有任何一臂 budget 不匹配；事前門檻已凍結 |

### R2：Shell bootstrap／首接觸

| 欄位 | 內容 |
| --- | --- |
| **輸入** | session、user、task、store snapshot、capability profile |
| **操弄** | bootstrap-first vs model-initiated retrieval vs no-state |
| **控制** | 同 state 內容、同預算、同任務；stale state、未授權 state、順序隨機化 |
| **主要訊號** | task utility、turns-to-first-correct、retrieval calls、latency、tokens、stale-error rate |
| **反例／停止** | bootstrap ≤ model-initiated；或 bootstrap 增加 stale／未授權錯誤 |
| **產出** | bootstrap 協定、ablation 結果、拒絕路徑 |
| **放行條件** | G2：bootstrap 改善 utility 或減少回合，且不增加 stale 錯誤；否則改設計 |

### R3：Decoder／Adapter

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 表示、目標 runtime、成對的 (state, 目標行為) |
| **操弄** | no decoder／linear probe／small adapter／native injection；trained vs frozen；等參數 |
| **控制** | random decoder、zero state、shuffled state、wrong session、同參數對照 |
| **主要訊號** | decoding fidelity、task utility、state ablation、跨模型 transfer |
| **反例／停止** | decoder = random；只在 seen pair 上有效；zero state 行為被改變 |
| **產出** | decoder card（訓練資料、參數、版本、限制） |
| **放行條件** | G3：held-out 顯著高於 random 與 zero-state；否則停止該 latent 分支 |

### R4：遞迴更新與恢復

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 多回合 session、更新事件、持久化層 |
| **操弄** | append-only summary vs read-modify-write state vs delta update；restart；crash injection |
| **控制** | no update、full recompute、stale version、concurrent writer、corrupted file |
| **主要訊號** | update consistency、version 單調、restore 後 utility、保留／遺忘、衝突解決 |
| **反例／停止** | restore 遺失 task state；stale 覆蓋新版本；corruption 被復活；非 idempotent |
| **產出** | lifecycle trace、failure matrix |
| **放行條件** | G4：restore 高於事前門檻；沒有靜默重置；衝突被拒絕 |

### R5：跨 Session

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 兩個 session；連續／交錯／並行 |
| **操弄** | 共享 metadata vs per-session 隔離 |
| **控制** | A 單獨、B 單獨、A-B 交錯；同內容 |
| **主要訊號** | A 的答案／讀取順序是否被 B 改變；lost update；跨 user |
| **反例／停止** | B 改變 A（已知 RC-12）；任何 lost update |
| **產出** | 隔離測試規格 |
| **放行條件** | G5：交錯結果等於單獨結果；否則不得宣稱多 session 持續性 |

### R6：跨模型 Universal／Native State

| 欄位 | 內容 |
| --- | --- |
| **輸入** | 同一 Universal State、模型 A/B |
| **操弄** | text-only vs Universal+Native adapter vs Native-only |
| **控制** | 同資訊、同任務、同預算；A 訓練的 adapter 測 B；unseen 組合 |
| **主要訊號** | functional continuity、portability、loss |
| **反例／停止** | 只有 bytes／codebook 可載入；unseen 0/30；native-only 在新模型失敗 |
| **產出** | transfer matrix、損失分類 |
| **放行條件** | G6：held-out functional continuity 過門檻；否則如實記失敗 |

### R7：整合驗證

| 欄位 | 內容 |
| --- | --- |
| **輸入** | R1–R6 結果 |
| **操弄** | 完整 shell pipeline vs ablations（text-only、no bootstrap、no decoder、no persistence） |
| **控制** | 同模型／任務／預算；重複 session；failure injection |
| **主要訊號** | end-to-end utility、continuity、cost、failure recovery、provenance 完整度 |
| **反例／停止** | 完整 pipeline 不優於最佳 ablation；任何靜默 state loss；任何 claim 不可追溯 |
| **產出** | 整合報告、claim matrix |
| **放行條件** | G7：事前門檻；每個 claim 都標 E1–E4 |

---

## H. 對照組

### H.1 四個基本臂

| 臂 | 表示 | 注入 | 何時可執行 |
| --- | --- | --- | --- |
| **T** | text summary | prompt tokens | 隨時 |
| **S** | structured schema | prompt tokens | 隨時 |
| **D** | discrete learned code | special token／embedding | 有 codebook 與 tokenizer |
| **L** | latent／native tensor | hidden state／memory slot／adapter | **只在 runtime 支援時**；不支援就標 N/A |
| **H** | hybrid | Universal → Native adapter | 有兩層映射與驗證時 |

### H.2 必須匹配的變因

| 變因 | 如何匹配 | 為什麼 |
| --- | --- | --- |
| 資訊內容 | 用同一組 frozen probe，從每個表示都能回答相同問題 | 否則比較的是資訊量，不是表示 |
| Token／byte budget | 固定上限，分別報告 token、byte、FLOPs | 壓縮的好處不能靠免費預算 |
| 模型 | 同一 checkpoint、同一 dtype、同一 device | 避免模型差異 |
| Seed | 同一 seed；必要時多 seed | 避免單次運氣 |
| Prompt | 同一 instruction，只換 state 區塊 | 避免 prompt 工程混淆 |
| Task | 同一凍結題集，train/held-out 分離 | 避免洩漏 |
| Decoder 參數 | 等參數量或明確報告 | 避免「多一個大 adapter」的假優勢 |

### H.3 區分壓縮收益與資訊損失

- **壓縮收益**：在 probe 資訊量不變的前提下，token／byte／latency 下降，且 utility 不降。
- **資訊損失**：probe 已經答不出來；此時 utility 下降不能歸因於模型不喜歡 latent。
- **判讀順序**：先看 probe（資訊），再看 utility（使用），最後看成本。
- **反例**：若 text 與 latent 的 probe 同分，但 latent utility 更低 → 問題在注入／decoder，不在壓縮。

### H.4 負控制與消融

- zero state、random state、shuffled state、wrong-session state、stale version。
- 移除 decoder、移除 bootstrap、移除 persistence、移除 observation。
- 同一 state 在不同模型版本：應該拒絕，不是靜默遷移。

---

## I. 驗收指標

| 指標 | 操作定義 | 最低證據 | 不能顯示什麼 |
| --- | --- | --- | --- |
| **資訊可辨識性** | 從 state 回答 frozen probe 的準確率／rank | E1，含 zero／random 對照 | 不能顯示模型「理解」或會生成 |
| **解碼忠實度** | 由 state 重建 key／value／relation／時間的 exact／token F1 | E1，held-out 組合 | 不能顯示跨模型可讀 |
| **Task utility** | 凍結任務上的 exact／contains／score | E1，x/n + CI | 不能單獨歸因 state |
| **更新一致性** | 版本單調、無 lost update、idempotent replay | E2 契約 + E1 整合 | 不能顯示模型內部更新 |
| **跨回合延續** | 同一 session 第 N 回合後仍能完成同任務 | E1 | 不能顯示跨 session |
| **跨 session restore** | 重啟／新 session 後恢復任務 | E1 | 不能顯示跨模型 |
| **跨模型可移植性** | 同一 Universal State 在模型 B 上完成任務 | E1，A/B 對照 | 不能只報 bytes 可載入 |
| **成本／延遲** | tokens、bytes、wall time、peak memory | E1 | 不能只看 token 數 |
| **故障恢復** | crash／corruption／stale／未授權後的拒絕或 rollback | E2 + E1 | 不能把「沒崩潰」當恢復 |
| **Provenance／audit** | 每個數字可追到報告、條件、hash | E2/E3 | 不能補猜 unknown |

**硬規則**：不可只看 token 數。壓縮率、token 數或 state 大小都只是成本面向；沒有資訊與 utility，不能說表示更好。

---

## J. 風險與停止條件

| 風險 | 為什麼會發生 | 如何偵測 | 停止／緩解 |
| --- | --- | --- | --- |
| **只看見文本** | 殼層用 MCP／JSON 傳遞，runtime 沒有 tensor 注入 | observation 只有 text／shape；ablation 對 state 無感 | 停止宣稱 latent；先做注入路徑或明說 text-only |
| **向量無 decoder** | 任意 float vector 不是可解碼記憶 | probe 低於 chance；random decoder 同分 | 停止該 latent 分支，不調門檻 |
| **hidden-state 綁定模型版本** | shape／weights hash／層數不同 | 載入拒絕或輸出崩壞 | 明示拒絕或 migration；不靜默重用 |
| **slot／位置混淆** | RMT 的 slot 位置與距離共變 | 位置平衡實驗；同一內容換位置 | 在 H1／H2 分離前不宣稱內容效應 |
| **teacher forcing 與自由生成落差** | 候選 likelihood 好，生成差 | 分開報告 TF 與 free | 不得用 TF 代替生成 |
| **資料洩漏** | 同 fact 在 train/test | session-level split、canary | 作廢該輪 |
| **狀態污染** | 跨 session metadata 共用（RC-12） | 交錯 A/B 對照 | 未隔離前不宣稱多 session |
| **模型自述冒充證據** | 模型說「我記得」 | 需要行為 probe、ablation | 自述只當假說，不當證據 |
| **程式測試過度解讀** | T0-C/D/E 是 contract test | 只有 runtime 行為，沒有模型 | 不寫成模型語義 |
| **MCP 文字工具被當 latent** | tool output 是 text | 檢查注入 API | 直接標「不是 latent」 |
| **資源／硬體風險** | 模型載入、XPU、RAM | 本輪不執行；未來先過資源 gate | 不通過就不啟動 |
| **provenance 不明** | adapter hash unknown、local evidence | evidence index | 標 unknown，不用猜測補值 |
| **跨模型語意不匹配** | Universal 命題無法映射到 Native | 功能測試 | 只記「可載入」不算連續性 |
| **記憶內容被當指令** | 外部文字可能有 prompt injection | 隔離、標記 untrusted | 記憶內容永不當指令 |

---

## K. 與 OpenCode-Bridge／State-Memory-MCP 的責任分層

> **[提案／E3]** 本 repo 目前沒有這兩個外部元件的權威文件；以下只定義責任邊界，不是已驗證的整合。

| 層 | 負責 | 不負責 |
| --- | --- | --- |
| **OpenCode-Bridge** | Host／Session／tool events、MCP transport、啟動／首接觸整合、工具可見性 | 不是持久記憶權威；不是 latent runtime；不決定 state 語意 |
| **State-Memory-MCP（SMM）** | 持久狀態、記憶、revision、provenance、query／update | 不是 hidden-state injector；不負責模型內部運算 |
| **本 repo（Unified-AI-Project）** | 模型表示、decoder／adapter、Model Runtime、真實模型實驗、契約與量測 | 不是 Host transport；不把工具層當模型層 |
| **Model Runtime** | `ai_step`／`al_step`、hidden state、權重與生成 | 不擁有 store；不自行決定 admission |
| **Persistent State Store** | 耐久保存、版本、rollback、checksum | 不解釋語意；不注入 hidden state |
| **Host／MCP Connector** | 連線、工具呼叫、事件 | 不是記憶權威 |

**明確限制**：

- 不擴大 State-Memory-MCP 的 Container Window Phase 1–4 範圍。
- 不宣稱 Bridge 或 SMM 已能 latent injection。
- Bridge 傳遞的是 session／tool／transport 事件；SMM 保存的是 state／memory／revision／provenance。兩者都不等於模型內部的 hidden state。
- 若要讓 latent 進入模型，必須由本 repo 的 runtime／adapter 介面完成，並有注入測試；不能靠 MCP 文字工具。

---

## L. 待驗證清單、優先順序、決策閘門、非宣稱清單

### L.1 待驗證項目

| ID | 命題 | 優先級 | 依賴 | 決策閘門 | 目前狀態 |
| --- | --- | --- | --- | --- | --- |
| **MS-01** | Bootstrap-first 比 model-initiated retrieval 更有效 | P0 | R0、R2 | G2 | 未證明 |
| **MS-02** | 在 matched budget 下，native／latent 的資訊辨識性高於 text／schema | P0 | R0、R1、R3 | G1、G3 | 未證明 |
| **MS-03** | 任意 latent 需要訓練過的 decoder／adapter 才能被模型使用 | P0 | R1、R3 | G3 | 未證明（LRT 歷史為負面線索） |
| **MS-04** | read→update→persist→restore 能保留 task-relevant state | P1 | R4 | G4 | 部分 E2；缺 E1 |
| **MS-05** | 跨 session 狀態與 metadata 真正隔離 | P0 | R5、既有 RC-12 | G5 | 已知缺陷；未修 |
| **MS-06** | Universal + Native adapter 跨模型保留功能連續性 | P1 | R6 | G6 | 未證明 |
| **MS-07** | 接收點能攜帶並區分結構化請求 | P1（通道）／P2（模型） | R2、DSDC | G2 | 通道未證明；模型內部觸發完全未證明 |
| **MS-08** | 完整 shell pipeline 優於最佳單一元件 | P2 | R1–R6 | G7 | 未證明 |
| **MS-09** | 成本／延遲／記憶體可在相同任務下攤提 | P1 | R1、R4 | G1、G4 | 未證明（歷史有重用 crossover 線索，但非本 shell） |
| **MS-10** | 故障恢復（crash／corruption／stale／未授權）可被驗證 | P1 | R4、R5 | G4、G5 | 部分契約；缺整合 |

### L.2 優先順序

1. **P0（先做）**：MS-05（隔離，否則後面的多 session 結果都會污染）→ MS-02／MS-03（表示與 decoder 的最小對照）→ MS-01（bootstrap）。
2. **P1**：MS-04、MS-06、MS-07（通道）、MS-09、MS-10。
3. **P2**：MS-08（整合）；以及任何需要模型載入的「模型內部主動請求」實驗。

**理由**：沒有 session 隔離與 matched-budget 表示對照，後面的 utility 差異無法歸因；沒有 decoder，latent 注入無法判讀。

### L.3 非宣稱清單

本計畫**不宣稱**：

- 不宣稱 latent state 等於持久記憶。
- 不宣稱 MCP、JSON、壓縮向量等於 latent。
- 不宣稱模型讀了工具輸出，就是 state 進入原生運算。
- 不宣稱模型有意識或主觀經驗。
- 不宣稱 RMT 已是可靠記憶引擎。
- 不宣稱 LRT 方向失敗；只說目前最小版不足。
- 不宣稱 OpenCode-Bridge 或 State-Memory-MCP 能 latent injection。
- 不宣稱 DSDC observation 能支持模型內部主動觸發記憶。
- 不宣稱 T0-C／T0-D／T0-E 是模型語義證據。
- 不宣稱跨模型容器已完成功能連續性。

---

## M. 最終定義

### M.1 何時可稱「模型可解的壓縮狀態」？

**必要條件（全部成立）**：

1. **有明確表示**：state 的型別、shape、dtype、語意欄位、版本與來源都被文件化。
2. **有 decoder／adapter 或架構支援**：不是「丟一個 float vector 給模型」。
3. **held-out 可辨識**：在未見組合上，從 state 能回答 probe，顯著高於 zero／random／shuffled 對照。
4. **有 ablation**：移除 state 或替換成 zero／random 後，結果下降；不是 prompt 或 metadata 在作答。
5. **有條件與限制**：模型版本、adapter hash、資料集、prompt、seed、預算、x/n 與不確定性都可追溯。

**不足以稱之**：壓縮率高、檔案小、向量維度高、模型讀了文字後說「我記得」、只有 seen pair 100%、只有 teacher-forced likelihood。

### M.2 何時可稱「殼層使狀態參與模型運算」？

**必要條件**：

1. 狀態經由 runtime 的 `ai_step`／`al_step` 或明確的 adapter 注入，而不是只放在 prompt 文字裡。
2. 同一模型、同一 prompt、同一輸入，**有 state vs 無 state**（或 zero／random state）造成可重現的運算差異。
3. 該差異不是外部停止條件、模板、路由或工具文字造成的。
4. 狀態的來源、版本、注入路徑與失敗拒絕路徑都可審計。
5. 至少有一個 ablation 與一個 restart／restore 檢查。

**若只做到文字注入**：可以稱「文字條件化」，不能稱「殼層使 native state 參與運算」。

### M.3 何時才可稱「持續狀態」？

**最低（資料連續性）**：state 在程序停止後仍存在，可載入，且有 identity／version／checksum。

**較強（功能連續性）**：新程序或新 session 載入後，能在同一任務上維持預先登記的表現，且不是靠重新提示或重算。

**最強（行為連續性）**：跨 session／跨模型後，決策或長期目標仍一致；這是長期目標，目前不宣稱。

**不足以稱之**：只有一個 JSON 檔、只有 bytes 可載入、只有 summary 被貼回 prompt、只有同一程序內的同一個物件。

### M.4 目前可說的結論

- **[事實]** RMT state 會改變輸出分布，且 EOS 塌縮已被定位到模型輸出層；但值是否可靠可辨識仍未證明。
- **[事實]** LRT 未訓練與最小訓練版都沒有達到可用門檻；不能說 LRT 方向不可能。
- **[事實]** T0-E 修正了 replacement core 的 state 保存契約；DSDC observation 目前只是接收點日誌。
- **[假說]** 殼層的表示與注入方式，可能是「狀態是否有用」的關鍵中介變數。
- **[未證明]** 模型內部主動觸發記憶、跨模型功能連續性、latent 表示在 matched budget 下的優勢。

**下一步（需另行確認，不在本輪執行）**：先做 R0 證據盤點與 R1／R2 的 CPU-only 設計；在任何模型載入前，先完成 session 隔離、decoder 契約與表示對照的預註冊。
