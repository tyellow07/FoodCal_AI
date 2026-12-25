# Antigravity 三角度體積／熱量自測自改指令範本 v1

日期：2026-12-25
用途：提供可直接複製給 Antigravity Agent 執行的標準化指令，讓 Agent 在嚴格範圍限制與防作弊規範下，自主完成「測試 → 誤差診斷 → 通用幾何／CV／物理模型改進 → 回歸與泛化驗證」循環，直到三角度照片熱量誤差收斂至 **≤ 100 kcal**。

搭配文件：
- 技術研究與七大盲點：`docs/three_view_volume_accuracy_v1.md`
- Agent 強制工作流 Skill：`FoodCal_AI/.agents/skills/three-view-volume-tuning/SKILL.md`
- 常駐規則：工作區根目錄 `AGENTS.md` 與 `FoodCal_AI/FoodCal_AI/AGENTS.md`

---

## 使用前準備（建立真實真值表）

在 `FoodCal_AI/FoodCal_AI/work/three_view_eval/ground_truth.csv`（此目錄被 Git 忽略，不會外流）填入你的真實三角度餐點真值，欄位格式如下：

```csv
meal_id,split,gt_scope,top_photo,oblique_photo,profile_photo,gt_total_kcal,gt_total_grams,container_type,measured_rim_cm,measured_height_cm,notes
meal_01,dev,total_label,../images/meal01_top.heic,../images/meal01_oblique.heic,../images/meal01_profile.heic,650,420,bowl,17.5,6.5,7-11 滑蛋牛肉燴飯（營養標示）
meal_02,dev,visible_only,../images/meal02_top.heic,../images/meal02_oblique.heic,../images/meal02_profile.heic,580,380,plate,,,自助餐三菜一飯（逐項秤重不含油）
meal_03,holdout,total_label,../images/meal03_top.heic,../images/meal03_oblique.heic,../images/meal03_profile.heic,720,450,bowl,,,留作泛化驗收
```

> **提示**：
> - `gt_scope` 務必區分清楚：包裝營養標示（含烹調油／醬汁總熱量）填 `total_label`；逐項秤重不含油填 `visible_only`。
> - 若已經有 ≥ 6 餐，建議將約 30% 設為 `holdout`（Agent 只能看 `dev` 調演算法、`holdout` 只用來驗收泛化）；若目前少於 6 餐，先全填 `dev`，Agent 會自動搭配大量合成 3-view 場景做交叉驗證，並誠實標註真實樣本數限制。
> - 建議在 Antigravity 對話中搭配 `/goal` 斜線指令執行下方提示詞，讓 Agent 完整跑完多輪自測與修正而不中途停下。

---

## 直接複製給 Antigravity Agent 的指令

```text
請嚴格依照 `three-view-volume-tuning` Skill（`FoodCal_AI/.agents/skills/three-view-volume-tuning/SKILL.md`）、`AGENTS.md` 與 `FoodCal_AI/FoodCal_AI/docs/three_view_volume_accuracy_v1.md` 執行三角度照片（俯視 + 約 30 度斜拍 + 0 度水平平視）體積與熱量估計的自測與改進循環，目標是讓所有有效測試餐點的熱量絕對誤差穩定落在 <= 100 kcal 內。

【授權範圍】
1. 允許在完成「學生證自動定位與塗灰遮蔽（mask_card）」的前提下，使用本機 `.streamlit/secrets.toml`（或環境變數 `GEMINI_API_KEY`）呼叫 Gemini API，但必須將每張照片的原始回傳結果快取於 `work/three_view_eval/cache/`（以 image_sha256 + view + prompt_sha256 + schema_sha256 為鍵）。未修改 `gemini_vision.py` prompt/schema 時，幾何與 CV 迭代一律重用快取，不可重複浪費 API 額度。
2. 所有指令必須在 `FoodCal_AI/FoodCal_AI` 目錄下使用 `.venv/bin/python -B` 執行。

【嚴格禁止多餘的事（違反即視為失敗）】
1. 禁止修改任何 UI 排版、CSS、文案或多語翻譯（`src/ui/app.py`、`theme.py`、`messages.py`、`i18n.py`、`result_image.py`、`photo_labels.py`、`corner_picker.py`、`grams_field.py`），也禁止碰 `promo-video/` 與嚴格模式契約（`src/portion/contract.py`、`estimation.py`、`src/nutrition/`、`src/pipeline/`）。
2. 禁止安裝重型深度學習框架或下載外部權重（PyTorch、SAM、Depth Anything、Transformers 等），只用現有 `.venv`（OpenCV、NumPy、Pillow、Gemini API）。
3. 禁止執行 `git commit`、`git push`、`git merge`、`git reset --hard`，禁止修改 `.gitignore` 白名單或把私人照片／快取／真值檔移出 `work/`。

【嚴格禁止偷吃步與作弊（零容忍）】
1. 禁止寫死任何樣本特徵（檔名、meal_id、檔案雜湊、EXIF 時間、固定解析度）或針對特定測試菜名／單一食材組合寫 if-else 特例。
2. 禁止使用沒有物理／幾何推導或 TFDA/USDA 來源依據的魔術乘數（如 `volume *= 0.75`）。
3. 禁止讓 Gemini 直接猜重量（grams）、體積（mL）或熱量（kcal），也禁止在 prompt 暗示測試餐點名稱或重量。
4. 禁止修改 `ground_truth.csv`、禁止編造假真值、禁止把難判餐點改成 `unavailable` 逃避計分、禁止刪減或放寬既有單元測試與合成基準門檻。

【執行步驟】
Step 1（基線與評估工具）：
- 先跑既有的完整單元測試（`unittest discover -s tests`）與 `src.pipeline.diagnostic_demo` 確認基線全過。
- 檢查 `work/three_view_eval/ground_truth.csv` 是否存在且含真實餐點真值（若我已於本對話附上餐點照片路徑與真實熱量／重量，請先原封不動寫入該檔；若兩者皆缺，請先建好 3-view 合成基準與 `tools/evaluate_three_view.py` 評估腳本，然後停止並向我索取真實餐點真值表，切勿自行編造）。
- 建立或確認可重現的評估腳本 `tools/evaluate_three_view.py`（呼叫正式推論流程，依 `gt_scope` 比對 `total_label` -> `total['mid']` 或 `visible_only` -> `total['visible']['mid']`，輸出每餐體積、克數、可見／隱藏熱量、絕對誤差與各階段中間幾何量），並將 `src/evaluation/multi_view_sim.py` / `tools/benchmark_multi_view.py` 擴充納入 3-view 合成測試（涵蓋圓碗、寬法蘭碗、橢圓／圓角方碗、視差偏移、多菜盤裝）。

Step 2（診斷 → 通用物理／幾何改進 → 驗證循環）：
- 針對所有 `|pred_kcal - gt_kcal| > 100` 的 `dev` 餐點，先依 `error-diagnosis-playbook.md` 拆解誤差主因（依序：真值口徑與辨識 → 卡片尺度／EXIF 距離／跨視角視差 → 容器外緣法蘭與非圓形截面 → 平視外壁輪廓積分／盤裝前景輪廓 → 斜視填滿深度與仰角 → 混合浸潤密度與層狀碗成分比例）。
- 每輪只提出並實作「一個」通用物理／幾何／CV／prompt 改進（優先處理 `docs/three_view_volume_accuracy_v1.md` 第 2 節所列七大盲點），並補上對應單元測試與合成 3-view 案例。
- 每輪必須執行完整驗收關卡：
  (a) `tools/evaluate_three_view.py`（dev 與 holdout 誤差表）
  (b) `tools/benchmark_multi_view.py`（確認 2-view 不退步且 3-view 優於 2-view）
  (c) `.venv/bin/python -B -m unittest discover -s tests`（0 failures, 0 errors）
  (d) `.venv/bin/python -B -m src.pipeline.diagnostic_demo`（exit 0，嚴格路徑不變）
  (e) 執行 `anti-cheating-checklist.md` 的 `git diff` 靜態反作弊審查
- 將每輪假設、物理依據、修改檔案、前後數據與保留／回滾決策追加寫入 `work/three_view_eval/experiment_log.md`。若 `holdout` 變差、合成基準明顯退步或測試失敗，立刻回滾該輪改動。

Step 3（停止條件與結案報告）：
- 當所有有效餐點（含 `holdout`）皆達 `|誤差| <= 100 kcal`、作答率 100%、合成基準無退步、全部單元測試通過、且反作弊 diff 審查乾淨時停止。
- 若連續 3 輪通用物理改進的誤差改善均小於 10 kcal（或開始在餐點間此消彼長），也請停止，誠實報告殘留誤差來源與拍攝／資料改進建議，絕不可作弊硬湊。
- 結案時回報：各餐前後誤差對照表、合成 3-view 指標前後對照、每個修改檔的物理原理說明、測試結果摘要、反作弊審查結果，以及真實樣本數與泛化限制說明。
```

---

## 快速附帶餐點真值版本（若還沒建 `ground_truth.csv`）

如果還沒手動建 CSV，可以在上方指令最前面加上這一段再送出：

```text
以下是本次真實三角度餐點的真值資料，請先寫入 `work/three_view_eval/ground_truth.csv`（不可竄改）再開始執行：
- meal_01（split=dev, gt_scope=total_label）：俯視 `../images/XXX_top.heic`、斜拍 `../images/XXX_oblique.heic`、平視 `../images/XXX_profile.heic`，真實總熱量 ___ kcal，總重 ___ g（選填），容器 ___（bowl/plate/cup）。
- meal_02（split=dev, gt_scope=total_label）：...
- meal_03（split=holdout, gt_scope=total_label）：...
```
