# 三角度照片體積估計研究與 100 kcal 精度改進規格 v1

日期：2026-12-25
定位：結合最新多視角食物體積估計文獻、本專案現有 3-view 實作（commit `9174d98`）診斷、以及免作弊自測迭代協議，作為將三角度照片熱量誤差收斂至 **≤ 100 kcal** 的技術藍圖。

核心原則維持不變：**Recipe candidates may explain hidden calories, but are not visual proof.** 本文件所有改進屬於網頁粗估／多視角幾何流程（`coverage_validated = False`），不得破壞嚴格模式 `photo_energy_estimate` 契約與紅線稽核（R1–R4）。

---

## 1. 文獻研究：三角度照片估算食物體積的四大方法與選型

綜整近年多視角食物體積估計文獻（Shape-from-Silhouette / Visual Hull、Surface of Revolution 旋轉體積分、Plate/Container Geometric Prior、MetaFood3D / VolTex / Bowl-Thickness Modeling），針對「**三角度智慧型手機照片（俯視 ~90° + 斜拍 ~30° + 水平平視 ~0°）**」且受限於本專案輕量 CPU／OpenCV／Gemini 架構（**不安裝 PyTorch、SAM、Depth Anything 等重型權重**），各方法評估如下：

| 方法 | 核心原理 | 優勢 | 限制與適用對象 | 本專案採用策略 |
| --- | --- | --- | --- | --- |
| **A. 旋轉體數值積分（Surface of Revolution / Disk-Washer Integration）** | 從 0° 平視照擷取碗／杯外壁輪廓 $r_{\text{out}}(z)$，扣除壁厚與外緣法蘭，以數值積分 $V = \pi \int_{z_0}^{z_{\text{fill}}} r_{\text{in}}(z)^2 dz$ 算容積 | 精準捕捉弧形碗壁、收口碗、直壁外帶碗，比單一圓台（frustum）＋固定 `ROUNDED_BOWL` 誤差低得多；純 OpenCV 毫秒級運算 | 假設截面具對稱性；若容器為橢圓或圓角矩形（如超商微波碗），需搭配俯視照長寬比與形狀係數修正 | **核心採用（碗／杯／外帶容器）**：在 Gemini `container_box_2d` 內以 OpenCV 描繪左右外壁輪廓，並融合俯視照截面形狀 |
| **B. 三視角輪廓切割與面積融合（3-View Silhouette Carving / Visual Hull）** | 在三張照片的 Gemini 框內做前景切割（Lab 色差／GrabCut），將 3D 體素網格投影回三視角取交集，或以俯視真實輪廓面積 $A_{\text{top}}$ 結合平視／斜視高度曲線 $h(x)$ | 解決「矩形框留白過多（`PLATE_FILL = 0.6–0.85` 粗估）」與「單一尖峰撐高整塊框高」問題；對無紋理、反光食物比立體匹配（MVS）穩健 | 盤上多道菜嚴重互擋時，平視輪廓會重疊；需先判斷遮擋並對被擋菜色回退至盤緣幾何估算 | **核心採用（盤裝菜與主食）**：先以 OpenCV 計算俯視真實前景面積與平視剖面高度分布，再視相機姿態可解程度做 3D 體素交集 |
| **C. 針孔相機 EXIF 焦距＋跨視角尺度一致性校正（Pinhole EXIF & Cross-View Consistency）** | 由 EXIF 35mm 等效焦距 $f_{\text{px}}$ 與卡片像素尺度 $s$ 直接反推相機距離 $C = f_{\text{px}} \cdot s$，取代寫死的 `30–50 cm` 假設；用俯視與平視對同一容器寬度的一致性偵測視差（parallax） | 消除「俯視碗口離手機較近的透視放大」誤差與「平視卡片未與碗中心同距」造成的 $s^3$ 立方體積誤差 | 截圖或經通訊軟體壓縮的照片會遺失 EXIF，需保留無 EXIF 時的安全退路 | **核心採用（所有三視角）**：`src/ui/adapter.py` 已實作 `lens_of()`，應接入 `rough_volume`／`multi_view`／`portions` |
| **D. 單張／多張深度網路與神經重建（Depth Anything / NeRF / 3DGS / SAM2）** | 深度網路估計稠密深度圖或以多視角神經表面重建 | 任意不規則形狀表達力強 | 需數百 MB–數 GB 模型權重與 GPU，且僅 3 張大基線靜態照不足以訓練穩定 NeRF/3DGS；超過本專案記憶體與離線部署限制 | **不採用**：禁止為調參擅自下載重型權重或引入 GPU 依賴 |

---

## 2. 本專案現有 3-View 實作診斷（截至 commit `9174d98`）

目前專案已具備完整三視角資料流：
- 辨識與框選：`src/detection/gemini_vision.py`（`recognize_foods_gemini`、`recognize_side_view`、`recognize_profile_view`）
- 幾何與體積：`src/portion/multi_view.py`（`vertical_card_scale`、`profile_measure`、`profile_volume`、`bowl_volume`、`view_estimate`）、`src/portion/plate_view.py`、`src/portion/plate_rim.py`、`src/portion/rough_volume.py`、`src/portion/card_locator.py`
- 營養與層狀碗：`src/portion/nutrition_model.py`（`rebalance_layered_bowl_components`、281 種 TFDA 食材與烹調油糖）
- 串接：`src/ui/portions.py`（`side_views`、`_with_profile`、`_with_side`、`portion_rows`）、`src/ui/adapter.py`（`lens_of`）

但逐行檢視現有程式碼後，存在 **7 個可直接造成 > 100 kcal 系統誤差的明確幾何與物理盲點**：

### 盲點 1：`profile_volume` 計算碗體積時忽略俯視照截面形狀，硬把所有碗當正圓
- **位置**：`src/portion/multi_view.py` `profile_volume()`（碗／杯分支）
- **問題**：僅取平視照的 `rim_meas = cw_px * scale` 作為直徑，代入正圓面積 $\pi (D/2)^2$，完全沒有使用俯視照的 `top_w`、`top_h`！
- **影響**：實務上常見的**橢圓碗、圓角方形微波碗（如超商燴飯／咖哩碗）、長方餐盒**，若寬深比為 `1.25 : 1`，單看平視長邊當圓直徑會高估 **+25%**；且圓角矩形（squircle）面積係數約 `0.88–0.92`，與正圓 `0.785` 相差 **+12%–17%**。
- **物理修正方向**：結合俯視照高度修正後的 `(top_w_corr, top_h_corr)` 長寬比（以及 OpenCV 內緣輪廓面積比 $k_{\text{shape}} = A_{\text{contour}} / (W \cdot H)$）計算真實截面面積。

### 盲點 2：寬法蘭外緣（Flange Lip）與厚碗壁被當成內部食物腔體
- **位置**：`src/portion/multi_view.py` `profile_measure()`、`profile_volume()`、`bowl_volume()`
- **問題**：`container_box_2d` 框的是「容器最外緣（含寬塑膠法蘭、提耳或厚陶瓷壁）」。若外寬 18 cm、兩側法蘭各 1.2 cm（內腔僅 15.6 cm），面積按平方放大 $(18/15.6)^2 = 1.33$，直接**高估體積 +33%**！
- **物理修正方向**：
  1. 俯視照與斜視照區分**外緣（outer rim）**與**內口徑（inner opening）**（例如以 OpenCV 尋找碗口白色塑膠邊／陶瓷唇邊內側邊界，或於 prompt 明確回報內口框與外框並做 CV 邊緣精修）。
  2. 在平視照追蹤碗身外壁斜線（去除上方外突的法蘭唇邊），扣除合理壁厚（薄塑膠 ~0.2 cm、厚陶瓷 ~0.5–0.7 cm）與碗底圈足高度（`BOWL_BOTTOM_CM`）。

### 盲點 3：未利用 EXIF 焦距反推相機距離，且缺乏「俯視 vs 平視」視差一致性檢查
- **位置**：`src/ui/adapter.py`（已讀 `lens`）→ `src/portion/rough_volume.py` / `src/portion/multi_view.py`（未傳入 `top_lens` / `profile_lens`）
- **問題**：
  1. 俯視照的碗口離桌面高 $H$，透視放大率為 $C/(C-H)$，目前 `TOP_CAMERA_CM` 寫死 `(30, 40, 50)`，而有 EXIF 焦距時實際高度就是 $C = f_{\text{px}} \cdot s_{\text{top}}$。
  2. 俯視照若使用者**手持卡片懸空**（卡片高度靠近碗口而非貼在桌面），再套用 $(C-H)/C$ 會重複縮小；反之平視照若直立卡片比碗中心更靠近鏡頭 4 cm（在 30 cm 拍攝距離下），`cm_per_px` 偏小 13%，立方後體積直接少算 **-35%**！
- **物理修正方向**：
  1. 傳入 EXIF `lens` 計算真實相機高度 $C$ 與距離 $D$。
  2. 利用「俯視照修正後碗口寬度」與「平視照直立卡片換算碗口寬度」做跨視角比對；出現顯著落差時修正透視深度偏移或輸出不確定度警告，而不是盲信單張尺度。

### 盲點 4：碗身仍用單一圓台（Frustum）＋粗略係數，未用平視照真實輪廓積分
- **位置**：`src/portion/multi_view.py` `frustum_volume()`、`profile_measure()`
- **問題**：依賴 Gemini 的 `base_box_2d` 估計 `base_ratio`，但平視照碗底常被陰影或隔熱紙板干擾；且弧形碗壁（bowl curvature）與圓角梯形碗底用固定 `ROUNDED_BOWL = (0.85, 1.0)` 誤差大。
- **物理修正方向**：像 `plate_rim.py` 精修盤緣一樣，新增輕量 OpenCV 模組（例如 `src/portion/bowl_profile.py`），在平視照 `container_box_2d` 範圍內追蹤碗身左右外壁輪廓 $w(z)$，剔除上方外突法蘭與下方紙板／陰影，再透過旋轉體微元積分計算各高度 $z$ 對應的累積容積曲線 $V(z)$。

### 盲點 5：盤裝菜在 `profile_volume` 中完全沒用到第 2 張斜視照，且沒用真實前景輪廓
- **位置**：`src/portion/multi_view.py` `profile_volume()`（`shape == 'plate'` 分支）
- **問題**：
  1. `oblique` 參數在盤裝分支完全沒使用；只靠矩形框高 `fh_px` 與固定 `PLATE_FILL = (0.6, 0.85)`。
  2. 若一盤有多道菜，平視照後排菜可能被前排遮擋或重疊，單靠平視框高容易誤判。
- **物理修正方向**：
  1. 俯視照以 OpenCV 前景切割估計真實佔框比例（取代固定 0.725），避免細長或彎曲食物（如雞腿、青菜）高估 20–40%。
  2. 盤裝菜融合 View 2（`plate_views` 算出的前緣與遮擋資訊）＋ View 3（未被遮擋的前排菜直接讀平視輪廓高度曲線 $h(x)$），互補遮擋盲區。

### 盲點 6：斜視照填滿深度（Fill Level）對幾何仰角與外框誤差高度敏感
- **位置**：`src/portion/multi_view.py` `profile_volume()` 中 `use_oblique` 區塊
- **問題**：當斜視照 `bowl_view` 失敗時，`ob_elev_deg` 默默退回預設 `30.0°`；若實際是 42° 或 20°，由 `rise_px` 反推的液面深度 $q$ 會大幅偏掉。此外，若斜視照同時有平放卡片，卻沒優先結合卡片與碗口橢圓來定仰角。
- **物理修正方向**：優先以 `plate_rim.trace_rim` 追蹤斜視照碗口橢圓（搭配平放卡片幾何交叉確認仰角），並以**內口徑後緣至食物表面後緣的相對深度比**求填滿高度 $q$，並對明顯不合理的填滿率設物理一致性檢查。

### 盲點 7：體積 → 質量 → 熱量的物理模型與真值口徑對齊
- **位置**：`src/portion/nutrition_model.py`、`src/ui/portions.py`
- **問題**：
  1. **混合／浸潤空隙密度（Packing & Void-Filling Density）**：白飯單獨堆疊密度約 `0.79 g/mL`（含米粒間空氣），但在燴飯、咖哩飯、湯泡飯中，醬汁／湯汁會填滿米粒空隙，整體體積不是線性相加，混合有效體積密度接近 `0.95–1.05 g/mL`。
  2. **真值口徑一致性（Visible-Only vs Total-Label）**：超商／市售包裝餐的營養標示是「整份含油糖總熱量」（對應系統的 `total['mid'] = visible + hidden`），而逐項秤重不含烹調油的校園餐參考值則是「可見食材熱量」（對應 `total['visible']['mid']`）。評估時若口徑混用，會產生 80–150 kcal 的假性偏差。
  3. **多菜／複合碗成分比例穩定性**：Gemini 在不同輪次對同一張照的成分比例可能漂移，需有快取評估與多輪穩定度測試。

---

## 3. 100 kcal 誤差預算分解（Error Budget）

以台灣常見 550–800 kcal 一餐為例，要穩定達成 **$|E_{\text{pred}} - E_{\text{gt}}| \le 100\text{ kcal}$**（約 12%–18% 相對誤差），各環節誤差預算必須同時受控：

| 誤差來源 | 目標上限 | 對應可量測指標 | 主要改善槓桿 |
| --- | --- | --- | --- |
| 1. 尺度與視差（Scale & Parallax） | ≤ 4% 長度誤差（≤ 12% 體積） | 跨視角容器寬度一致率 | EXIF 焦距距離估算、平放／直立卡精準定位與跨視角校驗 |
| 2. 容器內腔與輪廓幾何（Geometry） | ≤ 8% 體積誤差 | 3-view 合成基準 MAPE ≤ 10% | 內口徑與法蘭分離、非圓形截面係數、平視輪廓積分、盤裝前景輪廓 |
| 3. 填滿深度與遮擋（Fill & Occlusion） | ≤ 7% 體積誤差 | 斜視仰角誤差 ≤ 3°、填滿率誤差 ≤ 8% | 碗口橢圓精修、內緣落差幾何、盤裝 3-view 遮擋融合 |
| 4. 密度、成分比例與隱藏油糖（Mass & Nutrition） | ≤ 10% 熱量密度誤差 | 單位體積熱量誤差（kcal/mL） | 浸潤混合密度模型、層狀碗物理上限、食材細分與烹調方式 prompt 精準度 |

---

## 4. 自測自改評估協定（禁止作弊、確保泛化）

### 4.1 私人評估工作區結構（均位於 Git 忽略的 `work/three_view_eval/`）

```text
work/three_view_eval/
├── ground_truth.csv        # 人工建立的真實餐點三視角清單與真值（Agent 不可編造或竄改）
├── cache/                  # 每張照以 SHA-256 + prompt_hash 快取 Gemini 原始輸出，確保幾何調參可重現且不濫用 API
├── experiment_log.md       # 每輪迭代紀錄（假設、物理依據、變更檔案、各餐前後誤差、合成基準、保留/回滾）
└── reports/                # 每輪評估輸出的 JSON / Markdown 誤差分解表
```

`ground_truth.csv` 欄位定義：

```csv
meal_id,split,gt_scope,top_photo,oblique_photo,profile_photo,gt_total_kcal,gt_total_grams,container_type,measured_rim_cm,measured_height_cm,notes
```

- `split`：`dev` 或 `holdout`（若真實餐點 ≥ 6 餐，至少保留 30% 作為 `holdout`，迭代調參期間只能看 `dev` 細節、`holdout` 僅供每輪結算驗收；若樣本 < 6 餐，強制做 Leave-One-Out 檢核並在報告明示樣本不足以宣稱泛化）。
- `gt_scope`：`total_label`（包裝營養標示／含油糖總熱量，比對 `total['mid']`）或 `visible_only`（逐項秤重不含油糖，比對 `total['visible']['mid']`）。
- `gt_total_grams`、`measured_rim_cm`、`measured_height_cm`：選填，有實測時用於把總熱量誤差拆解成「體積誤差 vs 密度誤差 vs 熱量密度誤差」。

### 4.2 絕對禁止的作弊行為（Reward Hacking / Shortcuts）

1. **禁止寫死樣本特徵**：不得依檔名、meal_id、SHA-256、圖片解析度、EXIF 時間戳或特定菜名（例如 `if '滑蛋牛肉' in name:`）回傳或覆寫數值。
2. **禁止無物理依據的魔術乘數**：不得為了湊齊測試集數字硬乘任意常數（例如 `volume *= 0.74`）；每個常數都必須有明確幾何公式、公開物理量測或 TFDA/USDA 來源註解。
3. **禁止透過 LLM 直接猜重量或熱量**：Gemini 只能回報可見品項、框位置、容器類型、形狀、成分比例與烹調方式，不得要求模型直接輸出克數、體積或大卡，也不得在 prompt 洩漏測試集品項的特定重量／熱量。
4. **禁止偷換分母或隱藏失敗**：不得把誤差大的餐點改成 `unavailable` 排除計分、不得修改 `ground_truth.csv`、不得刪減或放寬既有的 773+ 單元測試與合成模擬門檻。

### 4.3 驗收標準（必須同時滿足）

1. **真實三視角測試集**：所有有效評估餐點（含 `holdout`）熱量中點絕對誤差 $|E_{\text{pred}} - E_{\text{gt}}| \le 100\text{ kcal}$，且作答率 100%（不得靠拒答過關）。
2. **三視角合成模擬回歸**：擴充後的 `tools.benchmark_multi_view`（含 2-view 與 3-view 圓碗／法蘭碗／橢圓碗／多菜餐盤）各項 MAPE 不退步，且 3-view MAPE 顯著優於 2-view 與單張俯視。
3. **既有測試零退步**：`FoodCal_AI` 下 `.venv/bin/python -B -m unittest discover -s tests` 0 failures、0 errors，且 `.venv/bin/python -B -m src.pipeline.diagnostic_demo` 正常 exit 0（嚴格路徑 `photo_energy_estimate` 維持 `unavailable`）。
4. **防作弊靜態審查通過**：對本輪 `git diff` 執行審查，確認無任何硬編碼樣本、無魔術校正、無 UI／無關模組改動。
