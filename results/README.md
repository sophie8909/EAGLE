# EAGLE 已發布結果

`results/` 是隨 Git 跨電腦同步的最終數據。每個目錄是一份可獨立開啟的結果包。

| 結果包 | 完成範圍 | 每 seed 終測場次 |
| --- | --- | ---: |
| [第 78 頁 Original](slide78_original_1gpt_9local_seed10_12/) | Seeds 10–12，G50 | 600 |
| [第 78 頁 Diversity control](slide78_diversity_control_1gpt_9local_seed10_12/) | Seeds 10–12，G50；seed 11 採修復版 | 600 |
| [1114｜10 Qwen 初始＋純 EA](1114_qwen_gen0_local_evolution_50x10_seed8_12/) | Seeds 8–12，G50；seed 8 採 11/21 WSL 重跑 | 600 |
| [1122｜1 GPT＋9 Qwen 初始＋純 EA](1122_1gpt_9qwen_gen0_local_evolution_50x10_seed8_12/) | Seeds 8–12，G50；seed 8 採 11/23 完整重跑 | 300 |
| [單一 GPT baseline](gpt_baseline_gen0/) | Seed 8，G0 | 600 |
| [歷史 G100｜10 GPT 對 1 GPT＋9 local](g100_gpt_initialization_comparison/) | Seeds 8–10，代表個體固定評估曲線及終測 | 600 |
| [歷史 1108 G50｜10 GPT 對 1 GPT＋9 local](1108_gpt_vs_local_50x10_seed8_9/) | Seeds 8–9，搜尋與固定評估曲線及終測勝和敗 | 600 |
| [歷史 1111｜Diversity control](1111_diversity_control_seed8_9/) | Seeds 8–9，G50 搜尋最佳分數及終測勝和敗 | 600 |
| [歷史 1030｜純 local EA](1030_local_evolution_g100/) | Seeds 8–10，原報告保存的 G0、G100 指標 | 600 |

歷史結果包依據已保存的 CSV 與報告。逐對手資料和執行環境指紋依來源保留，缺項會在 GUI 顯示。更早的摘要與實驗設定見 [實驗總索引](../reports/experiments_index.md)。

| 檔案 | 內容 |
| --- | --- |
| `manifest.json` | 版本、seed、run ID、協定、資料表欄型別與雜湊 |
| `points.csv` | 搜尋、固定對手、終測與多樣性的圖表數據 |
| `opponents.csv` | 終測勝和敗、勝率、錯誤數及可取得的平均分數 |
| `fixed_coverage.csv` | 各個固定評估世代的候選涵蓋率 |
| `aggregates.csv`、`deltas.csv` | 跨 seed 摘要及同協定、同 seed 的差值 |
| `*.png` | 可直接使用的靜態圖表 |

`runs/` 由 Git 忽略，供執行、續跑和稽核，保存 checkpoints、候選、逐場明細、LLM logs 與原始評估摘要。發布會從這些證據萃取資料表，保留原始 run ID 供追查。

GUI 的「實驗分析」直接從工作目錄的 `results/` 建立圖表。新增或更新包後，開著的分析頁約五秒內重新讀取。跨電腦查看只需同步此目錄以及 GUI 程式碼。 [發布與分析說明](../docs/operations/experiment_analysis.md)
