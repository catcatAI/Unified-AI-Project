<!--
STATUS: archived initial draft; superseded by the completed literature review and novelty assessment at ../plans/CROSS_MODAL_RELATIONAL_TOKEN_ALIGNMENT_RESEARCH_2027-01-01.md
ARCHIVED: 2027-01-02
PURPOSE: Preserve the original proposal wording and hypotheses as research provenance.
-->

<!--
FILE_PATH: docs/06-project-management/plans/CROSS_MODAL_RELATIONAL_TOKEN_ALIGNMENT_RESEARCH_2027-01-01.md
FILE_TYPE: research plan and experiment record
PURPOSE: Test whether within-set typed, directed and higher-order token relations improve cross-modal correspondence beyond geometric and full graph-matching baselines.
VERSION: 7.5.0-dev
STATUS: active
LANGUAGE: zh-TW
LAST_MODIFIED: 2027-01-01
AUDIENCE: researchers, developers, agents
-->

# 跨模態離散 token 關係指紋：研究定位與最小可否證實驗

## 0. 本階段結論

**觀察結果（OBSERVED）：** 在刻意讓幾何表示存在對稱歧義的合成資料中，typed/directed 關係圖能恢復跨模態 token 對應；單靠 raw cosine、LDD 或幾何距離 QAP 無法做到。二階 typed relation-path profile 比一階 in/out-degree profile 更有辨識力。

**關鍵否定結果（OBSERVED）：** 候選二階關係指紋沒有穩定超越完整 typed-directed graph QAP。隨機 typed graph 中 QAP 在三種噪聲下均為 100%；typed cycle 中候選在無噪聲時與 QAP 相近，但在 10%／20% 邊噪聲下明顯落後。配對 bootstrap 差異區間沒有任何條件支持候選優於完整 QAP。

因此目前只支持「關係結構可補足幾何歧義」；**不支持提出一個優於完整圖匹配的新算法**。這一階段不把 two-hop profile 宣稱為新方法。

## 1. 原始構想與研究問題

原始構想不是把不同模態直接投影到同一向量座標，而是：

- 每個模態先形成自己的離散 token／事件集合。
- 觀察 token 相對於同集合其他 token 的差異、關係、方向、順序或上下文。
- 將這些集合內關係結構作為候選語義指紋，再跨模態尋找對應。

例子：聲音中的貓叫、影像中的貓張嘴、文字中的「喵」，不要求三者原始向量座標相同，而是檢查各自集合中與其他 token 的關係是否能提供可比較的對應線索。

本研究問題收斂為：

> 在幾何距離／相似度基線出現歧義時，typed、directed、temporal、context-conditioned 或 higher-order token relations 是否能增加跨模態 correspondence 的可識別性與抗噪性？若完整 typed-directed graph matching 已能同樣或更好地完成任務，則不主張新算法。

## 2. 文獻定位

廣義的相對表示、token-anchor 對齊、集合內距離分布、圖結構匹配及無配對幾何對齊已有先例。不能把「用關係／幾何做跨模態對齊」本身當作新穎性。

### 2.1 直接或高度相鄰先例

- Moschella et al. (ICLR 2023), Relative Representations Enable Zero-Shot Latent Space Communication：以相對 anchor similarity 建立 latent representation。https://mlanthology.org/iclr/2023/moschella2023iclr-relative/
- ASIF (NeurIPS 2023)：以配對多模態資料作 anchors，將表示轉成相對相似度。https://proceedings.neurips.cc/paper_files/paper/2023/hash/3186591903d9db31770ad131adb5ceb4-Abstract.html
- RELIT (ACL 2023)：以少量 paired image-text anchors 的相似度表示未配對樣本。https://aclanthology.org/2023.acl-long.464/
- ReLATE (arXiv:2605.16834 v2)：modality-specific learnable anchors、token×anchor similarity、anchor-wise pooling，並保留 patch-level relative evidence；是 token-level relative-anchor alignment 的直接先例。https://arxiv.org/abs/2605.16834
- AlignMamba (arXiv:2412.00833)：以 Optimal Transport 學習 token-level local cross-modal correspondence，並以 MMD 約束整體模態分布。https://arxiv.org/abs/2412.00833
- STRUCTURE (arXiv:2506.16895)：以多尺度 neighborhood geometry 保留 latent structure，輔助跨模態對齊。https://arxiv.org/abs/2506.16895
- GRAM (arXiv:2412.11959)：以 Gramian volume geometry 衡量並促進多模態幾何對齊。https://arxiv.org/abs/2412.11959
- RCML (arXiv:2508.17497)：以明示語義關係條件引導跨模態特徵抽取及 many-to-many contrastive learning。https://arxiv.org/abs/2508.17497
- HeRA (arXiv:2606.23885)：以 mutual k-nearest-neighbor 局部拓撲對齊多模態 LLM attention heads。https://arxiv.org/abs/2606.23885
- Shared Geometry As A Rosetta Stone (arXiv:2610.09411)：以 Wasserstein Procrustes 和 assignment 對齊無配對、disjoint embedding sets。https://arxiv.org/abs/2610.09411
- Relational Identifiability Hypothesis (arXiv:2610.38509)：研究關係約束能否打破 entity alignment 的對稱歧義。https://arxiv.org/abs/2610.38509
- Identifiable Alignment of Unpaired Representations (arXiv:2611.11460)：明確研究 Local Distance Distributions (LDD)、Gromov-Wasserstein (GW) 及 isometry symmetry 對可識別性的影響。https://arxiv.org/abs/2611.11460
- SUE (NeurIPS 2025)：使用各模態 random-walk matrices 的 spectral embeddings 進行無配對結構對齊。https://proceedings.neurips.cc/paper_files/paper/2025/hash/429b76977aa377ed6dff3b91e9163b40-Abstract-Conference.html

### 2.2 必須分開比較的表示

1. **LDD / unordered distance profile：** 每個點到集合其他點的距離排序或分布；不保留完整點對關係。
2. **GW / full pairwise geometry：** 比較兩集合的完整 pairwise distance structure；是幾何／關係矩陣匹配，不等於 LDD。
3. **Anchor-relative representation：** 以固定或可學習 anchors 表示 token×anchor similarity；不等於每個 token 對其他所有 token 的無序距離。
4. **Typed-directed graph matching：** 邊帶關係型別與方向；必須列為強基線，不能只和 degree profile 比較。
5. **Higher-order relation profile：** 以兩跳或更高階的 typed relation path 統計作節點指紋；本身仍是可由圖結構推導的表示，不能預設新穎。

## 3. 可否證假說

### H1：關係結構能補足幾何歧義

若兩模態向量空間有獨立旋轉，且幾何集合具有對稱性，raw cosine、LDD 與距離矩陣 QAP 不應可靠恢復 token identity；若 typed-directed relation graph 是非對稱且可識別，圖結構方法應能恢復對應。

### H2：二階關係指紋可能比一階統計更穩健

將每個節點的 typed/directed in/out degree 擴展為所有 ordered relation-channel pairs 的 two-hop path in/out counts，可能在 typed cycle 等局部統計重複的圖中增加可識別性。

### H3：不預設高階指紋勝過完整圖匹配

候選 two-hop profile 必須與使用全部 typed-directed adjacency 的 multi-start graph QAP 比較。若候選只勝過一階 degree profile、卻沒有勝過完整圖 QAP，結論只能是「高階 profile 是一種有用的初始化／節點特徵」，不能稱為新 alignment algorithm。

## 4. 最小合成實驗（預登記）

### 4.1 固定資料生成

- 每個集合 12 個 nodes；3 個 relation channels。
- 模態 A 的 embedding 放在正 12 邊形；模態 B 先對 A 的節點重新排列，再施加獨立隨機 2D rotation 和小幅高斯噪聲。
- 因為正多邊形具有旋轉對稱性，幾何距離剖面無法單獨決定唯一節點對應；關係圖是 identity-bearing signal。
- 關係圖條件：
  - random_typed_directed：三個有向 relation channels 的隨機圖。
  - homogeneous_directed_cycle：單一關係型別的有向 cycle，預期 12 個 automorphisms。
  - typed_directed_cycle：cycle 邊隨機帶三種 relation type，通常打破旋轉對稱。
- 邊噪聲：0%、10%、20%；對目標圖按比例刪邊，並加入噪聲邊（加入率為刪邊率的 0.45 倍）。
- 每條件 80 trials；seed 20270101；每個方法使用相同 trial、相同 node permutation。
- 95% bootstrap CI：4,000 次 resampling。候選與完整圖 QAP 使用 paired trial difference bootstrap。

### 4.2 對照方法

| 方法 | 操作 |
|---|---|
| Raw cosine | 原始跨模態 embedding cosine + Hungarian assignment |
| LDD | 每節點到其他節點的距離排序向量 + Hungarian assignment |
| GW/QAP geometry | 對完整 pairwise Euclidean distance matrices 執行 SciPy FAQ quadratic assignment |
| Typed-directed 1-hop | 各 relation channel 的每節點 in/out degree profile + Hungarian |
| Full typed-directed graph QAP | 全部 typed adjacency channels 的共同 QAP objective；degree 初始化 + 32 個 random starts + local pair-swap refinement |
| Candidate two-hop profile | 所有 ordered relation-channel pairs 的兩跳 path in/out counts + Hungarian |

此處 GW/QAP 是 FAQ 對距離矩陣的近似 QAP baseline，不宣稱為精確 GW optimal transport solver。Full graph QAP 是使用完整 typed-directed adjacency 的多起點局部搜尋基線，不宣稱是全域最優解。

### 4.3 指標與停損

- 主要指標：對已知 ground-truth permutation 的 node-level top-1 correspondence accuracy。
- 回報每方法平均值與 95% bootstrap CI。
- 主要比較：two_hop_relation_profile − typed_directed_graph_qap 的 paired bootstrap 95% CI。
- 只有 paired difference CI 下界大於 0，才可稱候選在該條件下有可重現優勢。
- Homogeneous cycle 若 automorphism count > 1，不能要求任意選定的 ground-truth permutation 被唯一恢復；應將低 accuracy 解讀為不可識別性，而非單純演算法失敗。
- 若候選未超越完整 graph QAP，停止新算法主張。

## 5. 實作與可重現性

- Script：scripts/probe_cross_modal_relational_alignment.py
- Tests：tests/research/test_cross_modal_relational_alignment.py
- Results：data/probe_cross_modal_relational/experiment_results.json
- 使用既有 .venv：NumPy、SciPy、NetworkX、pytest；未安裝新依賴。
- 結果 JSON 位於 data/，符合 repo 根目錄 .gitignore 的 /data/* 忽略規則；目前是本機可重現產物，不會出現在 git status。要版本控制結果時，需另行明確決定是否例外追蹤，不在本次變更中修改忽略規則。
- 執行：
  - .venv/bin/pytest -q tests/research/test_cross_modal_relational_alignment.py
  - .venv/bin/python scripts/probe_cross_modal_relational_alignment.py --trials 80 --seed 20270101

## 6. 實際結果（OBSERVED，2027-01-01）

每格為 80 trials 的 top-1 accuracy；括號為 95% bootstrap CI。

### 6.1 完整 typed-directed graph QAP 與候選比較

| Graph | Edge noise | Automorphisms | Full graph QAP | Two-hop profile | Paired Δ（候選−QAP）95% CI |
|---|---:|---:|---:|---:|---:|
| Random typed directed | 0% | 1 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |
| Random typed directed | 10% | 1 | 1.000 [1.000, 1.000] | 0.974 [0.958, 0.988] | −0.026 [−0.041, −0.012] |
| Random typed directed | 20% | 1 | 1.000 [1.000, 1.000] | 0.753 [0.713, 0.793] | −0.247 [−0.286, −0.207] |
| Homogeneous directed cycle | 0% | 12 | 0.081 [0.037, 0.132] | 0.095 [0.076, 0.115] | +0.014 [−0.037, +0.058] |
| Homogeneous directed cycle | 10% | 12 | 0.056 [0.025, 0.094] | 0.091 [0.071, 0.114] | +0.034 [−0.004, +0.069] |
| Homogeneous directed cycle | 20% | 12 | 0.071 [0.046, 0.098] | 0.078 [0.061, 0.096] | +0.007 [−0.026, +0.040] |
| Typed directed cycle | 0% | 1 | 0.945 [0.914, 0.973] | 0.954 [0.938, 0.971] | +0.009 [−0.021, +0.041] |
| Typed directed cycle | 10% | 1 | 0.630 [0.552, 0.703] | 0.510 [0.460, 0.561] | −0.120 [−0.189, −0.053] |
| Typed directed cycle | 20% | 1 | 0.332 [0.268, 0.400] | 0.255 [0.223, 0.289] | −0.077 [−0.150, −0.007] |

### 6.2 結果解讀

1. **幾何基線失效符合預期。** Raw cosine、LDD、距離矩陣 FAQ QAP 在此對稱幾何設定大多接近 1/12 chance level。
2. **關係資訊能打破幾何歧義。** Random typed graph 的一階 profile 在 0% 噪聲達 99.8%，20% 噪聲仍有 66.5%；完整 graph QAP 三種噪聲皆為 100%。
3. **二階 profile 比一階 profile 更有辨識力。** Typed cycle 無噪聲時，一階 profile 58.0%，two-hop profile 95.4%；10% 噪聲時分別為 30.9% 與 51.0%。
4. **但候選沒有勝過完整圖匹配。** Typed cycle 無噪聲時候選 95.4% 與 QAP 94.5% 的 paired difference CI 跨 0；10% 和 20% 噪聲下完整 QAP 明顯較好。Random typed graph 中 QAP 亦優於或等於候選。
5. **對稱反例成立。** Homogeneous directed cycle 的 automorphism count 為 12；所有關係方法皆接近 chance level，two-hop profile 沒有打破圖本身的對稱。

**判定：H1 支持；H2 在部分條件支持；H3 的保守要求成立。沒有證據支持候選 two-hop profile 優於完整 typed-directed graph QAP。**

## 7. 限制與下一個研究閘門

- 這是受控合成 toy probe，不是自然影像／音訊／文字資料上的實證。
- 幾何被刻意設為正多邊形；這用來檢查可識別性，不代表一般 embedding 分布。
- 關係圖目前是離散 typed/directed adjacency；尚未加入真實時間戳、上下文條件、語義關係抽取誤差或跨模態 granularity mismatch。
- FAQ geometry QAP 是近似 baseline；full typed graph QAP 是 32 random starts + local swaps 的 heuristic，並非 exact global optimum。
- 目前未測 partial matching、unmatched contamination、many-to-one correspondence。
- Two-hop profile 是由一階圖結構導出的統計，沒有超越完整圖 QAP，故不可主張額外資訊或算法新穎性。

**下一個研究閘門（單一）：** 只有在加入「靜態 typed graph 無法表達、但跨模態觀測確實共享」的時間／上下文條件後，候選能在同等資訊的 context-aware graph matching 強基線之上取得顯著 paired improvement，才值得繼續新算法方向；否則將本構想定位為關係結構特徵工程／圖匹配應用，結束新穎性主張。

## 8. 證據狀態

- **OBSERVED：** 本地 Git 狀態、Python 依賴、實驗程式、測試結果、80-trial 結果 JSON。
- **INFERRED：** 關係結構可在特定對稱幾何下補足跨模態 correspondence；候選 two-hop profile 不優於 full typed-directed graph QAP。
- **PROPOSED：** 真實跨模態資料、時間／上下文條件、partial matching 的後續測試。
- **UNKNOWN：** 候選在自然多模態資料上的泛化性，以及其是否能超越 context-aware graph matching。


## 9. 第二輪：時間／上下文條件與 partial matching（OBSERVED，2027-01-01）

### 9.1 問題與公平比較

第二輪把靜態圖擴展為 3 個共享 context/time slices，每個 slice 有 2 種 typed directed relation；來源集合 10 nodes，目標集合 12 nodes，其中 2 個是 unmatched distractors。目標圖對真實對應節點施加 0%、10%、20% edge noise，並加入 distractor 節點及其關係。

比較三種方法：
- **Context profile：** 每個節點依 context × relation channel 分別計算 in/out degree，再以 Hungarian 做 injective partial assignment。
- **Context-aware partial graph QAP：** 使用所有 context slices、所有 relation channels 的完整 adjacency tensor，以多起點局部搜尋解 injective partial mapping。
- **Static pooled partial graph QAP：** 先將 context slices 合併（pool）成單一靜態 typed graph，再用相同 partial QAP 求解。

前兩者使用相同 context-indexed graph；第三者使用其 context-pooled 版本。QAP 是多起點局部搜尋 heuristic，不是 exact global optimum。每條件 80 trials，seed 20270102，paired bootstrap 4,000 resamples。

### 9.2 結果

| Edge noise | Context profile | Context-aware QAP | Static pooled QAP | Context QAP − static QAP paired Δ 95% CI |
|---:|---:|---:|---:|---:|
| 0% | 0.9863 [0.9763, 0.9950] | 1.0000 [1.0000, 1.0000] | 1.0000 [1.0000, 1.0000] | 0.0000 [0.0000, 0.0000] |
| 10% | 0.9263 [0.8988, 0.9513] | 0.9988 [0.9963, 1.0000] | 0.9963 [0.9913, 1.0000] | +0.0025 [0.0000, +0.0063] |
| 20% | 0.8288 [0.7950, 0.8625] | 0.9938 [0.9888, 0.9988] | 0.9738 [0.9600, 0.9850] | +0.0200 [+0.0100, +0.0313] |

Context profile − context-aware QAP paired differences were −0.0138 [−0.0250, −0.0050], −0.0725 [−0.0988, −0.0475], and −0.1650 [−0.1988, −0.1325] for 0%, 10%, and 20% noise respectively. Thus the node profile did not beat the full context-aware graph matching baseline.

### 9.3 判讀與研究決策

1. **時間／上下文資訊有條件地提供額外辨識力。** 在 20% edge noise 下，保留 context identity 的 QAP 比先 pool contexts 的靜態 QAP 高 2.0 percentage points；paired 95% CI [+1.0, +3.13] 不跨 0。
2. **低噪聲下沒有觀察到增益。** 0% noise 兩種 QAP 都是 100%；10% noise 的 paired CI 下界為 0，未達預先設定的嚴格優勢條件。
3. **但這不是新算法證據。** context-aware full graph QAP 使用全部 context-indexed edge information，仍明顯勝過 context profile。觀察到的是保留 context 的完整圖匹配，在較高噪聲下比 context pooling 更穩健。
4. **partial matching 在此 toy setting 可運作，但仍很簡化。** unmatched nodes 固定為 2 個 distractors，且 ground truth 是 injective one-to-one；尚未涵蓋多對一、事件切分不一致、未知 context correspondence 或語義關係抽取錯誤。

**判定：** H-temporal（保留共享 context identity 在高噪聲下優於 pooling）於此受控合成條件部分支持；H-new-method（候選 relation profile 超越同等資訊的 context-aware graph QAP）不支持。沒有理由再把 profile 候選稱為新對齊算法。

### 9.4 可重現產物

- Script：scripts/probe_temporal_context_partial_alignment.py
- Tests：tests/research/test_temporal_context_partial_alignment.py
- Results：data/probe_cross_modal_relational/temporal_context_results.json（受 /data/* ignore；本機產物）
- 執行：.venv/bin/pytest -q tests/research/test_cross_modal_relational_alignment.py tests/research/test_temporal_context_partial_alignment.py
- 實驗：.venv/bin/python scripts/probe_temporal_context_partial_alignment.py --trials 80 --seed 20270102

### 9.5 階段結論

本輪已回答預先設定的研究閘門：時間／上下文切片在高噪聲下確實可能保留靜態 pooling 會丟失的辨識訊息；但完整 context-aware graph QAP 已能利用該訊息，候選節點 profile 沒有勝過它。因此，**停止新算法主張**。後續若要做應用研究，應轉向自然跨模態事件資料的 context extraction、關係噪聲與 token/event granularity mismatch 評估；那是應用有效性驗證，不應包裝成目前已有新演算法證據。
