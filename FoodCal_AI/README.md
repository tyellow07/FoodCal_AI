# FoodCal AI — 開發交接版

更新：2026-11-08；2026-11-19 增補（見「2026-11-19 增補」）。此目錄整合原始專案經審查的最新工作樹（含未 Commit 的 AI 輔助標註），供既有團隊 Repository 使用。先讀本頁，再讀 `AGENTS.md`、`HANDOFF.md` 與 `INTEGRATION_REPORT.md`。Repository 根目錄 README 在 2026-11-25 改寫成專案簡介（Repository 同日改名為 FoodCal_AI），團隊歷史保持原樣。Repository 已公開，所以三份校園菜單（根目錄 `菜單/`）、提案（`文件/`）與簡報（`簡報/`）只留在本機，不再放進 Git。

核心原則：**Recipe candidates may explain hidden calories, but are not visual proof.** 食譜候選只能提供隱藏食材／熱量的先驗；料理分類不能直接展開為照片食材，食譜份量不能當成照片重量。

## 現有能力

- Photo Recognition：Detection API、受控 YOLO 診斷；無合法本機權重時安全阻擋。
- Visual Ingredient Evidence：視覺證據 Adapter、逐樣本審查契約、合成 fixture；真實人工審查資料不隨庫分享。
- Annotation：Tk 人工畫框、Bounding Box 欄位編輯、AI proposal 匯入、明確新增／替換／拒絕、來源事件紀錄、append-only revision 與獨立複核；保存使用跨程序鎖與原子寫入（限同一台電腦的本機檔案系統）。匯入功能本身不呼叫 AI 模型。
- Recipe Parsing：Schema、Validator、Mock 與選用 Ollama Adapter；Nutrition Mapping、來源查核與人工審查原型。
- Streamlit Demo／CLI：合成資料離線展示；不是完整營養產品。
- Portion／Energy Contract v0：照片可見質量區間、秤重／校準方法、校準門檻、不確定性傳遞與 photo_calculation 營養串接閘門（`docs/photo_portion_estimation_contract_v0.md`）；沒有估算模型或校準資料，結果維持 unavailable。CLI、YOLO 診斷與 Streamlit 以 `photo_energy_estimate` 逐項顯示原因。
- Photo Item Source Review v0（2026-11-13）：照片食材對 TFDA 條目的受控人工審查，全程不經食譜，可產生 photo_calculation 營養基準（`docs/photo_item_source_review_design_v0.md` 第 12 節）；決策暫定、待團隊確認，只有合成測試資料，沒有真實審查或 gate 紀錄。
- 2026-11-19 增補：
  - 份量估算方法 `reference_card_area_ratio` v0（學生證比例尺＋秤重校準，`docs/portion_calibration_protocol_v0.md`）與校準工具 `tools/build_portion_calibration.py`；沒有真實秤重資料，所以沒有校準紀錄。
  - 2026-11-20：網頁介面依期末提案簡報改版（流程卡、KEY RULE、你的餐盤／食物辨識／營養估計三欄、營養素色條；`docs/demo_ui_v0.md` 最後一節）；本機範例照片放 `data/samples/`。
  - 2026-11-20：熱量改用營養模型（`docs/nutrition_model_v0.md`）：Gemini 回報組成食材與烹調方式，食材熱量取自衛福部食品營養成分資料庫，看不到的油、糖依烹調方式另外估計、分開顯示。
  - 2026-11-23：營養區加上其他營養素（飽和脂肪、糖、膳食纖維、鈉、膽固醇、鉀、鈣、鐵；`docs/nutrition_model_v0.md` 第 6 節），數值取自同一筆 TFDA 資料；調味的鈉、用油的飽和脂肪、加的糖依烹調方式估計，橘字分開顯示；沒有資料的標「≥」。
  - 2026-11-23：手機版面（`docs/demo_ui_v0.md` 最後一節）：辨識後最上方先顯示「這餐估計」卡，流程卡與 KEY RULE 精簡、範例照片並排、輸入框 16 px 避免 iPhone 放大；照片上的編號標籤不再互相蓋住。
  - 2026-11-23：多角度份量估計（`docs/multi_view_volume_v0.md`）：選填的側面照（桌面上方約 20–35 度）量每道菜的高度、碗深和裝多滿，取代單張照片假設的厚度；學生證算出相機角度與比例尺，含透視。模擬場景（`python -B -m tools.benchmark_multi_view`）中位誤差：白飯堆 11%、片狀 19%、碗裝 8%（單張約 32–41% MAPE）；還沒用秤重的真實餐點驗證。
  - 2026-11-24：網頁版面重整（`docs/demo_ui_v0.md` 最後一節）：還沒選照片時只有置中的大上傳區和拍照提醒，範例照片另外一張卡、用「或」隔開；選好照片後改成兩欄（左邊照片和菜色清單，右邊「開始辨識」，辨識後換成營養估計），取代原本的三欄。
  - 2026-11-24：拿掉要點開的區塊（`docs/demo_ui_v0.md` 最後一節）：側面照在「開始辨識」卡和照片下方直接上傳，和俯視照一起分析；重框學生證、加一道菜改成照片下方的按鈕，照片本身變成框選圖；手動加的菜可以單獨移除；Gemini 原始回答只在網址加 `?dev=1` 時顯示。
  - 2026-11-24：網頁多語言（`src/ui/i18n.py`、`src/ui/messages.py`）：右上角選繁中、English、日本語、한국어、Bahasa Indonesia、Tiếng Việt；網址 `?lang=ja` 或瀏覽器語言決定第一次的語言，切換時照片、克數和同意都保留。Gemini 回報每種語言的菜名，備註用頁面語言；開發者資訊與少見的診斷原因只有中英文。
  - 2026-11-26：肉類補齊（`docs/nutrition_model_v0.md` 第 9 節）：新增 33 種（雞腿肉、雞翅、雞胗、雞肝、雞腳、火雞、梅花、松阪、瘦肉、小里肌、排骨、豬腳、大腸、豬肚、豬血、豬腰、牛腩、牛排、牛小排、牛肚、羊肉、鵝肉、鴨翅、鴨胗、鴨腸、肉乾、臘肉、午餐肉等）；`pork` 改用 TFDA 豬絞肉平均值；帶骨的肉只算可吃的部分。
  - 2026-11-26：海鮮（`docs/nutrition_model_v0.md` 第 10 節）：新增 27 種（台灣鯛、鱈魚、秋刀魚、白帶魚、旗魚、鱸魚、鯧魚、虱目魚肚、土魠、鮭魚與鮪魚生魚片、蒲燒鰻、魩仔魚、小魚乾、柳葉魚、蚵仔、蚵仔煎、蟹肉、蟹肉棒、干貝、淡菜、章魚、小卷、花枝丸、蝦丸、魚板、蝦米）；土魠魚羹改用土魠魚；整尾魚和帶殼的蝦蟹貝只算可吃的部分。
  - 2026-12-23：側面照量厚度時，改從盤緣或碗口算出拍攝角度（`docs/multi_view_volume_v0.md` 第 8 節）：學生證放哪裡都可以、拿在手上也行，被別的菜擋住的菜和薄的菜也量得到。盤緣直接在照片裡找（`src/portion/plate_rim.py`），Gemini 的框只當起點。模擬的中位誤差：堆狀的菜 28% → 12%、薄的菜 24% → 18%、碗 28% → 12%。用使用者的三張照片和真的 Gemini 試過 6 輪，兩個角度量到的厚度差 0–0.6 公分；還沒有用秤重驗證。
  - 2026-12-23：便當盒和方形餐盤沒有圓邊可以看，側面照的學生證要平放，哪個方向都可以，拿在手上會直接說明原因；建議角度統一成約 30 度（`docs/multi_view_volume_v0.md` 3.1 節和 8.4 節）。
  - 2026-12-23：蔬菜補齊（`docs/nutrition_model_v0.md` 第 11 節）：新增 55 種（白花椰菜、高麗菜、大白菜、空心菜、地瓜葉、菠菜、青江菜、茭白筍、蘆筍、蓮藕、山藥、絲瓜、苦瓜、冬瓜、櫛瓜、豌豆仁、秋葵、香菇、杏鮑菇、金針菇、海帶芽、海苔等），食材表共 281 種；看不出是哪一種時照舊用「葉菜類」「瓜類蔬菜」「菇類」。
  - 2026-12-25：可以多拍第三張「側視」照（選填：手機貼近桌面平拍，卡片立在碗旁），量碗高和食物的高度，和俯視、斜視照一起算（`docs/multi_view_volume_v0.md` 第 9 節）；每道菜的每樣食材都能改克數、移除或新增，和整道菜的克數互相連動；食材表共 341 種（`docs/nutrition_model_v0.md` 第 12 節）。模擬 240 組的平均誤差：只有俯視 54.0%、加斜視 18.5%、三張 13.4%；還沒有用秤重驗證。
  - 2026-12-26：日常食物補齊（`docs/nutrition_model_v0.md` 第 13 節）：鹹蛋、茶葉蛋、蒸蛋、嫩豆腐、麵線、意麵、蕎麥麵、披薩、水煎包、味噌湯、番茄醬、沙茶醬、花生粉、台式泡菜、筍絲、韭黃、竹輪、粉腸等 49 項，食材表共 390 種；醬料和撒料照看到的比例算，不會被食譜比例放大。官方資料沒有的（臭豆腐、刈包、碗粿等）沒有加。
  - 2026-12-26：食材換個寫法也認得（`docs/gemini_vision_v0.md` 第 13 節、`src/detection/ingredient_names.py`）：Gemini 沒照抄代號，寫「皮蛋」、preserved egg、sliced carrots 時，以前會當成食材表裡沒有，現在算得進去；會指兩種東西的名字（排骨）不猜。
  - 2026-12-26：修正這批新功能的問題（`docs/demo_ui_v0.md`「逐樣食材改克數、第三張照片的修正」）：「暫時取消」再加回時填過的克數不會不見、食材不會在計算途中少掉、青蔥不再變成韭菜；有三張照片時，每點一次的重算從 0.84 秒降到 0.005 秒（Mac）。
  - 2026-12-26：上傳照片不再卡住（`docs/demo_ui_v0.md`「上傳照片不再卡住」、`src/ui/photo_box.py`）：連線斷過或伺服器重新啟動時，選好的照片會自動補傳，頁面會說現在在做什麼；以前照片會停在框裡或直接消失，不會到下一步。
  - 2026-12-26：餐點紀錄（`docs/demo_ui_v0.md`「餐點紀錄」、`src/ui/meal_log.py`）：結果頁按「記下這餐」，照片和完整的結果存在使用者自己的瀏覽器裡，不用帳號、不傳到伺服器；可以改日期、刪除、匯出 CSV。每一頁最上面的「歷史紀錄」會開一個浮動視窗，裡面是日曆，可以切日、週、月、年：點一天看當天所有餐的合計，點一餐看當時的完整畫面；也有自己的網址 `/history`（`src/ui/history.py`）。
  - 2026-12-26：標學生證可以放大（`docs/demo_ui_v0.md`「標學生證可以放大」、`src/ui/corner_picker.py`）：有「放大」「縮小」按鈕，手機可以用兩指縮放，縮放時不會被當成點角落；四個角從找到的位置開始，拖角落時有放大鏡，按「確定」才套用。
  - 2026-11-26：學生證改成點四個角標出來（`docs/demo_ui_v0.md`「點四個角標學生證」）：卡片斜放也可以，角可以拖動微調；俯視照和側面照都一樣。
  - 2026-11-26：多種方式找學生證（`docs/rough_volume_estimation_v0.md` 第 9 節）：先比對整張卡背的特徵點（任何旋轉、側面照也可以，可放好幾屆的卡背），再試只比對上方文字、悠遊卡字樣與 logo、緊急聯絡電話那幾塊，再試 logo 轉四個方向，最後才看卡片外形；全部找不到才手動標。照片說明會寫是用哪一種找到的。
  - 2026-11-26：校園菜單檢查與第二批食材（`docs/nutrition_model_v0.md` 第 8 節）：三份菜單約 40 個攤位的每一種菜都寫成食材組成，191 組都能用食材表算出來（`tests/test_campus_menu_coverage.py`）；補上 84 種食材（早餐抹醬與蔥抓餅、捲餅皮、貝果、叉燒、鴨肉、牛肉片、鴨血、豬血糕、皮蛋、餛飩、豆皮、毛豆、紅豆綠豆、小黃瓜、白蘿蔔、泡菜、義大利麵、烏龍麵、冬粉、粄條、年糕、粥、椰漿與各種醬、米漿、冬瓜茶、豆花、仙草、布丁、冰淇淋等）和甜湯糖水的烹調方式；食材表共 166 種。
  - 2026-11-26：水果、飲料與更多食物（`docs/nutrition_model_v0.md` 第 7 節）：食材表新增 60 種（14 種水果；茶、咖啡、鮮奶、奶茶、豆漿、珍珠、果汁、可樂、優格、冰塊；吐司、漢堡、火腿、培根、雞塊、蘿蔔糕等早餐；豬里肌、五花、鮭魚、虱目魚、蝦仁、花枝、咖哩等；12 種蔬菜；糙米飯、水餃、饅頭、肉包），營養取自同一份 TFDA 資料、密度取自 USDA。手搖飲的甜度（全糖到無糖）用 TFDA 現調飲料實測當加糖的食譜先驗，Gemini 從杯子貼紙讀。新增「杯子」容器（杯口透視修正，`docs/rough_volume_estimation_v0.md` 第 8 節；側面照從杯子寬度量杯口，`docs/multi_view_volume_v0.md` 第 7 節）和「整顆」形狀（橢球，只算扣掉果皮果核的部分）；可以手動加 7 種飲料。只用合成資料與模擬場景驗證，還沒用真的飲料照片測。
  - 2026-12-22：改了克數就馬上重算（`docs/demo_ui_v0.md`「改了克數就重算」）：不用按 Enter，沒找到卡片時填一道算一道，並寫明還有哪些菜沒算進去。
  - 2026-12-22：結果可以存成一張圖留紀錄（`docs/demo_ui_v0.md`「結果存成圖片」）：日期、熱量、照片、每道菜的營養拆解和其他營養素（2026-12-23 加寬、加上後兩項）；由瀏覽器畫，學生證會蓋住。
  - 2026-12-22：綠色的學生證背面也找得準（`docs/rough_volume_estimation_v0.md` 第 9 節「兩種卡背」）：以前只設定了灰色那種，綠色卡的外框會往下偏。
  - 2026-12-22：沒有卡背圖片的電腦（線上版、組員的電腦）也能自動找比例尺卡片：靠 Git 裡的文字特徵檔 `src/portion/card_features.txt`，不含圖片和卡號（`docs/rough_volume_estimation_v0.md` 第 9 節）；線上版從按下開始到看到結果少等約三分之一（`docs/demo_ui_v0.md`「線上版自動找卡片、等待時間縮短」）。
  - 2026-12-22：線上版修正（`docs/demo_ui_v0.md` 2026-12-22 的各節）：手機照片不再讓網站當掉、支援 iPhone 的 HEIC、拿掉體驗模式；照片上的菜名改由瀏覽器畫（線上的 Linux 沒有中文字型），手機上可以用點的框食物，手機和平板版面整理。
  - 2026-11-20：網頁辨識改用 Google Gemini 免費 API（`docs/gemini_vision_v0.md`）；YOLO 與 Claude（`docs/claude_vision_v0.md`）先放棄，程式保留。
  - 2026-11-20：網頁改用粗估份量（`docs/rough_volume_estimation_v0.md`）：自動找學生證背面的悠遊卡 logo（設定：`python -m tools.setup_card_reference`），找不到再手動框，用學生證當比例尺，依形狀模板估體積，再乘上密度表的密度；可以手動加菜、自己填重量；密度與熱量表放在 `data/food_reference/food_reference.csv`（格式見 `docs/examples/food_reference_template.csv`）。
  - 2026-11-20：「體積 × 密度」方法 `reference_card_volume_density` v0（同一份文件第 5 節）：密度表填網路公開資料並留來源，有效高度由秤重照片學出；沒秤重的同形狀食物只給未驗證的體積與重量，不進熱量。
  - 人工標註接到視覺證據：`tools.ingredient_pilot.visual_evidence_from_annotation` 保留 annotation_id、image_sha256、標註者與複核者，可進入份量契約與照片審查。
  - 整餐熱量評估程式 `tools/evaluate_meals.py`（`docs/meal_evaluation_protocol_v0.md`）：MAPE、區間涵蓋率、寬度、B0 基準線、作答率、拒答正確率與評分表點數。
  - Streamlit 主畫面改為中文摘要（原因代碼翻成中文、下一步建議、免責聲明），技術細節收進「開發者細節」；手機直拍照片依 EXIF 方向轉正後才辨識。頁首列出模型認得的食物；CLI 加 `--summary` 中文摘要。
  - 評分工具：各階段指標與紅線稽核（`tools/evaluate_stages.py`）、易用性測試流程與計分（`docs/usability_test_v0.md`）、標準函式庫涵蓋率（`tools/measure_coverage.py`）；完整評分表與自評見 `docs/project_rubric_v0.md`。
  - 照片審查的登記與授權層 `PhotoContextProvider`（暫定，待團隊確認）。
  - 合成資料可端到端算出熱量（標註 → 校準估計 → 複核 → 營養基準 → 能量）；真實資料仍缺，正式輸出照舊 unavailable。
  - 校園餐實測流程（`docs/campus_meal_workflow_v0.md`）：照片建工作區、GUI 畫學生證框、秤重匯出校準、核可、估計／複核／熱量批次執行、輸出評分用 predictions.csv。

Portion Estimation 與 Nutrition Estimation 尚未完成照片實證整合。正式輸出維持 `photo_portion_grams=null`、`calorie_estimate=unavailable`、營養資格 false；沒有可信照片重量或正式食譜來源時不得補造結果。

## 換電腦啟動

使用 Python 3.12，在 Clone 的 `FoodCal_AI` 目錄執行。macOS／Linux：

```bash
cd FoodCal_AI
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-ui.txt
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m src.pipeline.diagnostic_demo
.venv/bin/python -m streamlit run src/ui/app.py
```

Windows（PowerShell）：

```powershell
cd FoodCal_AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m src.pipeline.diagnostic_demo
```

選用 Streamlit：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
.\.venv\Scripts\python.exe -m streamlit run src/ui/app.py
```

上傳照片的辨識用 Google Gemini 免費 API（`docs/gemini_vision_v0.md`）：`.venv/bin/python -m pip install -r requirements-vision.txt`，
在 `.streamlit/secrets.toml` 寫 `GEMINI_API_KEY = "..."` 或多把備援 `GEMINI_API_KEYS = ["...", "..."]`（不會被加進 Git，多把金鑰會自動輪替並在遇到額度上限時備援切換）。使用者也可以在網頁的「開始辨識」卡片貼上自己的
Gemini API 金鑰（沒有共用金鑰時必填），金鑰只放在這次瀏覽的記憶體裡。使用者勾選同意後照片才會送出，學生證會先塗掉。
免費版條款允許 Google 用送出的內容改進產品。

網頁只有一種用法：上傳照片估算；服務位址以啟動輸出為準。離線的合成展示改用指令列 `python -m src.pipeline.diagnostic_demo`。Tk GUI 需要 Python 安裝的 Tk/Tcl 與 Pillow；用法見 `docs/ingredient_pilot_ai_import_v0.md`。沒有核准的本機圖片、manifest 與 workspace 時，先執行合成測試，不要建立假的私人資料以通過驗證。

依賴版本沿用既有分享版；本次未下載依賴、未驗證全新環境安裝或跨平台 lock。`requirements-model.txt` 為選用模型環境提示，使用前需確認第三方套件、權重與資料條款。

## 驗證與分享界線

目前（2026-12-26）：`.venv/bin/python -B -m unittest discover -s tests` 共 843 項，全部通過、0 skipped（macOS，分組同時跑）；`python -B -m src.pipeline.diagnostic_demo` exit 0。每次增補的測試數記在 `HANDOFF.md`「離線驗證」。以下是 2026-11-08 交接時的原始紀錄：本次離線測試共 398 項：386 passed、0 failures、0 errors、12 skipped。4 項缺 Streamlit；8 項無可用 Tcl/Tk 初始化環境。已執行的測試包含 19 項新增 AI 草稿邏輯測試；GUI 互動測試未算通過。完整範圍及未攜入的私有資料測試見 `HANDOFF.md`。2026-11-11 在 macOS／Python 3.12.0 修正三個測試檔的可攜性問題後，398 項全數通過、0 skipped（含 Streamlit 4 項與 Tk 8 項）；加入 Portion Contract v0 後為 422 項、再加入標註跨程序鎖後為 431 項、接入份量／熱量診斷輸出後為 435 項、2026-11-13 加入照片食材來源審查 v0 後為 465 項、2026-11-19 增補後為 491 項，皆全數通過（0 skipped），詳見 `HANDOFF.md`。

不包含 data/runs/work、圖片、模型權重、人工 revisions、私人 manifest、TFDA 營養原件、模型原始輸出、API Keys、虛擬環境或 Codex sessions。資料與權重須另行取得合法使用權；此目錄不是完整私人工作資料備份。

`.gitignore` 採精確白名單；新增檔須審查後加入，不使用 `git add -f`。既有 `SHARING_REPORT.md` 是 2026-10-19 歷史紀錄，當時測試數與分支流程不代表本輪。沒有新增開源 License，也未授予公開散布或第三方資料／模型權利。

本次未 Commit、Push、Merge 或訓練。最初交接準備於 `feature/foodcal-ai-handoff`，之後工作在 `tyellow-*` 分支（2026-11-19 增補在 `tyellow-mvp-usability`）；遠端可見性與寫入權限尚未重新確認。
