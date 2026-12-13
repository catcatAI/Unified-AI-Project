<!--
  FILE_PATH: docs/06-project-management/RMT_READOUT_LITERATURE_2026-12-13.md
  FILE_TYPE: documentation (research synthesis)
  PURPOSE: 把「單一事實讀不出來」對到 AI／數學文獻，導出可測方案
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 讀出問題的文獻對照（2026-12-13）

> 問題不是「記憶不夠大」，而是「多個事實存在同一個 bank 時，單一事實解不出來」。
> 這正好是**聯想記憶（associative memory）的串擾（cross-talk）**問題，文獻很多。
> 本文只做對照與推論，沒有新結果；所有 arXiv 標題都已逐一核對。

## 1. 用數學話說我們的問題

記憶 bank 近似一個**線性聯想記憶**：`S = Σ_i v_i k_iᵀ`，讀取是
`r = S q = Σ_i v_i (k_i · q)`。

- 若 keys 近似平行（我們實測：事實之間 raw cosine ≈ 0.93），則 `k_i · q`
  對所有 i 幾乎相同 → 讀出必然是混合，串擾項約 `(n−1) · 0.93 · |v|`。
- 要「隔離一件事實」，只能：**(a) 讓 keys 正交**、**(b) 讓讀取核變尖**、
  **(c) 讓值可從混合中被複製出來**。

這三條正好對應下面三個方法家族。

## 2. 方法家族與代表文獻

### A. 寫入端正交化：delta rule／fast weights

- **DeltaNet**（arXiv:2406.06484）、**Gated Delta Networks**（arXiv:2412.06464）、
  **Linear Transformers Are Secretly Fast Weight Programmers**（arXiv:2102.11174）、
  **Recurrent Fast Weight Programmers**（arXiv:2106.06295）。
- 核心：`S_t = S_{t−1}(I − β k kᵀ) + β v kᵀ`。寫入前先**移除同一個 key 的舊關聯**，
  再把新值寫進去。
- **這是「更正」的正確語意**：不是「加一個版本訊號讓模型自己挑」，而是舊關聯被消掉。
- 我們自己的 `state_lab` 已經量到：additive rebind 0.516–0.561（≈丟硬幣）、
  **delta rebind 1.000**。文獻與本地實驗一致。
- 我們的失敗正好補上另一半：只加版本訊號（年齡、位置、softmax 權重）都無效，
  因為它們沒有移除舊關聯。

### B. Key 分離／白化

- **Hopfield Networks is All You Need**（arXiv:2008.02217）：清楚的能量函數下，
  容量取決於 pattern 的可分性；現代 Hopfield 的容量是指數級的。
- 實測：raw key 跨事實 cos 0.742–0.933，中心化後 0.110；查詢端中心化 +11pp。
- 推論：**key 的幾何比 key 的數量重要**。我們已證明相似度不能當身分。

### C. 稀疏／結構化記憶

- **Product Keys**（arXiv:1907.05242）、**Memory Layers at Scale**（arXiv:2412.09764）、
  **Slot Attention**（arXiv:2006.15055）、**Attention Approximates Sparse
  Distributed Memory**（arXiv:2111.05498）。
- 概念：不要讓每個讀取都看整個 bank；用稀疏或結構化定址降低串擾。
- 我們的 `hard read` 失敗是因為**選錯/太硬**，不是因為稀疏本身錯；SDM 的做法是
  以 Hamming 距離選址，且有可靠的位址。

### D. 值端解碼：copy／pointer

- **Pointer Networks**（arXiv:1506.03134）、**CopyNet**
  （arXiv:1603.06393）。
- 我們的症狀是「槽選對了，值還是錯」；copy head 可以直接從記憶內容複製 token，
  繞過 LM head 的解碼瓶頸。

### E. Test-time memory learning

- **Titans: Learning to Memorize at Test Time**（arXiv:2501.00663）、
  **TTT with Self-Supervision**（arXiv:1909.13231）、
  **Learning to (Learn at Test Time)**（arXiv:2310.13807）。
- 概念：記憶的寫入／讀出本身就是被學習的目標（surprise、momentum、delta）。
- 與我們的 `aux(bank)`／`aux(write)` 對應：輔助目標會改變 state 的幾何，但沒有
  改變「寫入規則是什麼」。

### F. 疊加（superposition）

- **Toy Models of Superposition**（arXiv:2209.10652）。
- 32 個記憶向量要裝多個事實，天然會疊加；疊加就是串擾。這解釋了為什麼
  「每多一個事實就掉一點」。

### G. 長序列記憶與基準

- **Recurrent Memory Transformer**（arXiv:2207.06881）、
  **Memorizing Transformers**（arXiv:2203.08913）、
  **Compressive Transformers**（arXiv:1911.05507）、
  **Mamba**（arXiv:2312.00752）、**Universal Transformers**（arXiv:1807.03819）、
  **Neural Turing Machines**（arXiv:1410.5401）。
- 這些是「記憶放在哪」的設計譜系；我們用的是固定大小 recurrent state。

## 3. 對四個失敗的解釋

| 我們量到的 | 文獻解釋 |
| --- | --- |
| 只讀一個 slot 全崩 | superposition（F）＋讀取核太寬（G）；值不是局部化 |
| 相似度 key 分不出事實 | keys 近似平行（B）；線性聯想記憶的串擾 |
| 版本訊號（年齡／位置／權重）都無效 | 它們只加資訊，沒有**移除**舊關聯；delta（A）才是移除 |
| aux(bank)／aux(write) 各贏一邊 | 改的是 loss 幾何，不是寫入規則（E） |

## 4. 重組出的方案（預測，不是結果）

**Delta 寫入 + 完整混合讀出 + 外部版本store + copy head：**

1. **Delta 寫入**（A）：更正時同 key 的舊關聯被投影掉，而不是多留一份。
2. **完整混合讀出**（B0，已知必要）：不遮罩、不硬選。
3. **外部版本 store**（契約）：身分 `(subject, relation)` 由 runtime 給，版本由 store 管。
4. **Copy head**（D）：值直接從被讀出的記憶複製，解「選對槽但值錯」。

**預測**：CORR 會上升而 R4 不崩，因為 delta 是「取代」不是「加訊號」；這是本輪所有
失敗點中唯一沒被試過的寫入語意。

## 5. 最小實驗與否證

| 步驟 | 改動 | 預測 | 否證 |
| --- | --- | --- | --- |
| E1 | 可重現基線＋delta 寫入（學 β） | CORR ≥ 8、R4 ≥ 20 | CORR ≤ 5 → 理論對應錯 |
| E2 | E1＋copy head | R1 ≥ 24 | 沒有提升 → 解碼不是 copy 能解的 |
| E3 | E1＋版本 store | current hit ≥ 80/120 | 仍低 → 值端才是唯一瓶頸 |

每步一份 prereg、同一個基線、同一個 seed、一次跑。

## 6. 已核對的引用

`2008.02217`、`2102.11174`、`2106.06295`、`2501.00663`、`1909.13231`、
`2310.13807`、`2203.08913`、`1911.05507`、`1506.03134`、`1603.06393`、
`2006.15055`、`2209.10652`、`2111.05498`、`2406.06484`、`2412.06464`、
`1907.05242`、`2412.09764`、`2312.00752`、`2207.06881`、`1410.5401`、
`1807.03819`。

（未列出的論文不引用；寧缺勿錯。）
