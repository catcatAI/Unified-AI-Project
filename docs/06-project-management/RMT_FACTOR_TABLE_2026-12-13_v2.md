<!--
  FILE_PATH: docs/06-project-management/RMT_FACTOR_TABLE_2026-12-13_v2.md
  FILE_TYPE: research synthesis / validation register
  PURPOSE: 修正舊因子表的比較錯誤，整合歷史證據，列出真正尚待驗證的項目
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# RMT 因子與待驗證總表 v2（2026-12-13）

> **本版取代 RMT_FACTOR_TABLE_2026-12-13.md 作為目前研究判讀入口；舊版保留作歷史紀錄，不再沿用其方案排序與線性組合結論。**
>
> 本版不要求重跑已完成的歷史實驗。工作順序是：先修正歷史資料的分類、比較口徑與程式狀態描述；再把真正未知的機制列成新的待驗證項目。只有新假設、新架構或現有證據無法回答的問題，才建立新實驗。
>
> 對外分數維持：**core 0.00／adapted 4.94／system 6.41**。本表不改分數定義，也不把 RMT 指標轉換成核心智能分數。

## 0. 本版裁決摘要

1. **不重跑歷史實驗。** 已有預登記、報告與結果者，保留原始結果；先做文件與程式證據核對。
2. **舊版因子表的跨 lineage 加總、強弱標籤與相關性結論不成立。** 不同 adapter、訓練目標、探針與分母不能直接混算。
3. **R1/R2/R4/R6/CORR 是端到端答案指標，不是純粹的記憶容量指標。** 讀取 top-1 正確不等於答案可解碼；R4 也同時受寫入、混合讀出、語言解碼及題目集合影響。
4. **目前最有價值的已知架構候選是 two-tier（hot 2＋retrieval 2），但更正仍未解決。** 已報告 R1 27／R2 26／R4 22／R6 13／CORR 2；這不是完成方案。
5. **「相似度 key＝事實身分」已被現有幾何證據否定。** 下一輪應研究明確身分／版本關係，而不是繼續調相似度門檻。
6. **最新程式已在新 session 初始化時清空 slot_keys／slot_lru。** 舊報告中「新 session 不重置」的描述已過時；但這些仍是 model instance 的 module buffer，交錯／並行 session 是否互相污染仍未解決。
7. **非線性投影 B6 必須獨立列為 addressing probe。** 它不是 R1/R4/CORR 同一量尺的 RMT 因子，不可混入同一強度排序。
8. **職務連續性目前不可裁決。** 三版 probe 的 history 可解性最高 39/60（65%），低於預設 80%；不能把 B_state 低分解讀為 state 沒有職務資訊。

## 1. 證據與比較規則

### 1.1 指標口徑

| 指標 | 本研究中的意思 | 目前主要分母 | 注意事項 |
| --- | --- | --- | --- |
| R1 | 寫入一筆後立即回想 | 30 | 答案命中，不等於純保存量 |
| R2 | 寫入一筆、經少量其他寫入後回想 | 30 | 受干擾與讀出共同影響 |
| R4 | 多筆寫入後回想目標事實 | 30 | 同時受共存、讀出、解碼與集合外答案影響 |
| R6 | 更多寫入後回想 | 30 | 不能與 R4 視為同一難度 |
| CORR | 寫入舊值、再更正，查詢新值 | 30 | 必須同時記錄 old/new/neither，不可只報命中 |
| out-of-set | 答案不在該題教過的候選集合 | 30 | 是解碼凝聚度，不等同事實遺忘 |
| read-address top-1 | 讀取權重最高的 slot 是否為目標 slot | 30 | 定址命中不代表內容已可解碼 |
| addressing retell/query | 離線投影在重述／查詢任務的命中率 | 依該 probe（120、240 等） | 與 R1/R4/CORR 不同資料集、分母與任務，不得直接合併 |

所有新報告必須同時寫出 **x/n、比例、seed、adapter/base hash、程式版本、完整 CLI/config**。歷史報告缺少的欄位標成「未記錄」，不可推測補值。

### 1.2 可比較性分級

| 等級 | 定義 | 可作何種結論 |
| --- | --- | --- |
| C0：同設定直接對照 | 同 adapter、同題、同 seed、同 probe、只改一個預先登記因素 | 可描述該因素在此條件下的差異 |
| C1：同 lineage、但多個因素改變 | 起點相同，訓練／推論條件有多項改動 | 只能描述配置結果，不能歸因單一因素 |
| C2：跨 lineage／跨 adapter | 起點權重或訓練歷史不同 | 不得計算因子 Δ；只作候選能力參照 |
| C3：跨 probe／跨分母 | 任務、題目、指標或分母不同 | 分開呈現，不得進同一排名 |

**強／中／弱標籤暫停使用。** 單次 30 題結果的差異先報 x/n 與 pp，不把 20pp 門檻包裝成統計顯著性。只有 C0 對照且有適當不確定性估計，才可重新討論效果強度。

## 2. 歷史實驗總表（保留結果，不重跑）

### 2.1 RMT 寫入、讀出與訓練目標

| ID | 歷史配置／機制 | 已報告結果（/30） | 可比較性 | 歷史判讀 | 本版處理 |
| --- | --- | --- | --- | --- | --- |
| H01 | round-robin＋empty_init=mem 基線 | R1 27／R2 27／R4 25／R6 10／CORR 1／R4 out 14 | 基準配置 | 多筆共存可達標；更正與集合外答案差 | 保留為主要參照，不稱為完整解法 |
| H02 | content addressing（歷史未訓練 proj key） | 現行程式舊重跑 R1 0／R4 1；後續診斷發現 key 無梯度路徑 | C1/C2，歷史程式路徑不同 | 不能據此宣稱 content addressing 原理失敗；該實作的 key 未受訓練 | 列為實作缺陷證據，不再重跑同一舊實驗 |
| H03 | read-address 500 步 | R1 15／R2 4／R4 4／R6 3／CORR 4；top-1 各項 30/30 | read-address lineage | slot 選擇可命中，但答案仍不可可靠解碼 | 保留為定址與值解碼分離的證據 |
| H04 | read-address 1500 步 | R1 14／R2 11／R4 7／R6 10／CORR 4 | 同 H03 lineage | 多筆隨訓練改善，單筆與更正仍不足 | 保留；不把步數增加視為解法 |
| H05 | hard read（top-1 only） | R1 5／R2 3／R4 4／R6 3／CORR 0 | H03 lineage | 單槽讀取破壞答案表現 | 支持目前讀出需要混合；不推廣為所有架構的普遍定律 |
| H06 | aux(bank) | R1 29／R2 11／R4 5／R6 5／CORR 3 | read-address v3 lineage | 單筆重建變好，多筆受損 | 保留為目標函數造成取捨的證據 |
| H07 | aux(write) | R1 6／R2 7／R4 8／R6 5／CORR 6 | 與 H06 同起點的對照 | 多筆／更正略好，但單筆崩落 | 保留；不可說它解決更正 |
| H08 | 位置重排（最新在前） | R1 27／R2 26／R4 25／R6 12／CORR 2（舊值 24、新值 2） | 基線 lineage | 位置偏置不足以解釋舊值勝出 | 排除「只改 slot 順序」這個簡單假設 |
| H09 | 年齡向量加入內容 | R1 6／R2 7／R4 9／R6 12／CORR 4 | 基線 lineage | 內容與時間訊號競爭，破壞多筆 | 不再把年齡直接塞進內容向量 |
| H10 | 年齡進讀取位址 key（version_read） | R1 12／R2 6／R4 4／R6 6／CORR 4；old 14／new 4 | 基線 adapter 起點，500 步 | 舊值勝出減少，但多筆共存崩落 | 排除目前這種「年齡 embedding 改 softmax 權重」形式 |
| H11 | version_top1（只讀最新） | R1 7／R2 0／R4 2／R6 0／CORR 0 | 兩層記憶前置條件的診斷 | 單讀最新無法解碼 | 不等同外部取回式 two-tier 失敗 |
| H12 | slot dropout／masked-read 訓練 | 正常讀取 R1 21／R2 19／R4 12／R6 8／CORR 6／out 27；只讀最新 R1 2／R4 0／CORR 1 | 基線 adapter、500 步 | 部分讀取訓練未通過回歸門；只讀最新仍失敗 | 排除目前 p=0.5 形式；不重跑 |
| H13 | two-tier（hot 2＋retrieval 2） | R1 27／R2 26／R4 22／R6 13／CORR 2；舊值 25 | 基線 lineage 的新架構原型 | 保住單筆／多筆，但更正仍弱 | 保留為目前主要架構候選 |
| H14 | two-tier＋store 去重 | CORR 1；舊值 26（其他指標沿用 H13 報告） | H13 的去重變體 | 去重未改善更正；兩版本仍可能留在 hot slots | 不把去重當作已證實有效因子 |
| H15 | 時態槽＋FIFO（label_dims=1） | R1 26／R2 6／R4 4／R6 4／CORR 4；R4 out 13 | 基線 adapter 推論期 | 單筆近乎保留，多筆受損 | 排除目前把時間標籤佔用內容維度＋FIFO 的形式 |
| H16 | 相似度命中覆寫 | R1 29／R2 6／R4 3／R6 4／CORR 5；key 誤命中 27/30 | 基線 lineage | 更正有改善但多筆嚴重崩落；key 幾何無法區分更正與無關事實 | 排除相似度直接充當事實身分 |
| H17 | 唯讀提問／content key A/B | 結果與起點逐項相同或在波動內 | 基線舊 adapter lineage | 該組開關沒有形成可辨識改善 | 保留為無正向證據；不把「無效」推廣至其他架構 |

### 2.2 獨立 addressing probe（不得混入 RMT 因子分數）

| ID | 方法 | 已報告結果 | 可比較性 | 判讀 | 待處理 |
| --- | --- | --- | --- | --- | --- |
| A01 | raw／中心化 mean、last key | raw mean 重述 73/120、查詢 53/120；mean_c 重述 69/120、查詢 53/120 | C3 | 舊文件曾引用的 90/120 等數字不可重現，已更正 | 只保留可重現值與更正註記 |
| A02 | 線性投影 rank-16 | 60-session LOSO：重述 0.863、查詢 0.792 | 與 A03 同 addressing probe | 查詢有提升但未達穩健門檻 | 作為 A03 對照 |
| A03 | MLP-256 非線性投影 | 60-session LOSO：重述 0.900、查詢 0.825、跨事實 cos -0.003；bootstrap 重述 [0.871,0.929]、查詢 [0.783,0.863] | C0/C1（依該預登記） | 查詢端下界高於 0.75；重述端下界低於 0.90，故只有查詢端穩健 | 待驗證跨 entity／新措辭泛化；不可直接宣稱寫入端與讀取端都已解決 |

## 3. 舊版總表需要撤回或修正的結論

| 舊版說法／缺漏 | 問題 | v2 裁決 |
| --- | --- | --- |
| 以「強／中／弱」描述所有因子 | 把單次樣本差異當作穩定效果，且部分比較跨 lineage | 全面撤下強度標籤；改用 C0–C3 可比較性 |
| B1 read-address 的 R1 +47pp | 對照引用歷史 slots4 R1=0，並非同設定直接對照；且歷史重現後基線為 27 | 不得列為單一因子的正向效果 |
| B6 非線性投影列入 RMT 因子表 | 它是離線 addressing probe，資料、分母、任務都不同 | 移至獨立 addressing 表 |
| CORR 與 R1/R4「負相關」 | 樣本少、配置異質、不是完整因子設計，不能推論統計或普遍相關 | 撤回；只描述各配置的取捨 |
| 「因子空間退化」／「任何線性組合都無法改善」 | 未完成 factorial design，且架構交互作用未測 | 撤回；改列為尚未回答的架構問題 |
| A6/A7 同時作為因子與組合預測 | 尚未有完整結果，預測區間與門檻並不相容 | 標記未完成；不得先排第一名 |
| 表中遺漏 version_top1、masked-read、two-tier、temporal FIFO | 最新歷史實驗未進總表，造成研究結論不完整 | 已納入 §2 |
| 把 slot_keys／slot_lru 描述為新 session 完全不重置 | 現行程式在 state=None 時會清空兩者；舊描述已過時 | 修正為「序列新 session 有重置；交錯／並行 session 仍有共享風險」 |
| 把職務 probe 的 B_state 低分解讀為 state 不具職務 | history 對照可解性最高僅 65%，低於 80% 門檻 | 維持 probe_not_solvable，不裁決 state 能力 |
| 將 two-tier 去重視為已解版本問題 | 去重只處理 retrieval 候選；hot slots 內仍可同時保留新舊版本 | 明確拆開 hot-set 版本衝突與 retrieval-store 去重 |

## 4. 目前可成立的研究結論

### 4.1 已有證據支持

- round-robin＋empty_init=mem 曾在目前 probe 中達到 R1 27／R2 27／R4 25；所以單筆與多筆共存不是這個任務設定下的基本不可能。
- 讀取 top-1 可正確，但答案仍錯；因此 slot 選擇與值的可解碼性是不同問題。
- hard top-1、version_top1 均大幅退步；目前模型依賴多槽混合讀出。
- aux(bank) 與 aux(write) 分別偏向不同任務，未同時通過既定門檻。
- two-tier hot2＋retrieval2 是目前保住 R1/R4 的候選，但 CORR=2，仍未解決版本更正。
- hidden mean／MLP key 的更正與無關事實相似度幾乎無差，故不能把相似度直接當成穩健事實身分。
- 目前職務連續性 probe 不可裁決；addressing projection 的查詢端證據比重述端穩健。

### 4.2 尚不能成立

- 不能宣稱 CORR 與 R4/R1 存在普遍負相關。
- 不能宣稱記憶容量是主要瓶頸，或已排除容量因素。
- 不能宣稱 two-tier 已證明可支援長期記憶；目前只是在小型、固定題型上的原型結果。
- 不能宣稱 MLP-256 已解決通用事實身分辨識。
- 不能由 RMT 結果推論持續性人格、職務連續性、跨模型個體連續性或 SNN 原生學習。
- 不能把 adapted/system 分數當成 core score 的替代。

## 5. 新版待驗證項目總表

> 下列項目不是要求重跑舊實驗。每項只針對尚未被歷史證據回答的新問題；先做靜態核對與設計，再決定是否需要新實驗。

| ID | 優先級 | 待驗證問題 | 現有證據／問題定位 | 要驗證的假設 | 最低驗收條件 | 停止／否證條件 | 狀態 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V0 | P0 | 歷史證據索引與數值口徑是否一致？ | 總表、prereg、open_research_tasks.json 有遺漏與舊描述；部分原始 JSON 未入版控 | 每個歷史數字都能唯一追到 prereg、報告、config、adapter/base 識別資訊 | 建立「數字→報告→預登記→config/hash」索引；缺項明確標 unknown；不重跑 | 找不到來源的數字不得進正式結論 | 待整理（文件核對，不是實驗） |
| V1 | P0 | session 狀態是否真正隔離？ | slot_keys／slot_lru 在 state=None 時清空，但仍是 model instance buffer；two-tier external、hot IDs、write counters 也需檢查生命週期 | 交錯／並行 session 不會互相污染 slot 地址、LRU、外部記憶或寫入順序 | 靜態追蹤所有可變狀態的 owner/lifetime；設計 session interleave 測試；狀態應隨 session state 或明確 session store 管理 | 任一 session 的操作可改變另一 session 的後續讀寫，即判失敗 | 待驗證（先程式審查） |
| V2 | P1 | two-tier 的 hot/retrieval 配置邊界在哪裡？ | hot2＋retrieval2：27/26/22/13/CORR2；hot1／hot1+dedup 的 A6/A7 在舊表仍列跑中，結果未在可見總表完整登錄 | hot 容量、retrieval 容量與 dedup 各自作用不同；是否存在不犧牲 R4 的可行配置 | 先核對 A6/A7 是否已有產物；若未完成，才為 hot×dedup 建完整 2×2 預登記，報告全部 R 指標、CORR old/new/neither、out-of-set | 若任何配置只提高 CORR 卻使 R1<24 或 R4<20，不能列為目標配置 | 部分有證據；因子格待核 |
| V3 | P1 | 事實身分與版本能否分離表示？ | 相似度 key 對更正／無關事實 gap 約 -0.005／+0.001；命中覆寫誤命中 27/30；時間／位置訊號均未解決 | identity 應由獨立、可持續的關係標識承擔；version、supersedes、valid-time 不應由 cosine 相似度猜測 | 先定義 fact identity、version、supersedes、valid-time、source/confidence 的最小資料契約；再設計能區分「同一事實更正」與「相似但不同事實」的架構 | 若只能靠語意相似度閾值判定身份，或更正會覆寫無關事實，否證 | 尚未設計 |
| V4 | P1 | 新舊版本與多筆事實能否同時被正確讀出？ | two-tier 保住 R4 22 但 CORR 2；hot slots 內新舊版本仍可能共存；版本過濾主要作用於 retrieval | 讀出需先識別事實，再按查詢時間／版本語意選值；不可全域只取最新或硬 top-1 | 新架構在固定驗收集同時達 R1≥24、R4≥20、CORR≥15，並報 old/new/neither 與 out-of-set；結果須有獨立驗證集 | 任一指標靠犧牲另一指標達成，或只在訓練題有效，均不通過 | 尚未設計 |
| V5 | P2 | 值端如何在不破壞混合讀出的前提下提高可解碼性？ | hard read、version_top1 失敗；aux(bank)/aux(write) 各有取捨；讀取 top-1 正確但答案錯 | 可分離 readout／copy head／slot-conditioned reconstruction 或其他結構，可能比改 softmax 權重有效 | 先提出至少兩個機制不同的架構假設及其可區分預測；只選一個最小新設計進行預登記 | 只改 loss 權重、只調溫度或只加旗標而無可區分預測，不啟動 | 尚未設計 |
| V6 | P2 | MLP-256 addressing 是否能泛化到未見 entity 與新措辭？ | 查詢 bootstrap 下界 0.783；重述下界 0.871 未達 0.90；既有 distance pool 可能共享 entity | 查詢端增益不是 entity/session 洩漏或有限候選集記憶 | 以 entity-disjoint 與 paraphrase-disjoint 的評測切分，先凍結資料，再報 bootstrap／shuffle 對照 | 新切分下查詢或重述低於既定門檻，則限縮為資料集內讀出結果 | 尚未驗證 |
| V7 | P2 | 職務連續性 probe 是否能先證明題目可解？ | history 最高 39/60（65%），未達 80%；三版都 probe_not_solvable | 先建立可解性充分的 history 上限，再測 state 是否能維持角色、承諾、期限與後續行動 | probe 的 history-only 臂先達預登記可解性門檻；再比較 state 臂與公平控制，題目涵蓋角色、承諾、修訂、閒置後續接 | history-only 未達門檻，停止解讀 state 臂；不得再把低分歸因 state | 尚未驗證 |
| V8 | P3 | 狀態容器是否能跨程序／跨模型保留語意，而不只是 bytes/codebook？ | codebook 可隨容器匯出；seen 30/30、unseen 0/30 | 新模型能理解未見組合，而非只解碼已見 hash | 新模型對 unseen 組合達既定讀出門檻，且與原模型差距受控；區分序列化完整與語意理解 | 只證明 tensor/codebook 可載入，不算跨模型連續性 | 未完成 |
| V9 | Decision | core score 0.00 的定義與通過路徑 | 改裝分 4.94、system 6.41；核心正式路徑仍未通過 | 只有官方凍結 benchmark 中由核心本身產生且正確的結果，才可能改變 core score | 由人明確裁決定義與評分口徑；不得由 RMT 指標代替 | 若答案只經 adapter/state 或外部資料產生，不計核心分 | 人工決策，非 RMT 實驗 |

## 6. 研究執行順序

| 順序 | 工作 | 為何先做 | 產物 |
| --- | --- | --- | --- |
| 1 | V0：歷史證據索引與口徑修正 | 避免錯誤比較繼續污染研究方向；不需要重跑 | evidence index、修正後任務簿 |
| 2 | V1：session 狀態生命週期審查 | 若狀態隔離錯誤，後續所有持續性測試都可能失真 | 狀態所有權表、必要的隔離測試規格 |
| 3 | V2：核對 two-tier 因子格是否已有完整產物 | 避免重複研究已完成項目 | A6/A7 結果索引或明確缺口 |
| 4 | V3＋V4：定義 identity/version 契約與新架構 | 這是更正問題的根因方向，不是再調相似度 | 架構規格、反例集、預登記 |
| 5 | V5：選擇值端讀出機制 | 需以 V3/V4 的身分語意為條件，避免孤立調參 | 單一新架構實驗 |
| 6 | V6/V7/V8：泛化、職務與跨模型驗證 | 在基本事實身分／讀出成立後才有可解釋性 | 新 probe 與獨立驗證報告 |
| 7 | V9：核心分定義裁決 | 與 RMT 技術研究分離 | 決策紀錄 |

## 7. 本輪明確不做

- 不重跑 round-robin、read-address、hard-read、aux、masked-read、version-read、temporal FIFO 等已完成歷史實驗。
- 不為了讓表格好看而重算或改寫歷史結果；若發現來源錯誤，新增更正註記並保留原值。
- 不再做單純相似度閾值、slot 排序、年齡加內容、只讀最新等已被歷史證據否定的變體。
- 不把 A6/A7 的預測當成結果，也不先假設它們優於 two-tier hot2。
- 不把 addressing projection、duty continuity、cross-model portability 混成 RMT 的單一分數。
- 不把 core/adapted/system 三類分數混算。

## 8. 文件與證據缺口

以下是現有文件指出、但不應透過重跑舊實驗解決的缺口：

1. 原始 data/intelligence_reports/*.json 多數未入版控；正式研究包需要保存可公開的原始輸出、config、hash 與必要摘要。若因體積或隱私不能入版控，至少提供穩定 artifact、checksum 與可取得位置。
2. open_research_tasks.json 的 current/evidence/why_open/done_when 有些已落後於最新報告；必須以本表的研究範圍更新，不得保留舊 current 造成假進度。
3. RMT_NEXT_RESEARCH_PLAN_2026-12-12.md 的「P0 重現基線」已完成，且歷史差異已定位到 empty_init/config；不可再把「基線不可信」當成目前待辦。
4. 程式註解、預登記與總表需統一 session 狀態生命週期描述：state=None 的序列新 session 會清空 slot_keys／slot_lru，但 model instance buffers 仍可能使交錯 session 互相影響。
5. A6/A7 若已有執行產物，應補入歷史表並更新 V2；若沒有，才保留為待驗證，不得沿用「跑中」作為永久狀態。

## 9. 歷史實驗方法問題與條件錯置清單

> 本節依歷史預登記、實驗描述與目前可見程式靜態檢查整理；**不重跑實驗**。這裡的「有問題」不是指結果不理想，而是指實驗條件不能支持原本想回答的問題，或程式實際執行的操作與文字描述不一致。原始分數保留，但結論範圍必須收窄。

### 9.1 已確認的問題

| ID | 涉及實驗 | 問題類型 | 從描述／程式找到的問題 | 對歷史結果的影響 | 本版處理 |
| --- | --- | --- | --- | --- | --- |
| E01 | H02：未訓練 projection key 的 content addressing | **實作／方法失效** | 歷史 key 沒有有效梯度路徑，模型沒有真正學到該定址方式 | R1 0／R4 1 不能用來否定 content addressing 原理，也不能與已訓練 key 方法作公平比較 | 保留數值，但標記為「未形成有效處置」；不作原理反證 |
| E02 | `probe_state_accumulation.py` 的歷史 R1/R2/R4/R6/CORR 探針 | **測量污染** | `ask()` 在每個自回歸 token 都呼叫 `rmt(..., state)`，預設 `write=True`。即使回傳 state 被丟棄，`slot_keys`／`slot_lru` 等 in-place metadata 仍可能被改動；因此一次提問不只是讀取，還可能反覆改變後續定址狀態 | 歷史數字測到的是「寫入＋會改 metadata 的逐 token 提問」整體流程，不是純唯讀回想；不能把所有失敗都歸因於記憶保存或讀取本身 | 保留為歷史端到端流程結果；凡涉及純讀取／記憶衰退的結論均降級。readonly A/B 已做過，不要求重跑 |
| E03 | `probe_state_accumulation.py` 的 R2/R4/R6「無關事實寫入」 | **資料生成錯置** | 無關事實字串中的屬性與值，是由兩次獨立的 `rng.choice(attrs)` 抽取；值可能來自另一個屬性。例如把「顏色」配上原本屬於「職業」的值 | 所謂 unrelated writes 並非全部語意有效的事實；它們可能額外製造格式／型別不一致的干擾。R2/R4/R6 不再是乾淨的「有效無關事實干擾量」測量 | 原始分數保留，但標為「混有無效屬性—值配對的干擾探針」；不得用它精確估計正常事實寫入的干擾成本 |
| E04 | H12：masked-read → version_top1 | **處置與主張不對齊** | 訓練時每個 slot 以隨機機率遮蔽，沒有特別保證「最新 slot 保留、較舊 slot 遮蔽」；推論時卻用 `version_top1` 固定只讀最新 slot | 這不是對「只留最新」的公平訓練。結果能證明此隨機 slot-dropout 訓練後，模型仍不適應固定 latest-only 讀取；不能證明已充分訓練過 latest-only 架構仍然失敗 | 保留 masked-read 的回歸結果；撤回「已公平檢驗只留最新」的強說法。若未來要測 latest-only，須以明確保留最新的訓練遮罩另立新設計 |
| E05 | H15：時態槽＋FIFO | **多因素混淆** | 與 round-robin 基線相比，同時改了 slot 規則（FIFO）及內容維度配置（label_dims=1）；沒有把 FIFO-only、label-only 分開 | R4 25→4 是這個組合配置的退步，不能單獨歸因於時間標籤佔用一維，也不能單獨歸因於 FIFO | 結果只保留為「FIFO＋1 維標籤組合未通過」；文件中「標籤干擾注意力」只列為猜測，不作已證實機制 |
| E06 | H06：aux(bank) | **目標／來源不匹配** | loss 將所有 slot 的平均表示 `pooled`，拿去重建最後一次寫入的 `hs_write`。來源是整個 bank，目標卻是單一最後寫入區塊 | 單筆改善、多筆退步可能部分是目標函數本身偏向最後寫入，而不是「輔助重建」這個大方向必然如此 | 保留為此特定目標形式的結果；不得推廣為所有 bank reconstruction 都會犧牲多筆 |
| E07 | E02 的歷史臂與 slots=1 的 sweet／gate 報告比較 | **對照組不匹配** | READ_ONLY_ASK 預登記已註明，slots=4 歷史臂與 `state_accumulation.json` 的 sweet、slots=1 並非同一 adapter | 兩份報告的分數差不能當成同一條件的重現差或模型退化量 | 不作跨 adapter 的數值差歸因；只能各自描述 |
| E08 | `train_multiwrite.py --packed`（若該模式曾用於正式結果） | **訓練／評估分布不匹配** | `packed` 把多筆事實合併成單一教學回合；一般 Rk probe 則逐回合寫入多筆事實。兩者的寫入邊界、上下文與 state 更新次數不同 | packed 模式的結果不能直接回答「逐回合累積多筆事實」是否改善 | 先查正式產物的 config；若 packed=true，將結果限定為單回合多事實輸入，不併入 sequential-write 結論。若無正式產物，標為條件風險，不宣稱已發生 |

### 9.2 有方法限制，但不應直接判成做錯

| ID | 涉及實驗 | 限制 | 可以說什麼 | 不可以說什麼 |
| --- | --- | --- | --- | --- |
| L01 | H03/H04 read-address | 500／1500 步及其 adapter lineage 不同；訓練步數不是唯一變因時，不能把兩次結果視為乾淨的 dose-response | 兩個已報告配置各自的端到端結果，以及 top-1 定址與答案解碼的差異 | 不能把差異全部歸因於多訓練 1000 步 |
| L02 | H03 read-address top-1 30/30 | top-1 命中率與答案正確率是不同終點 | 定址器能選到標記的目標 slot | 不能說記憶內容完整、無損或可正確回答 |
| L03 | H06/H07 aux 兩種目標 | 起點相同，但目標函數與梯度路徑不同；每種僅單次小樣本結果 | 兩種具體 loss 形式在該設定下呈現不同取捨 | 不能由兩個點宣稱整個 aux 方法存在固定的「取捨曲線」或普遍規律 |
| L04 | H12 masked-read | 單一 dropout 機率、單一訓練 run、單一 adapter | 該次 p=0.5 配置沒有通過回歸門 | 不能推廣為所有部分讀取訓練均不可行 |
| L05 | H15 temporal slots | 實驗 1 是推論期組合測試，且未達進入實驗 2 的門檻 | 該組合在現有 adapter 上造成嚴重多筆退步，依預登記停止訓練 | 不能宣稱模型已學會／學不會使用時間標籤，因為實驗 2 根本未執行 |
| L06 | A01–A03 addressing projection | 離線資料集與 RMT 端到端記憶任務不同；MLP-256 的 bootstrap 區間只覆蓋該 probe | 該 addressing probe 的查詢／重述表現 | 不能把它當成 RMT 的寫入、保存、版本更正或長期記憶成功率 |

### 9.3 對舊結論的必要修正

1. **H02 不算有效的 content-addressing 原理測試。** 它測到的是未訓練 key 的失效實作。
2. **Rk 不再被描述為純粹的「有效無關事實寫入干擾」。** 探針資料生成有屬性和值獨立抽樣問題，而且提問流程本身可能改動 metadata。
3. **H12 不足以裁決 latest-only 記憶架構。** 隨機 slot dropout 並未訓練「永遠保留最新」這個特定讀取政策。
4. **H15 只能裁決 FIFO＋label_dims=1 的組合。** 無法拆出 FIFO 與標籤維度各自的因果效果。
5. **H06 只能裁決 pooled-bank-to-last-write 這個特定重建目標。** 不代表其他重建目標必然失敗。
6. **任何跨 adapter 的歷史分數差都不得當成重現誤差或因子效果。**

### 9.4 不重跑歷史實驗的處理原則

- 不為了修正上述缺陷而重跑舊實驗；原始分數、原始報告與原始程式保留。
- 若日後研究問題仍需要相同能力，建立**新的、明確不同的實驗**，並在名稱中標出修正後條件；不得覆寫舊結果。
- E02/E03 的舊 Rk 結果只作「舊探針流程」的歷史資料，不再作為正常多事實記憶能力的主基線。V0 必須為每個數字標記此限制。
- E04/E05/E06 的結論範圍按上表縮限；不因結果不理想而把實驗全部刪除。
- 目前最先要做的是 V0 證據索引：確認每個歷史數字實際使用的 adapter、CLI、seed、probe 版本與資料生成方式。這是文件核對，不是重跑。

## 10. 更新紀錄

- 2026-12-13 v2：撤回跨 lineage 強度與線性組合結論；補入 masked-read、version_top1、two-tier、temporal FIFO；修正 session reset 描述；將 addressing、duty、跨模型連續性分線；建立 V0–V9 待驗證清單。未重跑任何歷史實驗。
- 2026-12-13 v2.1：新增 E01–E08 歷史實驗方法問題與 L01–L06 方法限制；將程式執行與實驗描述不一致、資料生成錯置、處置／主張不對齊、多因素混淆及目標不匹配獨立列冊。只做靜態檢查，未重跑歷史實驗。
