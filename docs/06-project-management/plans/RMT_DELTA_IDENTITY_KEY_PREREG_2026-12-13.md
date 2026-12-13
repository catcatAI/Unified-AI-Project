<!--
  FILE_PATH: docs/06-project-management/plans/RMT_DELTA_IDENTITY_KEY_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 給 delta 寫入一個結構化的事實身分 key，測試是否只抹除目標事實
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：Delta ＋ 身分 key（2026-12-13）

> 接續 `RMT_DELTA_WRITE_PREREG_2026-12-13.md` 的否證。跑之前寫定。

## 1. 動機（已量測）

- delta 用 hidden mean 當 key：舊值勝出 28→11（抹除有效），但 R4 25→0、R6 10→0、
  R1 27→15（把其他事實一起抹掉）。
- key 幾何：更正句與無關事實 cos ≈ 0.93，hidden mean 不是身分。
- 契約：身分 `(subject, relation)` 應由 runtime 提供。

## 2. 改動

- `GatedQwenRMT.forward(..., fact_key=...)`：delta 的 `k` 改用提供的 key。
- probe 的 `--identity-key`：以 SHA-256(fact_id) 播種的固定隨機向量當 key
  （同一 fact_id 在教導與更正時相同；不同事實不同）。這是 runtime 身分的原型。
- β 保持模型預設（未訓練＝0.5）；**不訓練**，直接比較。

## 3. 設計

- adapter：`adapter_slots4.pt`，30 samples，seed 20261206，CPU。
- 一臂：`--slot-rule round_robin --empty-init mem --write-rule delta --identity-key`。
- 對照：基線（27／25／1）與 delta＋content key（15／0／3）。

## 4. 判準

- **機制有效**：CORR ≥ 8 且 R4 ≥ 20。
- done_when：R4 ≥ 12、R1 ≥ 24、集合外 ≤ 3。
- **否證**：CORR ≤ 3 或 R4 ≤ 10。

## 5. 防作弊與限制

- 不改門檻、不改題、不挑 seed、不重跑。
- key 是固定隨機向量，不是學出來的；它只驗證「有身分 key 時 delta 是否只抹目標」。
- β=0.5 未針對此 key 訓練；正向結果代表值得訓練 β。
- 核心分不變。

## 6. 結果（2026-12-13，跑完照實記）

| 指標 | 基線 | delta＋content key | delta＋身分 key |
| --- | --- | --- | --- |
| R1 | 27 | 15 | 12（集合外 14） |
| R2 | 27 | 13 | 14（13） |
| R4 | 25 | 0 | **1（30）** |
| R6 | 10 | 0 | 7（28） |
| CORR | 1 | 3（舊 11／新 3／無 16） | **2（舊 13／新 2／無 15）** |

**判定：否證**（CORR 2 ≤ 3，R4 1 ≤ 10）。

判讀：身分 key 沒有救回 delta。原因是更根本的：**adapter 從未用這些 key 訓練過**，所以「沿 k 抹除」對內容沒有語意——它只是從每個 slot 減掉一個任意方向。key 必須是寫入／讀取機制的一部分（訓練過的通道），才能在推論期使用。

這也與整條線一致：推論期注入新機制（版本、位置、key、抹除）沒有一次成功；只有訓練過的機制才會動，而它們之間是取捨。
