# 學習因果診斷：GARDEN 呼叫鏈與故障定位

- 日期：2026-12-05
- 對應計畫：`docs/06-project-management/plans/ANGELA_NEURAL_LEARNING_CAUSAL_DIAGNOSIS_PLAN_2026-12-05.md`
- 對象：`scripts/probe_neural_learning.py`、`GARDENEngine`
  的學習／儲存／載入／推理路徑
- 狀態：Phase 0–5 已執行（凍結協議 v2026-12-05.2，5
  seeds）。**L3 未成立、參數層泛化未測到起點、記錄層因果成立。尚未宣稱學習成立。**
- 標記語彙：`OBSERVED`（本輪實測）、`INFERRED`（由程式碼推理）、`NOT_TESTED`（未執行）、`INVALID`（該臂無法量到它宣稱的量）

## 1. 結論

1. **學習入口確實被執行，也確實寫入權重**（`OBSERVED`，L0/L1 成立）：三次教學的 Hebbian 增量為 0.537474
   / 0.632217 / 0.658387，SNN 詞彙量 84 → 93，live 權重區非零元素 148 →
   274。因此「入口沒跑」與「跑了但完全沒更新」都不成立。
2. **0% 的第一個成因是配對語意，不是權重沒動**（`OBSERVED`）：探針把「敘述 → 引擎自己的客套回覆」交給 learner，目標側從來沒有事實內容。把事實本身放到 reply（Arm
   G：`learn_from_interaction(statement, "Osmira")`）之後，答案就出現 `osmira`。
3. **第二個成因是 wiped 臂的白名單，該臂 `INVALID`**（`OBSERVED`）：只複製
   `snn.*` 而丟掉 `dictionary.json`，載入後字典只剩 `_apply_preset_updates()`
   建的三條（op6–op8），已學到的 key 全部無法解碼。wiped 的 0% 不能當作「參數沒有承載事實」的證據。

一句話：**目前的 0% 同時測到「教錯了目標」與「把解碼器刪掉了」，不是「模型不會學習」的證明。**

探針自己印出的 `This is storage, not learning`
早於本輪證據，其中「storage」一詞需要先修好 wiped 臂才成立；目前只能標為
`INFERRED`，不能當作已證結論。

## 2. 基線與重跑

基線 manifest 與狀態差分都由同一支唯讀儀器產生，數值不經手寫：

```
./.venv/bin/python scripts/diagnose_neural_learning_chain.py
```

| 產出                                                             | 內容                                       |
| ---------------------------------------------------------------- | ------------------------------------------ |
| `data/intelligence_reports/neural_learning_causal_baseline.json` | 環境、可重跑指令、各臂答案、分類率         |
| `data/intelligence_reports/neural_learning_state_diff.json`      | 每次教學的參數／狀態差分、白名單與載入結果 |

`data/intelligence_reports/*` 受 `.gitignore`
第 71 行忽略，所以這兩份 JSON 是本機產物、不進版控；重跑上面的指令即可重建。

執行環境（`OBSERVED`）：Python 3.12.3、torch 2.15.0+cu132、numpy 2.5.5、Linux
x86_64、git `1a36768071`、耗時 6.5 秒、全程在 `tempfile.mkdtemp()`
沙盒內，結束即刪除，不讀寫正式使用者記憶或生產資料。

安全邊界（`OBSERVED`）：只建構 `GARDENEngine(compatibility_mode=True)` 並
`load_presets()`，沒有無界訓練迴圈、沒有下載、沒有背景程序；每輪資源上界由三次教學決定。

### 2.1 重現性（`OBSERVED`）

- 固定呼叫序列時，兩次獨立建構的 checkpoint **逐位相同**：
  `checkpoint_identical = true`、`matrix_identical = true`、`answers_identical = true`。
- 但 **`PYTHONHASHSEED` 未固定時，跨 process 的回覆文字會變**：同一段程式在 seed
  0 得到「沒關係」、在 seed
  1 得到「對不起」；同一 seed 重跑則完全相同。連帶使 Hebbian 增量改變（目標 token 不同）。原因
  `INFERRED`：字串 hash 影響 dict/set 迭代與候選排序，最終改變 decode 選字。
- 因此本輪把「固定
  `PYTHONHASHSEED`」列為基線條件；未固定的比較不得跨 process 進行。

## 3. Phase 1：實際呼叫鏈

### 3.1 節點表

| #   | 節點                                                       | 輸入           | 輸出／副作用                                                                                                              | 檔案副作用                 | 例外處理                      | 呼叫者 → 消費者                        |
| --- | ---------------------------------------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------- | ----------------------------- | -------------------------------------- |
| 1   | `GARDENEngine(compatibility_mode=True)` + `load_presets()` | 無             | 字典 84 條、SNN V=84、reflex 71 條、`_templates` 0、`_learned_recall` 0                                                   | 無                         | 無                            | 探針 → 引擎                            |
| 2   | `process(statement)`                                       | 敘述           | 客套回覆（如 `好的 嗯 明白 可以 沒關係`）                                                                                 | 無                         | 各 Stage 皆有 fallback        | 探針 → 下一節點                        |
| 3   | `_is_deterministic_match(statement, reply)`                | 敘述 + 回覆    | `False`（五個確定性引擎都不匹配）→ 學習**沒有**被 gate 擋掉                                                               | 無                         | 無                            | `learn_from_interaction`               |
| 4   | `_grow_novel_tokens`                                       | 兩側文字       | 每句新增 3 個字典 key（l1–l9）；空白切詞，CJK 整段成一個 token（如「的首都是」）                                          | 無                         | 無                            | `learn_from_interaction` → 字典        |
| 5   | `_learn_template`                                          | 兩側文字       | **`None`**：三個中文句子都沒有 slot → `_templates` 全程為 0                                                               | 無                         | 無                            | → `_try_template_recall`（永遠不命中） |
| 6   | `dictionary.encode` ×2                                     | 敘述、回覆     | 輸入 key（l1–l3 + r2）、輸出 key（r1–r4、p3、l2、f2）                                                                     | 無                         | 無                            | → `_record_learned`、`hebbian_update`  |
| 7   | `_record_learned`                                          | 輸入／輸出 key | provenance store `_learned_recall` 0 → 3（上限 5000，FIFO）                                                               | 無（隨 checkpoint 落盤）   | 無                            | → `_retrieval_targets`                 |
| 8   | `snn.hebbian_update`                                       | 兩側 key       | Δ = 0.537474 / 0.632217 / 0.658387；`total_hebbian_updates` 3；**無 optimizer、無梯度**（`OBSERVED: optimizer = absent`） | 無（隨 `snn.pt` 落盤）     | 無                            | → `process` 的 readout                 |
| 9   | `_note_key_use` / `_maybe_scheduled_decay`                 | key、更新次數  | LRU tick；每 1000 次更新跑一次全域 decay                                                                                  | 無                         | 無                            | `learn_from_interaction`               |
| 10  | `save(directory)`                                          | 目錄           | 5 個檔案（見 3.2）                                                                                                        | 有                         | 無                            | 探針、`_load_and_ask`                  |
| 11  | `load(directory)`                                          | 目錄           | 缺檔即靜默跳過；補 op6–op8；`_presets_loaded = True`                                                                      | 讀                         | 無（缺檔不報錯）              | 探針的 wiped 臂                        |
| 12  | `process(question)` 的 `_merge_rescue_targets`             | 學到的輸入 key | 把 `_learned_recall` 的輸出 key 重新縮放到 `[_DECODE_GATE, 1]`（gate = 0.15），使單次學習的關聯能浮出                     | 讀 `engine_meta.json` 還原 | `try/except` 包住模板交叉驗證 | → `_anchored_decode`                   |

### 3.2 `save()` 的完整檔案清單與語意（`OBSERVED`）

| 檔案                      | 大小        | 語意                                                     | 屬參數或文字                 |
| ------------------------- | ----------- | -------------------------------------------------------- | ---------------------------- |
| `snn.pt`                  | 9413        | SNN 權重矩陣 + key registry                              | 參數                         |
| `snn.pt.npz` / `snn.json` | 6262 / 3397 | 同上的 numpy／JSON 鏡像                                  | 參數                         |
| `dictionary.json`         | 18897       | token key → surface form                                 | 詞表尋址，**不含三元組記錄** |
| `engine_meta.json`        | 4867        | `templates`、`learned_recall`、`reflex_patterns`、計數器 | **文字 store（記憶）**       |

這正是計畫 §3 要求的「依實際檔案語意建立白名單，而非沿用固定檔名猜測」：
`engine_meta.json` 是記錄層，不能算參數；`dictionary.json` 是解碼必需的尋址表。

### 3.3 推理是否讀取更新後的狀態

`OBSERVED`，兩條路徑都存在，且效果可分辨：

1. **權重路徑**：單次學習把字典 token key 寫進 SNN（V 84 → 93、非零 148 →
   274）。
2. **記錄路徑**：`_merge_rescue_targets` 從 `_learned_recall`
   取回輸出 key 並縮放到解碼門檻之上。移除 `engine_meta.json`（保留 `snn.pt` +
   `dictionary.json`）後，Arm G 的 `osmira` 從答案中消失；保留它則出現。因此
   **in-session 與 full-checkpoint 的召回主要來自記錄層**。

附帶 `OBSERVED`：同一 process 內，第 2、3 句的 `process()`
回覆開始吸收前一輪學到的 token（`的首都是 …`），而冷啟動 process 的三句回覆彼此相同——前一輪的更新確實被後續推理消費。

## 4. 隔離臂結果

| 臂                     | 保留內容                           | 三題分類                                                | 關鍵狀態                                       |
| ---------------------- | ---------------------------------- | ------------------------------------------------------- | ---------------------------------------------- |
| A Cold                 | 只有初始模型                       | `wrong` ×3（0%）                                        | 字典 84、SNN 84、templates 0、recall 0         |
| B In-session           | 教學後原 process                   | `wrong` ×3（0%）                                        | 字典 93、SNN 93、templates 0、recall 3、Δ 見上 |
| C Full checkpoint      | 5 檔全載入，新 process             | `wrong` ×3（0%）                                        | 字典 93、SNN 93、recall 3                      |
| D 探針現行白名單       | `snn.json`、`snn.pt`、`snn.pt.npz` | `wrong` ×3（0%）                                        | **字典只剩 3 條**、recall 0                    |
| D2 依語意白名單        | `snn.pt` + `dictionary.json`       | `wrong` ×3（0%）                                        | 字典 93、SNN 93、recall 0                      |
| G 診斷（事實當 reply） | 同 D2／C 的比較                    | in-session 含 `osmira`；C `contains_object`；D2 `wrong` | templates 0、recall 1                          |

控制題在 A 與 B 完全相同（`100`、`3 + 4 = 7`），沒有因教學而漂移（`OBSERVED`）。

## 5. 故障定位

| 編號 | 定位                                                                                                   | 對應假設                                    | 狀態                               |
| ---- | ------------------------------------------------------------------------------------------------------ | ------------------------------------------- | ---------------------------------- |
| F1   | 探針把「敘述 → 引擎客套回覆」交給 learner，目標側不含事實；同一入口在目標正確時（G）能讓事實出現在答案 | H1 排除（入口有跑）；H2/H5 在此語意下測不到 | `OBSERVED`                         |
| F2   | wiped 臂白名單丟掉 `dictionary.json`，載入後字典只剩 3 條，學到的 key 無法解碼；wiped 0% 是量測產物    | H6                                          | `INVALID`（該臂）                  |
| F3   | 中文句子沒有 slot，`_learn_template` 回傳 `None`，結構層（Stage 1.6a）對這類題目完全不參與             | H2 的適用範圍限制                           | `OBSERVED` + `INFERRED`            |
| F4   | in-session／full-checkpoint 的召回來自 `_learned_recall` 記錄層，不是權重                              | H4（記憶／檢索，不是神經學習）              | `OBSERVED`                         |
| F5   | 兩套學習語意並存：單次互動把字典 token key 寫進 SNN；批次路徑只寫 `tpl:` 並在註解明說不鏡像 token key  | —                                           | `OBSERVED`（SNN V 成長與註解矛盾） |
| F6   | decode 會用題面 surface form 回填，答案中的 `vantrel 的首都是` 是題面回聲，不是召回                    | H6 的相鄰風險                               | `OBSERVED`                         |
| F7   | 未固定 `PYTHONHASHSEED` 時回覆與 delta 跨 process 不穩定                                               | —                                           | `OBSERVED`，機制 `INFERRED`        |

其他 `OBSERVED` 小現象：Arm G 的 `new_concepts`
出現重複 key（`['l1','l2','l3','l3']`），因為 `_grow_novel_tokens`
在索引尚未重建時對同一 token 再成長一次；目前只影響回傳清單長度。

## 6. 驗收層級現況

| 層級          | 現況                                   | 依據                                                          |
| ------------- | -------------------------------------- | ------------------------------------------------------------- |
| L0 呼叫成立   | 成立                                   | 入口執行、`_is_deterministic_match` 為 False、`learn_count` 3 |
| L1 狀態更新   | 成立（參數有變）                       | Δ 0.537–0.658、V 84→93、非零 148→274、checkpoint hash 改變    |
| L2 狀態被使用 | 部分成立                               | 同 process 後續回覆吸收前輪 token；rescue 讀取記錄層          |
| L3 持續回想   | **未成立**                             | D／D2 兩臂皆 0%（D 為 `INVALID`；D2 為乾淨的 0%）             |
| L4 泛化       | 見 §10（參數層無起點；記錄層成立）     | 改寫／問句重組／干擾／控制已測，見 §10.2                      |
| L5 因果成立   | 見 §10（權重層 `INVALID`；記錄層成立） | Ablation／Restore 已執行，見 §10.3                            |

D2 是乾淨的 0%：參數與詞表都在、記錄層被排除，事實沒有出現。這仍**不等於**「權重不可能承載」，只等於「在單次學習的寫入量與解碼門檻下，權重沒有單獨產生該輸出」（`OBSERVED`）。

## 7. 無效與未測清單

- `INVALID`：以 D 臂（只複製
  `snn.*`）主張「參數沒有學會事實」。該臂同時刪掉了解碼器。
- 已完成（原列為未測）：Ablation／Restore、多 seed、改寫／問句重組／干擾／控制題——見 §10。
- `NOT_TESTED`：其他語料與其他引擎（ED3N）；正式聊天管線（本輪全部繞過 router 與 dialogue
  memory）；批量學習路徑（`learn_batch`）；多輪重複教學與長時程 decay。
- `NOT_TESTED`：`_learned_recall`
  上限 5000 之後的行為、長時程 decay 對本題目的影響。

## 8. 下一步最小修正（提案，尚未執行）

1. **修探針語意**：wiped 測試要測「事實是否在參數裡」，就必須讓事實成為教學目標（例如
   `learn_from_interaction(statement, object)`，或另立 fact
   ingest 端點），並在報告中分開「配對學習」與「事實學習」兩種宣稱。
2. **修白名單**：wiped 臂改為 `snn.pt` + `dictionary.json`，明確排除
   `engine_meta.json`。
3. **在 D2 上做 E/F**：把
   `l3`（物件 token）相關權重歸零後重測，再還原，確認單次寫入是否具因果作用。
4. **凍結協議**：固定
   `PYTHONHASHSEED`、題目集合、分類器、生成設定；門檻在正式跑之前登記。
5. 以上都在「不改訓練演算法、不改門檻、不改判定」的前提下進行（計畫 §6）。

## 9. 標記總表

| 主張                                  | 標記                                          |
| ------------------------------------- | --------------------------------------------- |
| 學習入口執行且寫入權重                | `OBSERVED`                                    |
| 探針把客套回覆當事實目標              | `OBSERVED`                                    |
| wiped 臂因白名單失去解碼器            | `OBSERVED`                                    |
| in-session 召回來自記錄層             | `OBSERVED`                                    |
| 中文無 slot → 結構層不參與            | `OBSERVED`（templates 0）／`INFERRED`（原因） |
| 權重無法單獨承載事實                  | `OBSERVED`（D2）／不得外推為普遍結論          |
| 泛化與因果（L4/L5）                   | `NOT_TESTED`                                  |
| 以現行 wiped 結果主張「沒有神經學習」 | `INVALID`                                     |
| 記錄層可被 ablation 因果驗証          | `OBSERVED`（5/5 seeds）                       |
| 參數層不存在可被移除的效果            | `INVALID`（無起點，不是「零效果」的証明）     |

## 10. Phase 3–5：凍結協議結果（v2026-12-05.2）

- 執行器：`scripts/run_learning_causal_protocol.py`
- 產出：`data/intelligence_reports/neural_learning_causal_protocol.json`
- 重跑：`./.venv/bin/python scripts/run_learning_causal_protocol.py`（5
  seeds，36.0 秒）
- 每個 seed 是獨立 process、`PYTHONHASHSEED` 固定為 0–4（見 §2.1）
- 教學：`learn_from_interaction(statement, object)`（事實當目標）
- 權重白名單：`snn.pt` + `dictionary.json`；排除 `engine_meta.json`
- 通過判定只看 `precise`（含正確物件且不含其他已教物件）；`raw` 僅供對照

### 10.1 評分修訂（只收緊，未放寬）

第一版把控制題與干擾題也用「是否含正確物件」計分，結果把它們算成命中（15/15），實際上那就是洩漏。第二版：控制／干擾題只要出現任何已教物件即記
`leak`；命中必須
`precise`。兩次修訂都讓測試更嚴，未放寬任何門檻，全部 seed 在新定義下重跑。

### 10.2 逐臂命中（5 seeds × 3 facts = 15）

格式 `h=raw 命中 / p=precise / x=含其他已教物件 / l=洩漏`。

| 臂                | verbatim   | base    | paraphrase | form_change | distractor | control |
| ----------------- | ---------- | ------- | ---------- | ----------- | ---------- | ------- |
| A Cold            | h0 p0      | h0 p0   | h0 p0      | h0 p0       | l0         | l0      |
| B In-session      | h15 p0 x15 | h15 p15 | h15 p15    | h15 p15     | l15        | l15     |
| C Full checkpoint | h15 p0 x15 | h15 p15 | h15 p15    | h15 p15     | l15        | l15     |
| D Weights only    | h15 p15    | h0 p0   | h0 p0      | h0 p0       | l0         | l0      |
| E Weights ablate  | h15 p15    | h0 p0   | h0 p0      | h0 p0       | l0         | l0      |
| F Weights restore | h15 p15    | h0 p0   | h0 p0      | h0 p0       | l0         | l0      |
| E Record ablate   | h15 p15    | h0 p0   | h0 p0      | h0 p0       | l0         | l0      |
| F Record restore  | h15 p0 x15 | h15 p15 | h15 p15    | h15 p15     | l15        | l15     |

`verbatim` 不是證據：權重臂也 p15，來源是題面本身就含物件字串，`decode()`
用 original_text 的 surface form 回填（§3.3）。

### 10.3 判定

| 判定                     | 結果               | 數字                                                    |
| ------------------------ | ------------------ | ------------------------------------------------------- |
| L2 狀態被使用            | pass               | B base precise 15/15                                    |
| L3 持續回想              | fail               | D base precise 0/15（洩漏 0）                           |
| L4 參數泛化              | `NOT_TESTED`       | D 的 base／paraphrase／form_change 全 0，沒有起點可泛化 |
| L4 記錄層泛化            | pass               | C paraphrase p15、form_change p15                       |
| L5 權重因果              | `INVALID`          | E 與 D 同為 0：沒有可移除的效果，不是「零效果」的証明   |
| L5 記錄層因果（raw）     | pass               | full 3 → ablate 0 → restore 3，5/5 seeds                |
| L5 記錄層因果（precise） | pass               | 同上，且答案只含正確物件                                |
| 召回精度                 | fail（未列入通過） | C 的 distractor／control 洩漏 15/15                     |
| 多事實組合               | 未成立             | combo 全為 `echo`（回傳題面，含 Osmira 與 Kestrel）     |

### 10.4 讀法

- 唯一能回答的載體是 `engine_meta.json` 的
  `learned_recall`；權重層在此寫入量下完全不產生答案。差異很小：教學 Δ 僅 0.030–0.032（事實當目標，confidence 低），遠低於 decode
  gate 0.15。
- 記錄層對措辭穩健（改寫、問句形式改變都 p15），但**選擇性差**：問到「同主詞、不同關係」或「未教主詞」時會把三個物件一起吐出。命中是「檢索到就全量輸出」，不是逐事實回想。
- 組合題只回 echo，多事實組合未成立。
- 因此：L3 未成立；L4 的參數泛化沒有測到起點；L5 在權重層無法成立（`INVALID`），在記錄層成立。

### 10.5 對 §1 的增補

- 教學目標修正後，in-session 回想確實出現（precise
  15/15）——先前全 0% 是目標錯與 wipe 臂失效雙重造成，不是能力完全不存在。
- 但同一個 recall 仍靠記錄層，且無選擇性：它回答的是「與這題重疊的記錄集合」，不是「這個事實」。

## 11. 修正後重測（同日，記錄層選擇性）

§10.2 的數字是**修正前**的基線。依 §10.4 的診斷，對 `_retrieval_targets`
加入資訊性重疊門檻（只接受至少兩個「非每筆記錄都有」的概念），再用同一協議、同一組 seed 重跑：

| 指標（C full checkpoint） | 修正前 | 修正後   |
| ------------------------- | ------ | -------- |
| 控制題洩漏                | 15/15  | **0/15** |
| 干擾題洩漏                | 15/15  | **0/15** |
| base 精確命中             | 15/15  | 15/15    |
| paraphrase 精確命中       | 15/15  | 15/15    |
| form_change 精確命中      | 15/15  | 15/15    |
| weights-only base 命中    | 0/15   | 0/15     |

判定不變：L2 成立、L3 未成立、L5 在權重層 `INVALID`、記錄層因果成立。
`data/intelligence_reports/neural_learning_causal_protocol.json`
現在保存的是**修正後**數值，§10.2 的表保留為修正前基線。

修正細節與測試：`docs/06-project-management/fixes/FACT_RECALL_SELECTIVITY_FIX.md`。

## 12. 單一記錄 store（同日，第二輪）

§11 之後剩下的缺口是「只有一筆記錄時，未教主詞仍會作答」：單記錄下 df 統計退化，「非每筆都有」的概念集是空的，資訊性門檻無從判斷。修法是在**寫入教學記錄時**保存這筆記錄靠學習長出來的概念（`new_keys`）扣掉目標側，當作記錄身分；查詢必須包含這組識別概念才可召回，沒有身分的舊記錄才退回 §11 的兩概念規則。

協議新增 `S_single_live`／`S_single_reload` 兩臂（同一凍結題庫、同 5
seeds，只教 Vantrel 一個事實）：

| 指標（單一記錄 store）         | live    | 存檔後重載 |
| ------------------------------ | ------- | ---------- |
| 未教主詞（control）洩漏        | 0/5     | **0/5**    |
| base 精確命中                  | 5/5     | 5/5        |
| paraphrase 精確命中            | 5/5     | 5/5        |
| form_change 精確命中           | 5/5     | 5/5        |
| 同主詞、不同關係（distractor） | **0/5** | **0/5**    |

三事實臂不變：控制 0/15、干擾 0/15、base／paraphrase／form_change 各 15/15。

### 12.1 關係身分（第三輪，收掉最後一個缺口）

第二輪之後剩下的缺口是「單一記錄 + 同主詞 + 不同關係」：字典的相似度路徑把外來關係也接到唯一那個關係 key（`Vantrel 的語言是什麼？`
仍命中
`l2`，相似度 0.353），所以 key 在位性無法區分它與同關係的改寫（0.549）。第三輪在教學時**額外快照識別概念的表面form**（`_learned_identifying_spans`），選擇性判定改成要求查詢帶有表面證據：

- 該概念的表面詞（如 `的首都是`）原樣出現在問句裡 → 通過（base／form_change）；
- 否則查詢必須以**連續字串**覆蓋該表面詞至少一半（且不少於兩個字） → 通過（`的首都叫做`
  覆蓋 `的首都`）；
- 只共用助詞（`的語言是` 只覆蓋 `的`）→ 不通過。

這不是相似度門檻：比較的是「問句裡有沒有這個關係詞的實際字面證據」，不是編碼分數或 key 排名。快照隨 checkpoint 存檔／還原、FIFO 淘汰同步；沒有此欄位的舊 checkpoint 與 batch 路徑維持第二輪的 key 規則。

上表（§12）的 control 與 distractor 兩列現在都是 0/5，存檔重載後相同。

原本兩個 strict
xfail 情境（未教主詞、同主詞不同關係）現在都是真正通過的測試；`tests/ai`
不再有任何 xfail。
