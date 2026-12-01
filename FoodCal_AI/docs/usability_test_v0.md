# 易用性測試 v0（評分表第 4 項，15 分）

狀態：2026-11-19 測試流程、問卷、記錄範本與計分程式完成（`src/evaluation/usability.py`、`tools/score_usability.py`、
`tools/measure_latency.py`、`tests/test_usability.py`）；**還沒有找人測試**。

## 1. 受測者與記錄

- ≥ 5 位**不是組員**的校內學生（常用的 5 人原則）。少於 5 人時 4a、4b 記 0。
- 只記匿名編號（P1、P2…），不記姓名、學號或照片中的人臉；記錄檔放在 Git 忽略的 `work/`。
- 開始前說明：測的是網頁，不是受測者；可以隨時停止；過程中邊做邊說出想法，主持人不提示。
- 準備：一台跑 `streamlit run src/ui/app.py` 的電腦（「上傳照片辨識」用 Gemini：`.streamlit/secrets.toml` 要有共用金鑰，
  或請受測者貼自己的金鑰；照片會在受測者勾同意後送給 Google，要事先說明），三張放了學生證的校園餐照片（其中一張要有
  Gemini 容易認錯的食物，給 T5 用；試跑時先確認），手機一支（第 4d 項第 ③ 條）。

## 2. 任務與成功標準

| 任務 | 指示（照念） | 算「完成」的條件 |
| --- | --- | --- |
| T1 | 「請用這個網頁分析這張餐點照片。」 | 自己上傳、勾同意、按「開始辨識 →」並看到熱量（學生證沒自動找到時，自己點四個角標出來）；記錄從開頁到看到熱量的秒數 |
| T2 | 「這餐的熱量結果是什麼？代表什麼意思？」 | 說出大字的 kcal 和粗估範圍，並正確說明其中一點：分成「照片上看得到的食材」和「依食譜估計的油糖」、或這是粗估不是秤重 |
| T3 | 「為什麼某樣東西沒有算進熱量？」 | 指出畫面上的原因（例如「暫時取消」了、沒有學生證、食材表沒有這樣食材），意思正確 |
| T4 | 「請把這次的照片和結果清掉。」 | 自己找到並按下「換一張照片」（合成展示模式則是「清除本次圖片與結果」） |
| T5 | 「照片裡的〇〇被認成△△了，請把它改正。」（主持人照實際認錯的念） | 在△△旁勾「暫時取消」，再用「＋ 加一道菜」加入〇〇（框自己畫或沿用△△的框都算），看到熱量跟著變 |

每個人×任務記一列：`completed`（自己完成）、`assisted`（需要提示）或 `failed`。只有 `completed` 算成功。
範本：`docs/examples/usability_tasks_template.csv`。

## 3. SUS 問卷（任務完成後填，1＝非常不同意，5＝非常同意）

1. 我想我會願意經常使用這個系統。
2. 我覺得這個系統過於複雜。
3. 我認為這個系統很容易使用。
4. 我想我會需要技術人員的協助才能使用這個系統。
5. 我覺得這個系統的各項功能整合得很好。
6. 我覺得這個系統有太多不一致的地方。
7. 我想大部分的人能很快學會使用這個系統。
8. 我覺得這個系統使用起來很笨拙。
9. 我對使用這個系統很有信心。
10. 我需要先學很多東西才能開始使用這個系統。

計分：奇數題（答案 − 1）、偶數題（5 − 答案），加總 × 2.5，得到 0–100（業界平均約 68）。範本：`docs/examples/usability_sus_template.csv`。

## 4. 反應時間與檢查表

```bash
.venv/bin/python -B -m tools.run_gemini_batch --photos <校園餐照片資料夾> --agree   # 送給 Gemini，答案存在 work/
.venv/bin/python -B -m tools.measure_latency --predictions work/recognition/predictions.json  # 每張的 Gemini 請求秒數
.venv/bin/python -B -m tools.score_usability --sus <sus.csv> --tasks <tasks.csv> --latency-p95-seconds <p95> \
  --check no_raw_json_on_main_screen --check chinese_reasons_and_next_steps --check phone_width_t1_without_side_scroll
```

只對**實際確認通過**的檢查項加 `--check`：

| 檢查項 | 怎麼確認 |
| --- | --- |
| no_raw_json_on_main_screen | 網址沒有加 `?dev=1` 時，主畫面沒有 JSON 或程式欄位名（合成展示模式：不展開「開發者細節」時） |
| chinese_reasons_and_next_steps | 無法估算與錯誤時，畫面有中文原因與下一步 |
| phone_width_t1_without_side_scroll | 手機（約 390 px 寬）連到同一網路的 Streamlit，完成 T1 不需左右捲動 |

手機連線：`.streamlit/config.toml` 預設只接受本機（127.0.0.1）。測試時在**可信任的網路**上暫時執行
`.venv/bin/python -m streamlit run src/ui/app.py --server.address 0.0.0.0`，手機開 `http://<電腦 IP>:8501`，測完立刻 Ctrl+C。
服務沒有登入保護，不要在公共網路開放；設定檔本身不要改。

## 5. 給分（同評分表）

| 子項 | 給分 |
| --- | --- |
| 4a SUS 平均（5） | ≥80：5；≥68：3；≥51：1 |
| 4b 任務成功率（4） | ≥90%：4；≥75%：2 |
| 4c 速度（3） | T1 中位數 ≤ 60 秒、p95 ≤ 5 秒：兩項 3、一項 1 |
| 4d 檢查表（3） | 每項 1 分 |

2026-12-02 加入改正辨識結果的功能（`docs/demo_ui_v0.md`「手動加食材、改正認錯的食物」），新增 T5，計分程式接受 T5。
任務是團隊提案，正式測試前確認，測完不改。

反應時間（4c）：網頁的辨識是 Gemini，所以 p95 取 `tools.measure_latency --predictions` 的值（批次跑時每張照片的請求秒數，
不重新送出；不含找學生證的約 0.1–0.2 秒）。`--image` 量的是舊的本機 YOLO 流程，已經不是網頁流程。
