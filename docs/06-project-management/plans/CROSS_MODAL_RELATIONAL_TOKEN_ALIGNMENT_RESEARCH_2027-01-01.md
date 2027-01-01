# 跨模態離散關係表徵與 Token 對應研究

> 日期：2027-01-01  
> 狀態：**研究立項／文獻初篩完成；形式化與實驗尚未完成**  
> 類型：研究計畫（不是已驗證技術，也不是既有多模態管線的完成報告）  
> 對應 PISC task：`cross-modal-relational-token-alignment`（revision 3）

## 1. 研究起點

原始問題不是「如何把不同模態的 embedding 投影到同一個向量空間」，而是：

> 若每個模態先在自己的 token 集合內形成相對關係結構，能否利用 token 相對於集合中其他 token 的差異／關係模式，辨識另一模態中對應的 token？

例子：音訊中的貓叫聲 token、影像中貓張嘴發聲的視覺 token，以及文本中的「喵」token，可能沒有可直接比較的原始座標；但它們在各自集合中的關係結構，是否帶有可用來尋找跨模態對應的訊號？

「差異」目前尚未定義。它可能是 anchor-relative difference vectors、距離剖面、局部鄰域、關係圖、幾何／拓撲不變量，或條件分布。不得在實驗前把其中任一種當成已確立的定義。

## 2. 研究假說（待否證）

**H1 — 關係指紋假說：** 對 token (x_i)，由其相對於同一模態集合中其他 token 的關係構成的表示，可能比原始 embedding 相似度更能抵抗模態特有的座標變換，並提供跨模態 token 對應訊號。

**H2 — 可識別性條件假說：** 關係指紋只有在集合關係足以打破對稱性、且跨模態共享的關係具有穩定性時，才可能識別對應；若存在關係圖自同構、概念碰撞或上下文改變，對應可能不唯一。

**H3 — 有限配對資料假說：** 若 H1 成立，關係結構可能降低對大量一對一配對標註的依賴；這不等於無監督或無配對對齊已成立，必須分開測試。

這些是假說，不是研究結論。

## 3. 與既有方法的區別

研究不能把「使用幾何／拓撲／關係」本身當成新穎性。需要比較的具體對象是：**以每個 token 為 anchor，從同一離散集合中其他 token 的相對差異／關係組成可比較指紋，再用指紋恢復跨模態對應。**

必須區分以下表示層級：

1. 原始 embedding cosine／線性映射。
2. 全局距離矩陣、Gram matrix、RSA／CKA。
3. 局部鄰域與拓撲（例如 kNN、鄰域重疊）。
4. 關係圖與 graph matching。
5. Anchor-relative 差分向量集合（候選核心方法）。
6. Trajectory／conditional distribution 表示。

其中 2–4 與本研究有明顯交集；第 5 項是否真正帶來不同的可識別性或穩健性，尚待形式化和實驗證明。

## 4. 初步文獻定位

以下是第一輪候選文獻清單。此清單用於定位鄰近研究，不代表已完成逐段全文審查、複現或出版狀態核驗。

| 工作 | 主要相關性 | 與本研究的差異／待核對點 |
|---|---|---|
| STRUCTURE, *With Limited Data for Multimodal Alignment, Let the STRUCTURE Guide You* (2025), [arXiv:2506.16895](https://arxiv.org/abs/2506.16895) | 多尺度鄰域幾何保留單模態 latent structure，配合少量配對資料對齊 | 需核對其局部結構是否已涵蓋 anchor-relative token 指紋 |
| GRAM, *Gramian Multimodal Representation Learning and Alignment* (2024/ICLR 2025), [arXiv:2412.11959](https://arxiv.org/abs/2412.11959) | 以 Gramian volume／幾何關係促進多模態對齊 | 主要操作向量集合幾何，不等同候選的 anchor-relative 差分集合 |
| RCML, *Multimodal Representation Learning Conditioned on Semantic Relations* (2025), [arXiv:2508.17497](https://arxiv.org/abs/2508.17497) | 以語義關係條件引導跨模態特徵與 many-to-many 對比學習 | 關係是明示條件訊號；本研究關注能否從模態內集合關係推得對應 |
| *Meaning Representations from Trajectories in Autoregressive Models* (2023), [arXiv:2310.18348](https://arxiv.org/abs/2310.18348) | 以後續 trajectory 分布作為表示，涉及 image/text 比較 | 條件分布式表示，並非直接的集合內 anchor-relative 差分指紋 |
| AlignMamba (2024), [arXiv:2412.00833](https://arxiv.org/abs/2412.00833) | Optimal Transport 學習跨模態 token-level correspondence，MMD 處理全局分布 | 是重要 token matching 基線；需比較是否能在相同資料條件下達到同等效果 |
| HeRA, *Mind the Heads: Topological Representation Alignment for Multimodal LLMs* (2026), [arXiv:2606.23885](https://arxiv.org/abs/2606.23885) | 以 mutual kNN 對齊 attention heads 的局部拓撲 | 對齊單位與本研究 token-level anchor 指紋不同；需核對全文方法 |
| *Shared Geometry As A Rosetta Stone: Cross-Modal Alignment Without Paired Data* (2026), [arXiv:2610.09411](https://arxiv.org/abs/2610.09411) | Wasserstein Procrustes，聯合推斷對應與幾何映射，研究無配對對齊 | 對「共享幾何可否找對應」已非常接近；必須精確比較假設、可識別性與演算法 |
| *Leaving the Cave by Breaking the Symmetry: Identifiable Structure Can Enable Cross-Lingual Generalization* (2026), [arXiv:2610.38509](https://arxiv.org/abs/2610.38509) | 研究關係結構打破替代對應、使 entity alignment 可識別的條件 | 提醒共享結構不保證唯一對應；需把對稱性與可識別性納入本研究核心分析 |

### 文獻初篩結論

- 多模態幾何對齊、鄰域拓撲、關係學習、token matching、無配對幾何對齊都已有相關研究。
- 因此目前**不能宣稱**「以關係結構做跨模態對齊」是新方法。
- 候選研究差異只能暫定為：anchor-relative 的離散關係指紋是否有獨立、可形式化的性質，並在特定條件下改善 token 對應的可識別性、資料效率或抗變換能力。
- 2026 年候選文獻及所有出版資訊仍需以論文全文、正式出版頁面及引用脈絡再次核驗。

## 5. 最小形式化方向

令模態 (m) 的 token 集合為 (X^{(m)} = \{x_1,\ldots,x_n\})，對 anchor token (x_i) 定義候選關係指紋：

[
R_i^{(m)} = \{\phi(x_i,x_j; X^{(m)}) : j \ne i\}
]

其中 (phi) 尚未指定。候選包括：

- 差分：(x_j-x_i)（對旋轉等變，但不天然跨模態可比）。
- 距離：(d(x_i,x_j))（對等距變換不變，但可能丟失方向資訊）。
- 排序／鄰域：距離排名、kNN membership。
- 關係標籤：由 token pair 或局部子圖計算的關係類型。
- 多尺度描述：不同鄰域半徑下的關係摘要。

不能直接把集合當成可排序向量；需明確定義 permutation-invariant 的比較函數 (D(R_i^{(a)},R_k^{(b)}))，並分析其不變性、資訊損失、計算成本與可識別性。

## 6. 最小實驗設計

### 6.1 合成資料先行

建立共享 latent concepts，為每個模態產生不同觀測：

[
z_i \mapsto f_m(z_i) + \epsilon_i^{(m)}
]

逐步加入模態特有旋轉、尺度變換、非線性扭曲、噪聲、缺失 token、集合污染及上下文變化。保留 ground-truth correspondence，才能量測是否真的恢復對應。

### 6.2 必須比較的基線

- Raw cosine retrieval。
- Linear mapping／Procrustes。
- RSA／CKA 或距離矩陣比較。
- kNN neighbourhood overlap。
- Graph matching／Gromov-Wasserstein。
- Optimal Transport token matching（AlignMamba 類基線）。
- 候選 anchor-relative relation fingerprint。

所有方法使用相同資料切分、相同配對標註預算及相同候選集合。

### 6.3 指標

- Cross-modal retrieval Top-1、MRR、Recall@k。
- Ground-truth correspondence recovery rate。
- False alignment rate（錯誤配對率）。
- 對噪聲、缺失、污染、座標變換的穩定性。
- 對集合組成／上下文變動的敏感度。
- 計算與記憶體成本。

### 6.4 必須設計的反例

1. 不同概念具有偶然相似的局部幾何。
2. 同一概念在不同上下文中關係改變。
3. 非一對一對應：同義詞、同音異義、多義、不同粒度 tokenization。
4. 關係圖存在 automorphism，導致多個同樣合理的對應。
5. 集合加入大量無關 token 後，anchor 指紋被稀釋或改變。
6. 模態特有的語義因素使局部結構不共享。

## 7. 預先判定與停止條件

- 若候選方法在控制變換後不優於簡單距離／鄰域基線，則不應以「新表示」為由繼續擴張。
- 若只在合成資料有效，必須標記為合成條件下的結果，不外推到真實多模態語義。
- 若改善只來自更多參數、更多配對資料或更強 encoder，不能歸因於關係指紋。
- 若對稱性使 ground-truth correspondence 不可識別，應報告不可識別，不可用任意 tie-break 當成功。
- 在通過合成資料反例前，不進入大型模型整合或大規模訓練。

## 8. 目前狀態與完成範圍

| 工作 | 狀態 |
|---|---|
| 原始構想與研究問題保存 | 完成 |
| 第一輪鄰近文獻清單 | 初步完成，待全文核驗 |
| 與既有幾何／拓撲／OT 方法區分 | 初步完成 |
| 候選數學形式 | 已列方向，未定稿 |
| 可識別性與反例分析 | 已提出問題，未完成證明 |
| 合成資料最小實驗 | 未實作 |
| 真實跨模態資料驗證 | 未開始 |
| 新穎性／學術貢獻判定 | 未成立 |

**本研究目前只到「值得做最小形式化與反證實驗」的程度。** 不宣稱已發現新方法，也不宣稱多模態語義已能由集合關係恢復。

## 9. 來源與紀律

- 本文件保存第一輪研究定位；每篇論文需在後續全文審查時補上精確方法、資料集、評估設定、限制與正式出版資訊。
- 研究假說、文獻已知事實、實驗觀察、推論與未驗證事項必須分開記錄。
- 既有 `docs/multimodal/MULTIMODAL_PIPELINE.md` 描述的是專案既有 vision/audio pipeline 與 shared latent space；本研究是新的研究問題，不能將既有 pipeline 的完成狀態當成本研究已實作或已驗證。


---

# 10. 第二階段文獻審查與新穎性判定（2027-01-01）

> 本節是對第一輪初篩的全文／正式出版資訊補充。範圍：截至 2027-01-01 可查得的核心先例與理論基線。這是文獻審查結論，不代表已完成實驗或數學證明。

## 10.1 最直接先例：ReLATE

**ReLATE: Learning Relative Representations for Post-Hoc Multimodal Alignment**，Shiwon Kim、JaeSeong Hong、Yu Rang Park，arXiv:2605.16834，v1 於 2026-05-16 提交，v2 於 2026-11-01 修訂。arXiv 頁面標示已投稿 IEEE；截至本文件日期，不把它描述成已正式接受的期刊論文。

其方法已直接覆蓋「token/local feature 以相對關係表示，再用於跨模態對齊」：
1. 凍結獨立預訓練的 vision 與 language encoder。
2. 在各模態特徵空間內學習 modality-specific anchors。
3. 每個 image patch / text token 與該模態 anchors 計算 cosine similarity，形成 token × anchor 相對表示。
4. 以 Anchor-wise Similarity Pooling 對每個 anchor 分別加權聚合 token 證據。
5. 使用配對 image-text 樣本的 sample-level symmetric contrastive objective，聯合學習兩邊 anchors；不使用 patch-word 對應標註或 local alignment loss。
6. 在推論時，保留 patch 級 relative representation，應用於 segmentation 與 phrase grounding。

**判定：**這是本構想最直接的先例。它已經證明相對 anchor 座標可承載局部 token 證據，且能用於細粒度視覺－文字任務。因此，「以 token 的相對關係而非原始 embedding 進行跨模態對齊」不能作為本研究的新穎性主張。

**尚存差異：**ReLATE 的座標由可學習 anchors 定義，並以配對樣本訓練 anchors；本研究原始直覺則可能是每個 token 相對於當前離散集合內其他 token 的內生關係結構，並希望直接恢復 token-to-token correspondence。兩者不同，但這個差異本身尚不足以構成貢獻，必須證明它提供了 ReLATE 沒有的可識別性、監督效率或跨模態泛化能力。

## 10.2 相對表示的先行基礎：不是 2026 年才出現

- **Relative Representations Enable Zero-Shot Latent Space Communication**（Moschella et al., ICLR 2023）：以樣本對固定 anchors 的相似度作為替代座標，利用角度／等距不變性促進不同 latent spaces 的溝通。相對表示本身已有成熟先例。
- **ASIF: Coupled Data Turns Unimodal Models to Multimodal without Training**（Norelli et al., NeurIPS 2023）：以少量配對 image-text data 作為共同 anchors，不訓練即可建立共同表示；每一維可解釋為輸入對某個多模態資料項目的相似度。
- **Weakly Supervised Vision-and-Language Pre-training with Relative Representations（RELIT）**（Chen et al., ACL 2023）：以少量配對 image-text pairs 作 anchors，將未配對影像與文字表示成對 anchors 的相似度，進行弱監督檢索／生成與預訓練。

這些工作與 ReLATE 構成連續的研究脈絡：relative representation、paired reference anchors、token-level anchor evidence。不能將「使用 anchors 建立相對座標」重新包裝成新概念。

## 10.3 集合內關係指紋的數學位置：距離剖面與圖匹配已有先例

將原始想法具體化為：
`R_i = { phi(x_i,x_j; X) : j != i }`
後，必須先區分三種完全不同的資料結構：

**A. 無序距離多重集合**
若 `phi(x_i,x_j)=d(x_i,x_j)`，而不保留其他 token 的身份或順序，則 `R_i` 是 token 到集合其他點的距離剖面／局部距離分布。這與 **Local Distance Distributions (LDD)** 有直接數學重疊。2026 年的 **Identifiable Alignment of Unpaired Representations**（Syrota et al., arXiv:2611.11460）明確將每個點到隨機其他表示的距離分布作為指紋，並以 LDD 線性規劃及 Gromov–Wasserstein (GW) coupling 尋找跨集合對應。論文還指出：兩點若有相同 LDD，LDD 方法就可能無法區分；完整 GW 保留更多兩兩關係，但優化非凸。

**B. 完整兩兩關係矩陣**
若保留所有 token pair 的關係，便得到距離矩陣／關係矩陣。跨模態對應可寫成尋找 coupling 或 permutation，使兩邊的 pairwise relations 一致。這正是 graph matching、Gromov–Wasserstein、Graph Optimal Transport 等方法的核心形式。**Graph Optimal Transport for Cross-Domain Alignment**（Chen et al., ICML 2020）已將跨域 entity alignment 寫成 node matching 與 edge-structure matching，並用 Wasserstein／Gromov–Wasserstein 推斷對應。

**C. 可學習 reference anchors**
若每個 token 對一組 anchors 計算相似度，則屬於 relative representations；ReLATE 已將此方式推進到 patch/token 級局部證據與跨模態對齊。

因此，若 `R_i` 只是距離多重集合，它與 LDD 重疊；若保留完整兩兩關係，它與 GW／圖匹配重疊；若改用 learnable anchors，它與 relative representation／ReLATE 重疊。**目前尚未找到足以支持「這種一般性表示是全新」的證據。**

## 10.4 其他已核驗的關鍵鄰近研究

| 研究 | 已核驗定位 | 對本研究的意義 |
|---|---|---|
| Graph Optimal Transport for Cross-Domain Alignment（Chen et al., ICML 2020） | 跨域 entities 建圖，分別用 WD 匹配節點、GWD 匹配邊關係 | token correspondence + pairwise structure matching 已是明確研究路線 |
| Position: The Platonic Representation Hypothesis（Huh et al., ICML 2024） | 跨模型／跨模態表示可能呈現相似的資料點幾何 | 提供共享幾何的動機，但不是保證；須檢查資料與模型條件 |
| STRUCTURE（Gröger et al., NeurIPS 2025） | 凍結單模態 encoder，以鄰域幾何正則化少量配對資料的對齊 | 鄰域幾何保留已具正式會議成果 |
| Learning Shared Representations from Unpaired Data / SUE（Yacobi et al., NeurIPS 2025） | 從各模態獨立建構的 random-walk matrices 做 spectral embedding，主要依賴 unpaired data，再用極少 paired samples 對齊 | 不依賴逐樣本配對的模態內關係結構，已經可以建立共享表示 |
| AlignMamba（Li et al., CVPR 2025） | Optimal Transport 學習跨模態 token-level correspondences，MMD 處理全局分布差異 | 直接 token matching 的重要基線 |
| Shared Geometry as a Rosetta Stone（Schnaus et al., 2026, arXiv:2610.09411） | Wasserstein Procrustes + 幾何初始化，在無 paired examples 下對齊獨立 embedding sets；使用 CKA／cluster geometry 與 assignment | 無配對跨模態幾何對齊已有新進展，但論文指出主要恢復的是 coarse structure |
| Identifiable Alignment of Unpaired Representations（Syrota et al., 2026, arXiv:2611.11460） | pullback data metric、metric-measure spaces、GW/LDD coupling；以資料分布是否打破所有對稱性刻畫 alignment map 的可識別性 | 與「每個點相對集合其他點的距離指紋」極接近，且提供明確可識別性理論 |
| Leaving the Cave by Breaking the Symmetry（Riemenschneider & Frank, 2026, arXiv:2610.38509） | 受控雙語 Transformer 中，關係結構可排除替代 entity 對應；共享子空間本身不保證 token/entity alignment | 直接支持必須研究對稱性、關係充分性與 token-level identifiability |
| HeRA / Mind the Heads（Caffagni et al., 2026, arXiv:2606.23885；後續版本標示 NeurIPS 2026） | 以 mutual kNN 拓撲訊號在 attention-head 級別對齊視覺與語言表示 | 局部鄰域拓撲已進入 MLLM head-level alignment |

另：**Meaning Representations from Trajectories in Autoregressive Models** 已正式發表於 ICLR 2024（不是僅 2023 preprint）；它用 autoregressive continuation trajectories 的分布作語義表示，並延伸至多模態模型。它屬於 distributional/trajectory 表示的鄰近路線，不是本研究的直接 token-set distance fingerprint 先例。

## 10.5 兩個核心問題的正式回答

### 問題一：學界是否已有「每個 token 相對於同一離散集合其他 token 的關係指紋」先例？

**回答：廣義上有，狹義的完全相同形式尚未確認。**

- 「相對 anchors 的表示」：已有 ICLR 2023、ASIF、RELIT、ReLATE。
- 「token-level 相對 anchor 證據」：ReLATE 已直接涵蓋 patch/token × learnable-anchor similarity、anchor-wise token pooling 及 patch 級推論。
- 「每個點相對集合其他點的距離分布」：LDD 已涵蓋。
- 「完整集合內 pairwise relations 尋找跨集合對應」：GW、graph matching、GOT 已涵蓋。
- 「無配對跨模態共享幾何」：SUE、Wasserstein Procrustes 等已涵蓋。
- 「關係結構何時足以唯一識別 entity/token」：2026 年的 Relational Identifiability 與 NGMA 工作已開始直接處理。

因此，不應宣稱「學界尚未做過集合內關係式跨模態對齊」。比較準確的說法是：**尚待核對是否存在一種特定的 token-level、多關係／高階／上下文條件化關係指紋，能在上述方法失效的條件下，仍以可識別方式恢復跨模態 token correspondence。**

### 問題二：它能否真的辨識對應，比既有方法更可靠？

**回答：理論上有條件可行；但目前沒有證據證明原構想能優於既有方法。**

必要條件至少包括：
1. 各模態的 token 集合必須對應到可比較的潛在事件／概念／結構，而非只是任意切分的序列位置。
2. 所選關係 `phi` 必須在跨模態轉換下保留足夠訊號；原始差分向量通常不能直接跨不同座標系比較。
3. 關係結構必須能區分目標 token。若兩點有相同距離剖面，或整體關係圖存在非平凡 automorphism，單靠這些關係無法唯一判定對應。
4. tokenization、時間尺度、粒度與對應數量需允許 many-to-many／partial matching；不能預設每個 token 都有唯一對應。
5. 必須有獨立 ground truth 或可靠評估協議，避免把「關係相似」循環定義成「語義相同」。

目前文獻已證明：距離／幾何結構可提供跨模態對應線索；在明確假設與對稱性被打破時，無配對 alignment 可以可識別。但這不等於任意多模態 token 的內部關係都共享同一結構，也不等於真實音訊、影像、文字中的 token 可直接一對一對齊。

## 10.6 原構想剩餘可研究的具體問題

研究焦點應從「發明一種新的相對表示」改為：

> **在不同模態的離散 token 集合之間，何種最小的內生關係資訊（pairwise、typed/directed、temporal、context-conditioned 或 higher-order relations），足以在無逐 token 配對監督下，恢復可識別的局部／事件對應？它在何種對稱性、集合污染、粒度差異與模態特有變化下失效？**

可能值得研究的差異不再是「距離集合」本身，而是經實驗證明的下列任一點：
- 關係是有方向、有類型、帶時間或上下文條件的，而不是純 scalar distance。
- token 指紋包含高階局部子圖／超圖／關係 motif，能區分 pairwise distance profile 無法區分的點。
- 可在不同 token 數量、缺失、partial overlap、many-to-many 對應下恢復對應，並有明確不確定性。
- 在 ReLATE 所需 paired sample supervision 之外，能以更少配對甚至無配對資料工作；但必須與 NGMA、SUE、GW 等無配對方法公平比較。
- 不只在 image-text，而是在 audio-image-text 等異質模態上，對事件層級的局部對應有可重現增益。

這些都是候選研究問題，不是已證實的新穎性。

## 10.7 建議的下一階段最小實驗（不是本階段未完成項）

下一階段只需一個可否證的合成實驗，不先做大型模型整合：
1. 產生同一 latent event set 的兩至三個模態觀測，模態間施加不同旋轉、非線性變換、尺度、噪聲與不同 token 數量。
2. 對每個 token 建立三種候選描述：距離剖面/LDD、完整 pairwise relation graph、typed/directed/temporal higher-order signature。
3. 以相同資料條件比較 raw cosine、ReLATE 類 anchor-relative baseline、STRUCTURE/kNN、GW/NGMA、SUE 類 spectral baseline。
4. 加入可控 automorphism、重複概念、上下文交換、缺失 token、outlier pollution 與 many-to-many ground truth。
5. 報告 correspondence Top-1/MRR、partial matching F1、錯誤對齊率、校準後的不確定性、計算成本。
6. 先驗停止條件：若高階／typed relation 在控制參數量與資料量後，未能在任何清楚界定的困難條件下超越 LDD/GW/ReLATE/SUE 基線，就停止把它當作獨立新方法，保留為既有方法的表示分析或應用研究。

## 10.8 本階段結案判定

| 項目 | 結論 |
|---|---|
| 既有相對表示／anchor-based alignment 是否存在 | **是，且早於 2026** |
| token-level relative anchor 對齊是否存在 | **是，ReLATE 是直接先例** |
| 集合內距離剖面是否存在 | **是，LDD** |
| 完整 pairwise relation matching 是否存在 | **是，GW／graph matching／GOT** |
| 無配對跨模態對齊是否存在 | **是，SUE、Wasserstein Procrustes 等** |
| 關係結構可識別性是否有人研究 | **是，NGMA 與 Relational Identifiability** |
| 原始構想是否已證明為新方法 | **否** |
| 是否證明原構想無研究價值 | **否** |
| 是否值得進入最小形式化／反證實驗 | **有條件值得；研究問題必須收斂到現有方法未解的失敗條件** |

**本階段狀態：文獻定位與兩個核心問題的初步研究結案。** 目前最重要的結論不是「找到一個新方法」，而是確認原始廣義構想與多條既有研究路線高度重疊，尤其 ReLATE、LDD、GW/NGMA。後續若要形成研究貢獻，必須以明確的失敗條件、可識別性或高階關係增益作為切入點。

### 本節主要核驗來源

- ReLATE, arXiv:2605.16834 v2 (2026-11-01): https://arxiv.org/abs/2605.16834
- Relative Representations Enable Zero-Shot Latent Space Communication, ICLR 2023: https://openreview.net/forum?id=SrC-nwieGJ
- ASIF, NeurIPS 2023: https://proceedings.neurips.cc/paper_files/paper/2023/hash/3186591903d9db31770ad131adb5ceb4-Abstract.html
- RELIT, ACL 2023: https://aclanthology.org/2023.acl-long.464/
- Graph Optimal Transport for Cross-Domain Alignment, ICML 2020: https://proceedings.mlr.press/v119/chen20e.html
- STRUCTURE, NeurIPS 2025: https://proceedings.neurips.cc/paper_files/paper/2025/hash/dee8f820d86aca28ab0328a9243020f9-Abstract-Conference.html
- SUE, NeurIPS 2025: https://proceedings.nips.cc/paper_files/paper/2025/hash/429b76977aa377ed6dff3b91e9163b40-Abstract-Conference.html
- AlignMamba, CVPR 2025: https://arxiv.org/abs/2412.00833
- Shared Geometry as a Rosetta Stone, arXiv:2610.09411: https://arxiv.org/abs/2610.09411
- Identifiable Alignment of Unpaired Representations, arXiv:2611.11460: https://arxiv.org/abs/2611.11460
- Leaving the Cave by Breaking the Symmetry, arXiv:2610.38509: https://arxiv.org/abs/2610.38509
- HeRA, arXiv:2606.23885: https://arxiv.org/abs/2606.23885
- Meaning Representations from Trajectories in Autoregressive Models, ICLR 2024: https://proceedings.iclr.cc/paper_files/paper/2024/hash/ac1887299ee703ba4e54f8c102161213-Abstract-Conference.html


## Follow-up: temporal/context-conditioned partial alignment

A separate synthetic probe now tests whether preserving context-indexed typed/directed graph slices helps partial alignment with unmatched target distractors. Its result and limits are recorded in [TEMPORAL_CONTEXT_PARTIAL_ALIGNMENT_RESULTS_2027-01-02.md](TEMPORAL_CONTEXT_PARTIAL_ALIGNMENT_RESULTS_2027-01-02.md). This is a follow-up representation study, not evidence that the two-hop profile is superior to full graph matching: the context profile lost to the context-aware partial QAP in all tested noise conditions. Context retention showed a narrow benefit over static pooling only at 20% relation noise.
