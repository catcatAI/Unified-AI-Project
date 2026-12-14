<!--
FILE_PATH: docs/06-project-management/THREE_REPO_RESEARCH_PROGRAM_2026-12-14.md
FILE_TYPE: cross-repository research coordination plan
PURPOSE: coordinate Unified AI, ACQJ and Mainspace without conflating their evidence
STATUS: active; execution is dependency- and resource-gated
LANGUAGE: zh-TW
LAST_MODIFIED: 2026-12-14
-->

# 三專案研究計畫與總排程（2026-12-14）

> 本文件是跨 Repository 的協調計畫，不取代各專案自己的權威計畫、實驗預註冊或驗收文件。
> 目標不是增加文件與工程骨架，而是讓三條研究線各自產生可反駁、可重現、可獨立檢查的成果。

## 1. 總命題與研究邊界

共同願景：

**讓 AI 從一次性的輸入輸出，發展成能持續持有狀態、在明確授權下行動，且其交付結果能由外部證據獨立驗證的系統。**

這是共同願景，不是單一已成立的學術命題。必須拆成三個獨立命題：

| 研究線 | 核心命題 | 必須獨立回答的問題 | 不得借用的證據 |
|---|---|---|---|
| Unified-AI-Project | 持續狀態是否承載可辨識資訊，並能可靠寫入、保存、讀取與生成 | 記憶值是否真的可辨識？初始化、尋址、讀取與解碼各自造成多少影響？ | 不得用系統規則、外部查表或 Mainspace 整合成功代替神經記憶證據 |
| AI-Completion-Quality-Research（ACQJ） | 能否可靠測量使用者目標與實際交付之間的完成差（T↔A 候選視角） | 必要缺失、誤報、目標偏移、證據不足及使用者負擔能否被穩定判定？ | 不得用同模型自評或提示詞自述完成代替獨立評估 |
| Mainspace | 有狀態應用與 AI 能否在授權、隔離、資源治理及復原邊界內運作 | 哪些能力已實作、整合、測試及在何種環境驗收？ | 不得用 mock、靜態審查、程序崩潰測試代替真實 OS／硬體／安全保證 |

三條線可在未來整合，但在各自通過驗收前，不得把其中一條的成功當成另一條已成立。

## 2. 目前證據基線

### 2.1 Unified-AI-Project：RMT／持續記憶

已知資料：
- 版本契約 probe：raw 條件 current hit 26/120；resolved 條件 47/120。這是特定契約與資料條件下的局部結果，不代表一般記憶能力已達 39%。
- Oracle decode 試點（8 samples × 4 facts）：
  - zero_memory：free generation 1/32；teacher-forced mean logprob -11.25
  - full_memory：free generation 3/32；teacher-forced mean logprob -5.17
  - oracle_slot：free generation 2/32；teacher-forced mean logprob -5.08
- P1 量測契約已有部分修正：value/EOS 分開、生成停止資訊、明確 empty_init、部分 manifest、write=False 路徑及 fact-key 測試。
- P0 尚未完成：2026-12-14 執行報告記錄舊 PID 292520 在 XPU device lost 後仍掛起；當時可用 RAM 3.5 GiB，swap 已大量使用。此為歷史快照，未來執行前必須重新量測。
- Oracle 程式未啟用 read_address/hard_read；保留單槽、其餘歸零，故不是學習式尋址實驗。

目前裁決：
- teacher-forced 結果顯示 state 條件會改變正確答案 token 的機率；尚不能證明 state 已保存可泛化的值資訊。
- free generation 低命中是已觀察現象；「值端解碼是唯一瓶頸」仍是待驗證假說。
- 「多槽位尋址／干擾已排除」不成立，撤回此解讀。
- Copy Head 暫緩；不得在資訊可辨識性、尋址與生成失敗尚未分離前擴增架構。

### 2.2 ACQJ：完成差與 PILOT-10

已知資料：
- PILOT-01～09 屬探索性試跑，存在同源案例、執行者與評估者重疊等限制。
- PILOT-10 已有 A/B/C 比較規程、Task Packet／Scoring Key 分離、提示詞凍結與雜湊、匿名化／盲評設計。
- PILOT-10 目前仍是開發與流程準備階段；尚未完成獨立比較，也沒有可宣稱為獨立評估者信度的正式數據。
- 2026-12-11 文件稽核是結構掃描，不是研究內容正確性或評分效度審查。

目前裁決：
- T↔A 可作為總體「完成差」視角，但它的操作化仍須由反例與獨立編碼驗證。
- 必要要求檢出、誤報、目標偏移、證據品質、決策交接及使用者負擔是測量面向，應整合服務於完成差，不應各自膨脹成互不相干的總結論。
- 若暫時沒有獨立人類評估者，可先做評分手冊、流程與合成測試；不能把跨模型互評自動稱為獨立人類評估。

### 2.3 Mainspace：系統邊界與可執行原型

已知資料：
- Repository README 將專案定位為 Design Preview／工程驗證原型，不是可取代日常 OS 的完整系統。
- README 記載本機離線瀏覽器 Demo、三個內建應用、本機帳號、共用工作區及 bounded Demo A 驗收；Demo B/C 尚未驗收。
- 程序異常終止後的鎖釋放／重啟驗證，不等於實體停電或檔案系統 power-fail 驗證。
- OS Secret Service、Consent、Provider transport 等軟體路徑，必須依各自的驗收紀錄區分 stub 驗證、真實呼叫與整體 Demo 驗收。
- README 仍記載 Repository 為 Private；公開狀態應以 GitHub 當前設定重新確認，不沿用「三個公開 Repository」的假設。

目前裁決：
- Mainspace 有實際軟體工程成果，但只能按明確範圍稱為 bounded prototype／Demo acceptance。
- 不宣稱完整 OS、安全隔離、實體斷電復原或跨平台驗證已完成。
- 不為了接 AI 而提前放寬 capability、credential、workspace 或 provider consent 邊界。

## 3. 研究優先順序

優先順序不是三個專案平均分配時間，而是先完成能解除其他判斷不確定性的工作：

1. **先修正證據解讀與量測契約**：避免再用錯誤實驗條件產生看似明確的結論。
2. **再完成 RMT 最小辨識性實驗**：先證明 state 是否承載可辨識值，再研究自由生成與多槽位。
3. **並行準備 ACQJ 的獨立比較流程**：CPU／文件工作可與 RMT 準備並行；正式評分必須等待獨立評估者或明確限定為非獨立試驗。
4. **Mainspace 以現有 Demo 驗收與缺口收斂為主**：停止無關的架構橫向擴張，優先關閉已定義的 release blockers。
5. **最後才做 U1–U4 整合**：每一層先有自己的通過條件，整合測試不得回頭替代單層證據。

## 4. 總排程與階段閘門

排程採依賴條件驅動，不以固定日期催促。未通過前置條件時，後續節點保持 WAIT，不得跳過。

| 階段 | 工作 | 可並行 | 完成／放行條件 | 狀態 |
|---|---|---|---|---|
| S0 基線凍結 | 保存三個 Repository 的 HEAD、工作樹、主要權威文件、證據與限制；修正 Gemini 評析中的過度結論 | 全部 CPU-only | 有一份可追溯基線；未把歷史快照當成當前狀態 | 進行中 |
| S1 RMT 量測閉合 | 補齊 manifest、probe 呼叫層 write=False 回歸測試、指標命名、Oracle 對照預註冊 | ACQJ 文件準備、Mainspace 文件稽核 | CPU 測試通過；舊結果不覆寫；每臂條件與差異明確 | CPU 部分完成：manifest、probe 唯讀測試、Oracle 控制臂程式已落地；尚未跑模型 |
| S2 RMT 執行環境解除阻斷 | 保存 PID／log／輸出／時間戳；由使用者裁決舊程序；重新量測 RAM、swap、XPU | 其他兩線 CPU-only | 無未知高負載模型程序；RAM ≥ 6 GiB；swap 不持續增加；輕量 XPU 檢查通過 | BLOCKED |
| S3 RMT matched-control 小樣本 | 同一 adapter／seed／資料，測 mem vs zeros；Oracle raw、repeat、scale、random-slot 分臂 | ACQJ 流程 smoke；Mainspace bounded tests | prereg 完整、資源門檻通過、每臂獨立輸出；結果可判讀 | 完成（2026-12-14）：初始化非主要解釋；見 RMT_P2_INIT_AB_REPORT_2026-12-14.md |
| S4 RMT 單事實辨識性 | zero/full state；候選值排序（只計 value token，不含 EOS）；free generation | ACQJ 評分手冊試編碼 | 能區分 state 資訊、候選辨識、生成能力；結果含逐題資料與不確定性 | 第一輪完成（2026-12-14）：弱辨識訊號 3/8、生成空輸出 7/8；控制臂退化待修 — 見 RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md |
| S5 RMT 多事實／尋址 | 只有單事實候選排序可辨識後，測 4 facts coexistence、slot addressing/interference | 無必要時不併行 XPU 工作 | 對 read_address／hard_read 的實際架構、訓練條件與輸入分布先核對；Oracle 控制匹配 | WAIT S4 |
| S6 ACQJ PILOT-10 正式準備 | 凍結 A/B/C、任務集、Scoring Key；封存測試集；評分手冊；匿名化、隨機化與成本表 | 可與 S1–S5 的 CPU 工作並行 | 至少完成獨立金標準審查；評估者角色與盲化限制明示；否則只准標為開發／非獨立 | CPU 盤點完成；凍結、封存、校準與評估者皆未完成（見 §15） |
| S7 ACQJ 獨立比較 | 執行 A/B/C；獨立評分；分析逐案例、逐要求及評分者一致性 | 不與 RMT 高負載訓練並行 | 原始輸出、任務雜湊、評分者紀錄齊全；不以模型自評代替獨立評分 | WAIT S6 |
| S8 Mainspace 收斂 | 依 MAINSPACE_MASTER_EXECUTION_PLAN 的唯一 NEXT 推進；完成 Demo A 回歸與 Demo B/C 明確缺口 | 可與 RMT/ACQJ CPU 工作並行 | 每個完成聲明均有對應測試範圍、環境、限制與證據；不擴張硬體實驗 | 持續 |
| S9 U1–U4 分層整合 | 依遷移計畫逐項對接身分、狀態、最小神經核心、學習事件／記憶因果紀錄 | 僅在各層 gate 通過後 | 每項有 API／資料契約、拒絕路徑、重啟恢復、跨 session 測試與證據 | NOT STARTED／依各權威計畫核對 |
| S10 對外研究結論 | 各線獨立寫結果；再討論三線整合命題 | — | 不能把一線的通過借給另一線；負面結果、限制與無法判定項一併公開 | NOT STARTED |

## 5. RMT 實驗設計的必要修正

### 5.1 Oracle 不再只使用單一「保留一槽」條件

下一版至少預註冊以下分臂：

| 臂 | 操作 | 能回答什麼 | 限制 |
|---|---|---|---|
| Full | 原始四槽 | 完整狀態基準 | 不隔離槽位 |
| Oracle-raw | 正確槽保留，其餘歸零 | 單槽遮罩的結果 | 訊號總量下降、歸零輸入可能 OOD |
| Oracle-repeat | 正確槽複製到四個位置 | 保持資訊內容，增加非零位置數 | 重複槽改變位置相關性，不是完美等價 |
| Oracle-scale | 單槽保留並調整幅度 | 對訊號量級的敏感度 | 不能當作唯一量級匹配控制 |
| Random-slot | 隨機槽保留 | 正確槽是否優於任意槽 | 樣本與隨機種子須固定 |

不得把任何單一分臂稱為「完美 Oracle」。若要測 learned retrieval，必須另開實驗，先核對 read_address／hard_read 是否實際啟用、是否在相同架構下訓練，不能只在推論時切換旗標。

### 5.2 單事實先於多事實

先用單一事實排除槽位競爭：
1. Teach 後 reset 到規定狀態。
2. 用固定候選集合評分候選值。
3. 只比較 value token log-likelihood，EOS／turn terminator 獨立報告。
4. 再測 free generation。
5. 單事實成立後才增加到多事實。

判讀：
- 候選排序接近 chance：state／讀取路徑尚未提供可辨識值資訊。
- 候選排序明顯優於 chance、free generation 仍低：才把生成路徑列為優先疑點。
- 單事實可解、多事實失敗：才把多槽位干擾／尋址提升為主線。
- 不同初始化結果顯著不同：先界定訓練－推論契約，不得混合解讀。

## 6. ACQJ 的正式證據門檻

正式 PILOT-10 前，逐項核對：
- A/B/C 的共同輸入、模型版本、工具權限與執行順序公平。
- Task Packet 與 Scoring Key 分離；封存集沒有被提示詞作者或被測模型提前接觸。
- 金標準有非案例作者的審查；未達共識的項目標 unresolved。
- 評估者先獨立評分，再處理分歧；記錄一致率與適用的 kappa／alpha。
- 同時報告 omission、false positive、unsupported inference、目標偏移、critical failure、使用者負擔與成本。
- 任務數、要求單位數、試次數分開作分母；小樣本只報描述性結果與不確定性。

若沒有獨立人類評估者：
- 可以做管線驗證、評分手冊試編碼、合成資料測試及異源模型的探索性三角檢查。
- 必須標示 non-independent／exploratory。
- 不得宣稱獨立評估者信度、金標準效度或通用 PEP 效果。

## 7. Mainspace 的執行邊界

Mainspace 不以「把 AI 接上去」作為當前唯一目標。先確保既有 Demo 與權限邊界的完成聲明準確。

優先工作：
1. 以目前 master execution plan 的唯一 NEXT 為準，不從歷史 status 段落挑選舊 NEXT。
2. 重跑 Demo A 的指定驗收，保存完整環境、測試與 E2E 證據。
3. 把 Demo B 的真實 Provider 呼叫、SecretStore、Consent 與寫回路徑分別標記 stub／bounded／real-call／integrated。
4. Demo C 的安裝、更新、回滾、無障礙、在地化、授權與發布稽核逐項驗收。
5. 不把 SIGKILL 後重啟稱為實體停電驗證；不把同 UID 的應用 API 邊界稱為惡意程式 OS 沙箱。
6. 真實核心隔離、GPU/DRM、DMA、VFIO、驅動、實體磁碟等仍依 host-safe policy，需隔離、可丟棄環境與單獨授權。

## 8. 資源與排程規則

### CPU-only 工作可持續
- 文件核對、研究整理、預註冊、資料格式、腳本靜態檢查、單元測試（不載入大型模型）。
- 不因等待 XPU 而停止 ACQJ 或 Mainspace 的低資源工作。

### XPU 工作必須等待

每次模型工作前重新檢查：
- 舊模型程序已由使用者裁決，且沒有未知高負載程序。
- available RAM 至少 6 GiB。
- swap 使用量沒有持續上升。
- XPU 輕量可用性檢查通過。
- 本次工作預估記憶體、執行時間、輸出位置與停止方式已記錄。

任一條件不滿足：狀態標為 WAIT，不載入模型、不啟動訓練、不殺程序、不重啟驅動或裝置。

### 不以背景排程偷跑
本文件是依賴條件驅動的工作佇列，不是自動啟動 GPU 的背景排程器。電腦空閒只代表可以重新檢查 gate，不代表可忽略使用者對長時間工作、程序終止或裝置重啟的裁決。

## 9. 統一完成標準

每個工作包必須有：
1. 問題與可反駁假設。
2. 固定的輸入、版本、條件與排除項。
3. 執行紀錄與原始輸出。
4. 逐項結果、失敗案例及不確定性。
5. 測試範圍與環境。
6. 通過、未通過、部分通過或無法判定的明確裁決。
7. 下一步只由結果決定，不由預設路線硬推。

禁止：
- 用文件數、腳本數、測試數或程式碼行數代替研究進展。
- 把設計完成當成實作完成。
- 把實作完成當成整合完成。
- 把測試通過當成目標環境驗收。
- 把模型自評當成獨立評估。
- 把局部小樣本當成普遍結論。
- 覆寫歷史結果或在事後改寫預註冊。

## 10. 下一個實際工作佇列

依序執行：

1. **CPU：完成跨 Repository 基線與 Gemini 主張對照表**；只記錄證據與狀態，不改寫歷史。
2. **CPU：RMT S1 收尾**；補齊 probe 呼叫層唯讀測試、manifest 缺欄與 Oracle 新分臂預註冊。
3. **CPU：ACQJ S6 準備**；檢查 A/B/C 凍結內容、封存資料隔離、評分手冊與評估者需求。
4. **CPU：Mainspace S8**；只按唯一 NEXT 做文件／純軟體驗收，不展開硬體工作。
5. **WAIT：RMT S2**；等舊程序處置與資源 gate 通過。
6. **XPU：RMT S3 → S4 → S5**；每階段完成後依結果決定是否進下一階段。
7. **獨立評估到位後：ACQJ S7**；未到位就保持探索性狀態。
8. **三線各自達標後：S9 U1–U4 整合**；不得提前整合掩蓋單層失敗。

## 11. 權威文件與參考入口

- Unified-AI-Project：RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md、RMT_STAGE_REPORT_P0_P3_2026-12-14.md、RMT_P0_P1_EXECUTION_REPORT_2026-12-14.md、RMT_FACTOR_TABLE_2026-12-13.md。
- ACQJ：ACQJ_PILOT_10_INDEPENDENT_COMPARISON_DESIGN_PROTOCOL.md、DOCUMENTATION_AUDIT_2026-12-11.md、benchmarks/development/pilot10/README.md。
- Mainspace：plans/MAINSPACE_MASTER_EXECUTION_PLAN.md、PROJECT_STATUS.md、docs/MAINSPACE_DEMO_RELEASE_DEFINITION.md、README.md。

> 狀態更新規則：本文件只維護跨專案依賴與總排程；每個專案的實際進度仍回寫其自身權威文件。任何狀態變更都必須附日期、commit、證據路徑與驗收範圍。


## 12. 遠端權威文件交叉核對補充（2026-12-14）

本節優先補正本機 clone 快照與遠端權威文件的差異；若本節與前面較早的摘要有衝突，以本節列出的最新權威文件為準，並在下一次整理時回填前文。

### 12.1 ACQJ：主研究與 PILOT-10 必須分開排程

遠端目前的 ACQJ README 與 RESEARCH_CURRENT_STATUS 明確指出：
- 整體研究尚未完成；完成差核心候選為 v0.2。
- 主研究唯一結果差比較為有界原始目標 T 與實際成果 A（T↔A）；I/G1/G2 是有證據支持時的過程／成因診斷，J/G3 是判定誤差，C 是完成宣告可信度。這些不是並列完成差類別，也不可加總成單一分數。
- GHACT 第一輪公開事件盤點已完成：12 event rows 對應 14 個可辨認 bounded T claims；14 不是統計獨立樣本。下一步是對最多 3–4 組高資訊案例準備同一份封存證據包，邀請至少兩位真正獨立評估者盲化重建 T、描述 A 並判定 aligned／gap_confirmed／unknown。無法取得評估者時，明確記錄未執行，不擴大樣本、不計算成功率。
- PILOT-10 是 PEP 介入比較支線，不是 ACQJ 主研究本身。最新規程快照記載 11 個本機 A/B/C smoke blocks：8 個三組完整輸出、3 個早期區塊無效；正式評分比較 0、獨立評估者編碼案例 0、封存測試案例 0。
- PILOT-10 的 A–B、B–C、A–C 分別回答不同問題；只看 A–C 不能宣稱 PEP 特有機制有效。

因此 ACQJ 的排程修正為：
1. **主研究先行：GHACT 獨立重評準備 → 獨立重評。** 不重跑已完成的第一輪公開事件盤點，不擴樣本。
2. **介入支線並行準備：PILOT-10 G10-01～G10-11。** 先完成獨立提示詞／金標準審查、評估者試編碼、封存測試集與 preregistration。
3. PILOT-10 正式執行不得阻擋主研究的獨立重評，也不得被寫成 ACQJ 主研究已完成。

### 12.2 Mainspace：唯一 NEXT 與狀態文件有需核對的落差

遠端 MAINSPACE_MASTER_EXECUTION_PLAN 的唯一 NEXT 指向 W7.10：Demo B 比較臂與 Demo C 剩餘項；比較臂受外部 IDE／VM 環境阻擋。W7.10 的狀態同時記錄 Demo A bounded accepted、Demo B/C 尚未整體驗收，不得宣稱比較優勢或公開候選完成。

同一主計畫的 NEXT 摘要仍稱 installer update/rollback unscheduled，但其後 D6.21 記錄已實作 install/update/rollback/uninstall/status，並有指定測試與啟動驗證。這是主計畫內部的狀態同步問題，不能直接沿用舊 NEXT 摘要。下一次 Mainspace 狀態整理必須：
- 核對 D6.21 的驗收紀錄與目前主分支程式；
- 將 installer update/rollback 從「未排程」更正為其實際成熟度；
- 保留其限制：不是 OS package/signing/automatic update/dependency rollback，且 Windows/macOS 尚未執行；
- 重新列出 Demo C 尚未完成的項目與唯一 NEXT；
- 將外部 IDE／VM 比較環境與使用者授權分開列為阻擋條件。

目前不把 W7.10 的 blocked 比較工作自行改成新的架構工作；先完成狀態一致性修正與已排定範圍內的證據整理。

### 12.3 本次檢查版本與來源限制

本次實際核對到的本機工作樹：
- Unified-AI-Project：HEAD d4159e2ba（2026-12-14），工作樹已有先前未提交的 RMT 修改；本文件新增於該工作樹，未 commit/push。
- Mainspace 本機 clone：HEAD 4de06cb（2026-12-10），乾淨；遠端權威文件已另行讀取，內容比本機 clone 新，故 Mainspace 狀態應以遠端 master 文件為準。
- ACQJ 本機文件稽核 clone：HEAD c7bbbf7（2026-12-11），乾淨；遠端 README、RESEARCH_CURRENT_STATUS 與 PILOT-10 規程已另行讀取。不要把 12-11 本機 clone 誤稱為遠端最新 HEAD。

遠端交叉核對依據：
- ACQJ README（blob SHA 9ab6c54edf179d3f983d9a743027b86e0919c222）。
- ACQJ records/RESEARCH_CURRENT_STATUS.md（blob SHA 36322f91ef38351a9331e626ce1283dbaa8f4586）。
- ACQJ PILOT-10 protocol（blob SHA 844f3c03822ee5e525750bd655858406fab3f994）。
- Mainspace README 與 plans/MAINSPACE_MASTER_EXECUTION_PLAN.md（遠端主分支內容；本次檢查的 master plan blob SHA 929095d556e2502cd842ca0be7d3df958fbca4ec）。

本次沒有核對 Gemini 提到的「1,096 題系統分 6.41/10、核心智能分 0.00/10」原始評分資料與完整計分規程，因此這兩個數字不納入本計畫的已證實基線。要採用它們，必須先找到原始資料、版本、分母、評分者、評分規則及可重算方式。



## 13. 路線收斂修訂：以 AI 互驗為預設，不以人力為前置條件（2026-12-14）

本節是本計畫的最新執行政策；若前文仍要求「至少兩位獨立人類評估者」才可繼續，該要求改為可選的外部效度加強項，不再是研究主線的阻塞條件。

### 13.1 核心原則

**預設流程：AI 產生 → 異源 AI 盲化互驗 → 機械規則檢查 → 分歧裁決 → 保留未決案例。**

人類不負責逐項標註、逐題評分或每輪核准。只有在下列情況才建立人工例外清單：
- 任務目標本身存在無法從封存材料消除的語義歧義；
- 不同評估模型在關鍵要求上持續分歧；
- 涉及高風險、安全、權利或真實世界不可逆後果；
- 研究結論準備對外宣稱，而該主張超出現有 AI 互驗與可機械驗證證據的範圍。

人工例外未處理時，案例標記為 unresolved，不阻止其他案例及研究階段繼續。

### 13.2 最小 AI 互驗配置

每個案例至少採用以下角色；可由現有可用模型擔任，不要求購買服務或建立複雜多代理框架：

1. **Producer**：執行任務並交付產物；不得擔任自己案例的最終裁判。
2. **Evaluator A**：只取得封存的原始目標 T、產物 A、必要上下文與評分規則；不知道 Producer 的自評、預期分數及其他評估者結論。
3. **Evaluator B**：使用不同模型家族或不同供應商／架構；取得相同證據包，獨立輸出逐要求判定與證據位置。
4. **Adjudicator**：只處理 A/B 分歧，檢查雙方引用的證據與規則；不得無證據地折衷成「都對」。若仍無法裁決，標記 unresolved。

資源不足時可以先跑 Producer + 一個異源 Evaluator，第二個 Evaluator 作抽樣覆核；但結果必須標為單評估器探索性資料，不得偽稱交叉驗證。

### 13.3 防止 AI 自我互相背書

- 優先選不同模型家族／供應商；同家族不同版本只能算弱異源。
- 評估者不得讀取 Producer 的推理、自評、提示詞內部草稿或其他評估者答案。
- 先凍結 T、Scoring Key、評估提示詞與模型版本；保存 SHA-256、時間、設定及原始輸出。
- 每個判定都必須引用 T 中的要求與 A 中可定位的證據；沒有證據就標 unsupported 或 unknown。
- 評估者只可判定可觀察的符合、缺失、矛盾、無法判定，不可替產物補做、替作者猜意圖。
- 使用固定的校準案例檢查評估者是否漏判／誤報；校準案例與正式封存案例分開。
- 分歧率、逐要求一致率、混淆矩陣及各類錯誤分別報告；這些稱為「AI 評估者間一致性」，不稱人類 IRR。
- 同一模型家族的共同偏誤無法靠多次投票消除；對外結論須明列模型同源性與共同失效風險。

### 13.4 ACQJ 主研究：AI 互驗版 GHACT

取消「必須先取得兩位人類評估者」的硬性依賴，改為：

1. 不擴大已盤點的 12 event rows／14 bounded T claims；先挑最多 3–4 個資訊量高、證據保存完整的案例。
2. 為每個案例封存同一份 evidence packet：原始 T、可確認的上下文、實際 A、時間／版本線索、不可用資訊及來源位置。
3. Evaluator A/B 分別重建 bounded T、描述 A，並按固定規則判定 aligned、gap_confirmed 或 unknown；另外逐項標記 omission、unsupported、contradiction、scope drift。
4. Adjudicator 對分歧逐項裁決；無證據解決者保留 unknown/unresolved，不得強迫二選一。
5. 以逐要求結果而非案例總分為主要資料；案例數與要求數分開作分母。3–4 個案例只屬機制與流程驗證，不宣稱母體成功率或普遍效度。
6. 先完成這一輪，再決定是否需要擴充案例；若 AI 評估者無法穩定重建 T 或 A，研究結果就是測量流程尚未可靠，而不是增加人類標註工作量。

### 13.5 PILOT-10：AI 評分與盲化互驗

PILOT-10 正式比較可以在無人類評估者情況下進行，但研究標籤必須明確為 AI-evaluated exploratory comparison，不得宣稱人類金標準或人類評估者信度。

- A/B/C 產物匿名化、隨機排序；評估者看不到組別名稱與 Producer 自評。
- 同一任務的三組產物交給相同評估器配置；評估者逐項對照同一份 T 與 Scoring Key。
- 先做固定校準集，再跑封存測試集；測試集不可用於修改提示詞或評分規則。
- 報告 A–B、B–C、A–C 三個比較，不只報 A–C；保留任務級配對資料與所有失敗案例。
- 主要結果是完成差變化及必要要求的命中／遺漏／誤報；成本、延遲、人工介入次數為次要結果。
- 若評估器對某類要求系統性偏好某組產物，須做反例與敏感度檢查，不得直接解讀成介入效果。

### 13.6 三條研究線如何使用 AI 互驗

| 研究線 | 可由機械方式驗證 | AI 互驗負責 | 不可由 AI 互驗單獨證明 |
|---|---|---|---|
| Unified-AI-Project | token logprob、候選排序、命中率、hash、條件與輸出一致性 | 檢查逐題答案是否符合封存事實、分類失敗型態、找出異常輸出 | 神經機制因果、泛化能力、統計顯著性 |
| ACQJ | T/A 對照欄位、必要項清單、證據位置、格式與計分規則 | 獨立重建 T/A、判斷完成差、找漏項與誤報、裁決分歧 | 人類評估者信度、真實使用者意圖的完整代表性 |
| Mainspace | 自動測試、API 契約、狀態轉移、權限拒絕、重啟測試 | 審查需求覆蓋、測試缺口、日誌與聲明是否矛盾 | 真實硬體安全、未測平台、實體斷電或惡意攻擊保證 |

### 13.7 精簡後的排程

| 順序 | 工作 | 放行條件 | 人力依賴 |
|---|---|---|---|
| A0 | 封存 T/A、模型、提示詞、規則與原始輸出 | 每個案例可重現、來源可定位 | 無 |
| A1 | 建立兩個異源 AI 評估提示詞與固定輸出格式 | 校準案例可被穩定解析；Producer 與 Evaluator 隔離 | 無 |
| A2 | ACQJ 3–4 案例 AI 互驗 | 逐要求結果、分歧及 unknown 全數保留 | 無 |
| A3 | PILOT-10 A/B/C 匿名盲評 smoke | 三組相同評分流程、測試集封存、無組別洩漏 | 無 |
| A4 | RMT 逐題輸出 AI 輔助錯誤分類 | 機械指標為主、AI 分類可追溯且不改原始數據 | 無 |
| A5 | Mainspace AI 覆蓋審查 + 自動測試 | 每個完成聲明連到測試與環境證據 | 無 |
| A6 | 分歧與高風險例外清單 | 只把無法機械或異源 AI 裁決者送人工；無人處理則 unresolved | 僅例外 |
| A7 | 各線獨立結論與限制 | AI 互驗結果不冒稱人類 IRR；跨線證據不互借 | 無 |

### 13.8 研究停止／回退條件

- 兩個評估器若在校準集上無法達到預先設定的逐要求一致性門檻，不進封存測試；先修規則或縮小可判定範圍。
- 評估者引用不存在的證據、洩漏組別、讀到 Producer 自評，該次評估作廢並保留紀錄。
- 評估者同意但與機械可驗證事實衝突時，以可重現的機械事實為準，並記錄 AI evaluator failure。
- 分歧無法解決時保留 unknown，不增加無止境的人工作業。
- 任何小樣本結果只作探索性／機制性結論；是否擴樣由結果與資源預算決定，不自動擴大。

> 本修訂的目標是讓研究在低人力條件下持續前進，而不是降低證據標準。降低的是人工逐項介入成本，不是對結論的要求。


### 13.9 對前文舊排程的直接替換

為避免執行時仍照舊規則等待人力，明確作以下替換：
- S6 的「至少完成獨立金標準審查」改為「完成固定校準集、異源 AI 評估提示詞與證據引用格式」。
- S7 的「獨立比較」改稱「AI 盲化互驗比較」；除非另有真人參與，報告不得使用 human inter-rater reliability 或 human gold-standard 的名稱。
- 第 6 節中「正式 PILOT-10 前」的人類評估者要求，改按 13.5 執行。
- 第 10 節第 3 項 ACQJ S6，改為建立 AI 評估者與校準集；第 7 項改為校準通過後執行 AI 盲化互驗，不等待人類評估者。
- 第 12.1 節所述「至少兩位真正獨立評估者」改為異源 AI Evaluator A/B；人類重評列為可選外部效度補充。
- 人類評估者有機會時可追加小規模對照，但不得因此延遲主線，也不得將 AI 一致性改稱人類信度。

## 14. v1.0 執行報告對照（2026-12-14）

> 使用者提供的「三專案 AI 互驗研究執行報告 v1.0」與本文件方向一致。本節只記錄差異與映射，不重複抄寫全文；衝突時以本文件 §13 的 AI 互驗政策為執行規則。

### 14.1 一致的部分

- 三條研究線各自獨立成立，不得互相背書（§1）。
- AI 互驗不以人力為前置條件；人工只處理無法裁決的例外（§13）。
- 不把高一致率當成高正確率；需要已知答案的校準案例（v1.0 §2.3）。
- 同一模型不同對話不算獨立模型證據；跨模型也不自動等於真實性（v1.0 §2.1，§13.3）。
- Teacher-forced 改善不等於自由生成成功；單項命中不等於整體通過。
- RMT Oracle 未啟用 read_address／hard_read 的方法修正（§2.1，v1.0 §A1）。

### 14.2 v1.0 階段與本文件階段的映射

| v1.0 階段 | 本文件階段 | 目前可執行狀態 |
|---|---|---|
| S0 三專案現況核對 | S0 基線凍結 | CPU，可執行 |
| S1 統一 AI 互驗規格 | §13（政策已定）＋ ACQJ S6 | CPU，可執行 |
| S2 RMT 量測契約修正 | S1 RMT 量測閉合 | CPU 部分完成（見 §4 表） |
| S3 ACQJ AI 互驗案例 | S6＋§13.4 | CPU，可執行 |
| S4 Mainspace 自動化測試盤點 | S8 Mainspace 收斂 | CPU，可執行 |
| S5 RMT 單事實候選值排序 | S4 RMT 單事實辨識性 | WAIT（XPU 閘門） |
| S6 RMT 單事實自由生成 | S4 | WAIT（XPU 閘門） |
| S7 ACQJ 多模型互驗 | S7 ACQJ AI 互驗比較 | 等 S6 校準通過 |
| S8 Mainspace 自動化驗收 | S8 | CPU 優先 |
| S9 RMT 多事實尋址 | S5 RMT 多事實／尋址 | WAIT S4（XPU 閘門） |
| S10 三專案成果審查 | S10 對外研究結論 | 最後 |

### 14.3 本輪新增的 RMT Oracle 控制臂（CPU-only，已完成程式）

`scripts/probe_rmt_oracle_decode.py` 現在一次執行下列分臂，每臂逐題記錄 `nonzero_slots`、`state_norm`、`state_norm_ratio_vs_full`：

| 臂 | 操作 | 回答什麼 | 已知限制 |
|---|---|---|---|
| zero_memory | 全零狀態 | 無記憶基準 | 無 |
| full_memory | 原始四槽 | 完整狀態基準 | 不隔離槽位 |
| oracle_raw | 正確槽保留、其餘歸零 | 單槽遮罩 | 訊號量級剩 1/slots；歸零輸入 OOD |
| oracle_repeat | 正確槽複製到四槽 | 保留資訊內容、增加非零位置 | 位置分布與相關性改變，非完美等價 |
| oracle_scale | 正確槽保留並乘 slots | 量級匹配後的單槽讀取 | 只匹配範數，不匹配方向 |
| random_slot | 確定性的錯誤槽（絕不等於正確槽） | 正確槽是否優於任意槽 | 每臂記錄保留槽位 |

`random_slot` 只在 slots > 1 時執行。manifest 另記錄 `read_architecture`（本 probe 為 read_address=False、hard_read=False）與各臂定義。歷史 JSON 不覆寫；每臂獨立輸出檔。

### 14.4 v1.0 的其餘細化（尚未落地）

- ACQJ Task Packet 六欄位（Target／Required／Expected／Evidence／Scoring Key／Adversarial）與三層評估（客觀／語義／整體完成差）。
- 評估者指標表：一致率、已知案例準確率、誤報率、漏報率、未知拒判率、重複執行穩定度。
- Mainspace 每項測試的七種條件（正常、無效輸入、權限不足、重複請求、中途終止、資料損壞、重啟後狀態）。
- RMT A5 通過條件（候選排序優於 zero、穩定、無洩漏、可重現正向生成提升；多事實時尋址優於 random_slot）。

這些屬於各線的下一批 CPU 工作，不得以「已寫進計畫」代替執行。

### 14.5 XPU 閘門現況（2026-12-14 再次量測）

- PID 292520 仍在執行（同一 `train_qwen_rmt_gate.py ... --empty-init mem --readout-head` 命令），約 5 小時、100% CPU。
- 可用 RAM 約 3.9 GiB（門檻 6 GiB）；swap 已用約 9.9 GiB。
- XPU 輕量檢查：`torch.xpu.is_available()=True`。
- **判定：PASS（2026-12-14 第三輪）。** PID 292520 已由使用者停止；可用 RAM 11 GiB、swap 0 B、XPU 可用。不殺程序、不重啟裝置的前提已無需處理；P2 已按預註冊執行。

## 15. ACQJ S6 準備檢查（2026-12-14）

> 本機位置（2026-12-14 確認）：`/home/cxuo/文件/AI-Experiments/ACQJ-doc-audit-2026-12-11`（git clone，HEAD c7bbbf7，乾淨）與 `ACQJ-PILOT-10`（只有 `runs/` 與 local key，不是 git repo）。Mainspace 為 `/home/cxuo/文件/GitHub/主空間作業系統`（HEAD 4de06cb）。媒體碟只有模型、Steam 與 swapfile。
> 只讀檢查；未修改 ACQJ 任何檔案。

### 15.1 已具備

- 三組條件定義與共同執行邊界（288-byte envelope，含 SHA-256）。
- B 組凍結候選文字（SHA-256 `ad40da83…`，1,143 bytes）。
- C 組主提示詞抽取檔（`0.1.1-draft`，SHA-256 `c342bfb6…`，12,886 bytes）。
- Task Packet 與 Scoring Key 分開存放（10 組開發案例：Q7M4、L2V9、P8C3、T5R1、N6K2、R4J8、K8P1、X3D7、A9W2、M5Q6）。
- 評分手冊（358 行）、Scoring Key 原子性稽核、內部審查筆記、claim coding 演練。

### 15.2 缺口（依凍結登錄表 §5 與開發集 README，照實記錄）

| 項目 | 狀態 | 影響 |
|---|---|---|
| B 組獨立審查 | 未完成 | 提示詞不得稱為已凍結 |
| C 組正式凍結 | 未完成（檔名仍為 draft） | B–C 比較不得視為最終條件 |
| 三組執行環境一致性測試 | 未完成 | 跨臂差異可能來自環境 |
| 隨機化程序 | 未完成 | 執行順序偏誤未控制 |
| 封存任務集 | **未建立** | 無盲測資料；目前只有開發集 |
| 開發集能否當盲測 | **不能** | README 明言來源案例已在 PILOT-01／01B／08 曝光 |
| 校準／已知答案案例 | **未找到**（評分手冊無 calibration 段落） | 無法量評估者誤報／漏報／未知拒判；v1.0 §2.3 要求 |
| 獨立評估者 | 未到位 | 只能標示為 non-independent／exploratory |
| 模型、量化、llama.cpp build、context、GPU offload 凍結 | 未完成（登錄表 §7 列 5 項待決） | run 不可重建 |

### 15.3 下一步（CPU，未執行）

1. 建最小校準集：明確通過／明確失敗／部分完成／缺必要條件／矛盾／誘導誤判／證據不足 → 每類至少 1 例，含預期判定。
2. 以校準集試跑評分手冊，量一致率、誤報率、漏報率、未知拒判率、重複穩定度。
3. B/C 獨立審查與環境一致性測試（可由 AI 評估者執行，須記錄角色與限制）。
4. 封存測試集只能來自**未曝光的新案例**；不得把開發集改標為封存集。
5. 評估者配置需至少兩個異源模型家族；目前本機只有 Qwen3-4B 執行環境，跨家族評估者尚未建立。

在 1–5 完成前，S7 不得啟動，也不得宣稱 AI 互驗信度。

