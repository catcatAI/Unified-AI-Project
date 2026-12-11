<!--
  FILE_PATH: docs/06-project-management/plans/RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 在凍結 QwenRMT 隱藏狀態上，查詢端／寫入端線性投影能不能把 addressing 拉到門檻
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：RMT addressing 的查詢端／寫入端投影（2026-12-10）

> 本檔在任何投影訓練開始前寫定。門檻沿用
> `CONTENT_ADDRESS_PREREG_2026-12-01.md` §2.2，**不放寬**。跑完照實記；不成立就不成立。

## 1. 動機（可重現的起點）

`data/intelligence_reports/rmt_addressing.json`（`adapter_sweet.pt`，seed
20261201，30 sessions × 4 facts，2026-12-10 重跑逐值重現）：

| key 空間 | 重述 top-1 | 查詢 top-1 | 跨事實 cos | 門檻 |
| --- | --- | --- | --- | --- |
| `mean_c`（寫入端 LOO 中心化） | 69/120（0.575） | 53/120（0.44） | 0.110 | 重述 ≥ 0.90、查詢 ≥ 0.75、cos ≤ 0.50 |

- 寫入端（同一事實、換措辭）與查詢端（問句→該事實）都高於隨機（0.25），但都不到門檻。
- raw key 的跨事實 cos 是 0.742（塌陷）；中心化後才降到 0.110。
- 這是「需要學習式投影」的證據，不是門檻問題。

## 2. 假設（全部在凍結的 QwenRMT 上，不訓練底座）

- **H1（查詢端中心化）**：查詢 key 減掉**其他 session** 的查詢平均方向（leave-one-session-out）再正規化，查詢 top-1 會高於 0.44。
- **H2（查詢端白化）**：以其他 session 的查詢協方差做 shrinkage 白化（PCA 白化，λ=0.5，rank ∈ {16, 64, 256}），查詢 top-1 會高於 H1。
- **H3（監督式聯合投影）**：學兩個低秩線性映射 `P_w`、`P_q`（rank=16），讓同一事實的 `P_q(q)`、`P_w(w1)`、`P_w(w2)` 互相靠近、不同事實分開；以 session 為單位留一交叉驗證（LOSO）。

H1/H2 是無監督的（不看事實標籤），H3 是監督的（僅用訓練 session 的標籤）。

## 3. 資料與切分

- 來源：`probe_rmt_addressing.py --dump-features` 的原始 unit keys（w1/w2/q，mean 與 last）。
- 30 sessions，每個 session 4 個事實；**LOSO**：每個 session 恰好被留出一次，μ／白化／投影都只用其餘 29 個 session 擬合。
- seed 20261201，`adapter_sweet.pt`（SHA-256 `852066b4…2409eb8`），CPU。

## 4. 固定超參（跑前定，不因結果調整）

| 項目 | 值 |
| --- | --- |
| 主 key | `mean`（H1/H2/H3 都以它為起點；`last` 只記描述性結果） |
| 中心化 | 寫入端：其他 session 的 w1 平均（與原探針完全相同）；查詢端：其他 session 的 q 平均 |
| 白化 | shrinkage λ=0.5；rank 16／64／256 三個都記，不以測試集選 |
| 投影 rank | 16 |
| 損失 | symmetric InfoNCE（溫度 0.1），同一 session 的 4 個事實互為負例 |
| 優化 | Adam，lr 1e-3，400 步，weight decay 1e-2，全批次（29×4 對） |
| 初始化 | 恆等（`P = I + ABᵀ`）；`A ~ N(0, 0.01²)`、`B = 0`（P 在初始化時 ≈ I） |

> **跑前更正（2026-12-10，在任何有效結果之前）**：原本登記 `A = B = 0`，但那樣
> `∂L/∂A` 與 `∂L/∂B` 同時為 0，投影永遠不會離開恆等——數學上是恆等初始化，實際上是
> 死梯度。改成只讓 A 有小隨機值、B 為 0。門檻與其他超參不變。

## 5. 判準（與 §2.2 相同，不變）

對 held-out session 彙總：

- S1-a 重述 top-1 ≥ 108/120（0.90）
- S1-b 跨事實平均 cos ≤ 0.50
- S1-c 查詢 top-1 ≥ 90/120（0.75）

**成功**＝某一臂三條全過。**部分**＝查詢 ≥ 0.75 但重述或 cos 不過。**失敗**＝查詢 < 0.75。

## 6. 對照與防作弊

- **Shuffle 對照**：H3 訓練時把同一 session 內的事實標籤隨機置換；held-out 查詢 top-1 應回到 ~0.25。若 shuffle 也高，代表投影在利用 session 內的泄漏，不是事實對應。
- **Identity 對照**：不學任何東西的 `mean_c`（0.44／0.575）。
- 不在 held-out 上選超參；三個 rank 全部照實記，不以最好看的那個當結論。
- 不改評測題、不改門檻、不改 `rmt_addressing.json`（新結果另存）。

## 7. 停損

- H1/H2 若查詢 top-1 < 0.50：記為「查詢端線性重整不足」，不再往 H3。
- H3 若 held-out 查詢 top-1 < 0.50：線性投影路線停止，改走容器側外部帳本。
- H3 若 0.50–0.75：記為部分成立；需要非線性投影或更多 session，另立任務。
- 任一臂若 shuffle 對照 ≥ 0.50：該臂作廢。

## 8. 這不證明什麼

- 不是核心智能，也不是模型學會了事實；只是凍結表徵上的位址可分性。
- 30 個 session 的 LOSO 仍可能高變異；報告要附每個 session 的 top-1 分布，不只平均。
- 即使三條全過，也只代表 stage 2（內容定址＋命中覆寫）可以開始，不代表它會成功。

## 9. 結果（2026-12-10，跑完照實記）

報告：`data/intelligence_reports/rmt_addressing_projection.json`
（`scripts/probe_rmt_addressing_projection.py`，LOSO，30 sessions × 4 facts，
rank 16、400 步、seed 0、CPU、39 秒）。特徵由
`probe_rmt_addressing.py --dump-features` 產生（暫存輸入；adapter、seed 與腳本可重建）。

| 臂 | 重述 | 查詢 | 跨事實 cos | 三條全過？ |
| --- | --- | --- | --- | --- |
| identity（`mean_c`） | 0.575 | 0.442 | 0.110 | 否 |
| H1 查詢端中心化 | 0.575 | **0.525** | 0.110 | 否 |
| H2 白化 rank 16 | 0.575 | 0.517 | 0.110 | 否 |
| H2 白化 rank 64 | 0.575 | 0.342 | 0.110 | 否 |
| H2 白化 rank 256 | 0.575 | 0.317 | 0.110 | 否 |
| **H3 聯合投影** | **0.833** | **0.717** | **0.000** | 否（差 0.90／0.75） |
| H3 shuffle 對照 | 0.425 | 0.425 | −0.005 | 否（未達 0.50 作廢線） |

**判定：部分成立，未過門檻。** H3 是唯一同時大幅改善兩側的臂（查詢
0.442→0.717、重述 0.575→0.833、跨事實 cos→0.000），且 shuffle 對照沒有跟著上升
（0.425 < 0.50），所以不是 session 內泄漏。但依 §7 的停損規則，查詢 0.717 落在
0.50–0.75：**線性 rank-16 投影不足**，需要非線性投影或更多 session，另立任務。

照實記的限制：

- 每個 session 只有 4 題，查詢 top-1 的 session 間變異很大（0.25–1.0）；平均值的
  95% 區間沒有算（n=30 sessions，可後補）。
- entity／attribute 從有限池抽樣，held-out session 可能與訓練 session 共用 entity；
  這是原探針就有的限制，會讓泛化看起來比「全新 entity」好。
- H1／H2 只動查詢端，所以重述不變是預期的；H3 的跨事實 cos 0.000 是投影把不同事實
  推開的結果，不代表答案正確。
