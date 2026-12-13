<!--
  FILE_PATH: docs/06-project-management/plans/RMT_NEXT_RESEARCH_PLAN_2026-12-12.md
  FILE_TYPE: planning (thinking + next-round plan)
  PURPOSE: 整理 RMT／核心記憶的證據、取捨、下一輪可裁決的計畫
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# RMT／核心記憶：思考與下一輪計畫（2026-12-12）

> 這份不是新實驗的宣稱，也不是進度美化。它的工作是：把已知事實排好、指出矛盾、
> 做一次明確取捨、把下一輪寫成可裁決的階段。
> 三類分數不變：**core 0.00／adapted 4.94／system 6.41**。

## 1. 已確立的事實（只列有報告可重算的）

| # | 事實 | 證據 |
| --- | --- | --- |
| F1 | 讀取端選槽正確（top-1 30/30），即使答案錯 | `state_accumulation_read_address_v2_diag.json` |
| F2 | 只讀 top-1（hard read）全面變差 → 值不是單槽局部，軟混合必需 | `RMT_HARD_READ_PREREG_2026-12-11.md` |
| F3 | 2026-12-01 的 slots4 曾同時量到 R1 27／R2 27／R4 25；代價 CORR 1、R4 集合外 14 | `SLOT_WRITE_FIX_2026-12-01.md` §5 |
| F4 | 現行程式重跑同一個 adapter 只得 R1 0／R4 1 | 本輪 `state_accumulation_slots4_historical.json` |
| F5 | read-address 訓練：500 步 R1 15；1500 步 R1 14／R2 11／R4 7／R6 10／CORR 4 | `RMT_READ_ADDRESS_PREREG_2026-12-10.md` |
| F6 | aux(bank)：R1 29／R4 5／R6 5／CORR 3；aux(write)：R1 6／R4 8／CORR 6 | `RMT_AUX_RECON_`／`RMT_AUX_WRITE_PREREG` |
| F7 | 非線性投影：查詢端 bootstrap 下界 0.783 > 0.75（穩健）；重述下界 0.871 < 0.90（不穩健） | `RMT_ADDRESSING_NONLINEAR_PREREG_2026-12-10.md` |
| F8 | 職務 probe 三版都不可裁決（A 最高 65% < 80%） | `DUTY_CONTINUITY_PROBE_*` |
| F9 | `slot_key_proj` 沒有梯度路徑（從未訓練）；`slot_keys`／`slot_lru` 跨 session 共享 | 全倉 grep＋本輪診斷 |

## 2. 矛盾與未解（這份計畫要處理的）

- **M1 重現斷裂**：F3 與 F4 不可能同時對。若不是 adapter 不同，就是寫入規則已從
  round-robin 換成 content addressing（且 key 未訓練）。在重現之前，**所有現行比較都
  沒有一個可信的基線**。
- **M2 單筆 vs 多筆**：aux 的兩個目標各贏一邊（F6）。但 F3 證明兩者可以並存，
  所以這不是基本限制，是我們還沒找到同時成立的寫入／讀出。
- **M3 更正（CORR）從未修好**：slots4 是 1/30，aux 最好 6/30。
- **M4 重述端不穩**：位址函數對「同一事實、不同說法」還不夠不變（F7）。

## 3. 取捨（明確選，不全都做）

| 路線 | 內容 | 成本 | 預期資訊 | 風險 | 裁決 |
| --- | --- | --- | --- | --- | --- |
| A 值端 aux 曲線 | 再換 aux 權重／目標 | 低 | **低**（已在同一曲線兩點） | 反覆調參、無進展 | **不做** |
| **B 先重現基線** | 加 `slot_rule=round_robin`，重跑 F3 的 adapter | **低**（一次 probe） | **高**：解 M1，建立可信起點 | 若重現失敗，代表 adapter／程式有更深的漂移 | **現在做** |
| C 修 CORR | recency 標記／delta 寫入／命中覆寫（用可訓練 key） | 中 | 高（M3） | 訓練不穩、要新 prereg | B 之後 |
| D 修凝聚 | 解碼約束到教過的候選／只對被選 slot 做 aux | 中 | 中 | 可能壓低 R4 | C 之後 |
| E 規模化／蒸餾 | 核心分那條路（大資源） | **很高** | 高但慢 | 本機資源不足 | 另案，不在這輪 |

**選擇：B → C → D。** 理由：A 已被自己否證；B 是唯一能用一次便宜量測解掉矛盾的
步驟；C／D 只有在 B 給出可信基線後才有意義。E 是策略層問題，不該被這輪的技術細節
綁住。

## 4. 下一輪計畫（每階段一份 prereg、一個門檻、一個停損）

### P0（本輪）：重現 round-robin 基線

- 改動：`GatedQwenRMT(..., slot_rule ∈ {content, round_robin})`，預設 `content`
  （現行不變）。`round_robin` 依寫入序循環選槽，不衰減、不動其他槽。
- 跑：`probe_state_accumulation.py --slot-rule round_robin`，adapter＝
  `adapter_slots4.pt`，30 samples。
- 判準：R1 ≥ 24、R4 ≥ 12（重現 F3 的量級）；CORR 與集合外照實記。
- 停損：若 R1 < 10 或 R4 < 6，重現失敗 → 先查 adapter hash／probe 差異，不再往前。

### P1：修 CORR（只在 P0 成功後）

三個候選，依序各跑一次：

1. **Recency 標記**：把 slot 的年齡（或寫入序）作為可學習的 scalar embedding 加在該 slot 的 read 上。
2. **Delta 寫入**：`bank[i] = bank[i] + α (written - bank[i])`（state_lab：delta rebind 1.000）。
3. **可訓練 key 的命中覆寫**：用 F7 的投影當 key（查詢端已穩健）。

- 門檻：CORR ≥ 15/30，且 R1／R4 各自下降 ≤ 2。
- 停損：三者都沒過 → 記為「更正需要架構層的版本語意」，回到 D2 裁決。

**2026-12-12 執行結果**：P0 成功（round-robin＋`empty_init=mem` 逐項重現
R1 27／R2 27／R4 25／R6 10／CORR 1／R4 集合外 14）。P1 的兩個候選都失敗：

| 候選 | R1 | R2 | R4 | R6 | CORR |
| --- | --- | --- | --- | --- | --- |
| 基線 | 27 | 27 | 25 | 10 | 1 |
| 命中覆寫（content key） | 29 | 6 | 3 | 4 | 5 |
| 年齡向量 | 6 | 7 | 9 | 12 | 4 |

delta 寫入未跑：它不處理「舊值仍在另一個槽」的根因。

**2026-12-12 key 幾何（決定命中覆寫是否可能）**：在基線配置 dump 每個寫入區塊的
hidden mean（原本事實、更正後事實、3 筆無關事實；30 samples），離線比較：

| key | 更正 vs 原句 cos | 更正 vs 無關 cos | 正確命中 τ=0.85 | 誤命中 τ=0.85 |
| --- | --- | --- | --- | --- |
| content mean | 0.928 | 0.933 | 3/30 | **27/30** |
| MLP-256 | 0.923 | 0.922 | 3/30 | **27/30** |

→ **命中覆寫在這個表徵上不可能**：更正句與無關事實一樣近，τ=0.85 會誤覆寫
27/30。不再為 (b) 訓練。（另一個證據：`slot_key_proj.weight` 不在 adapter
checkpoint 裡，與「從未訓練」一致。）

下一個假設（不需訓練）：**位置偏置**。old 勝出 28/30 可能只是模型偏好第一個
slot；若把最新的 slot 排到最前面，CORR 應該翻轉。這用 `recency_order` 直接測。

**結果：位置偏置也不是成因**（`RMT_RECENCY_ORDER_PREREG_2026-12-12.md`）：
R1 27／R2 26／R4 25／R6 12／CORR 2（舊值 24、新值 2）。三個便宜假設
（命中覆寫、年齡向量、位置重排）全部收掉。

**第四個形式（2026-12-13，`RMT_VERSION_READ_PREREG_2026-12-13.md`）**：年齡只進
讀取位址 key，零初始化起點與基線逐位元相同。結果 R1 12／R2 6／R4 4／R6 6／
CORR 4（舊值 28→14、新值 1→4）：舊值勝出下降，但多筆共存塌掉。

→ 四種便宜形式全部失敗。CORR 需要的是真正的架構設計（獨立更正通道，或 version
作為獨立記憶通道），不是再換一個旗標。

### P2：修凝聚（只在 P1 成功後）

- 候選：解碼時限制在教過的候選集合；或 aux 只作用在被選中的 slot。
- 門檻：R4 集合外 ≤ 3，且 R4 ≥ 20。
- 停損：若 R4 掉超過 3，撤回，記為「凝聚與多筆仍衝突」。

### P3：核心分口徑（人為裁決，不自動做）

只有在 P1/P2 之後、且能用官方凍結路徑量到非零，才重提 D1。這不是 demo，
也不是改門檻；是定義變更，需要明示。

### P4：策略分岔（另案）

P0–P2 的結果只用來回答「這條 state 架構值不值得繼續投入」，不回答「核心智能」。
規模化／蒸餾的決定見 `CORE_MODEL_SYNTHESIS_2026-11-27.md` §5 與
`PENDING_DECISIONS_2026-12-01.md` D2/D4。

## 5. 防作弊（套用到每一階段）

- 每次只改一個變數；同 adapter、同 seed、同題。
- 不改門檻、不挑題、不重跑挑 seed。
- 失敗要顯示（集合外、洩漏、空答案都照印）。
- 任何「成功」都必須附 bootstrap 或至少逐項表，不得只看平均。

## 6. 一句話

**先把自己拉回可重現的基線，再談改善。** 現在最大的風險不是模型不夠大，
而是我們已經在一個無法重現的基線上演化了好幾輪。
