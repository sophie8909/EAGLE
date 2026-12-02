# WMR 實驗結果

G0 由 1 GPT＋9 Qwen 選擇初始 genome。一般子代走本地 EA，每 5 代由 Qwen 反思族群最弱的對局並提出一個補強個體。設定涵蓋 seeds 8–12，本包有 seeds 8–10 的完整結果。來源資料夾中的 seed 11 和 12 紀錄屬於 Diversity control，目前缺少這兩個 seed 的 WMR 結果。[實驗設定](../../configs/experiments/1122_wmr_1gpt_9qwen_50x10_seed8_12.yaml)

WMR 與 GPT + Qwen Init 使用相同的初始化設定。依已保存的 G0 Java 原始碼 SHA-256 核對，兩組在 seed 8 有 1／10 個候選完全相同，seeds 9 和 10 各有 0／10 個相同。若要單獨測量 WMR 的影響，兩組應先共用每個 seed 的 G0 族群，再分別演化。

| Seed | Run ID | G50 終測勝／和／敗 | 勝率 | 平均每場分數 | 跨世代固定評估 | WMR 替換／嘗試 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 8 | `20261123_195252_410565` | 156／30／114 | 52.00% | 14.76 | 110／110 | 10／10 |
| 9 | `20261124_183953_844446` | 166／20／114 | 55.33% | 18.37 | 110／110 | 9／10 |
| 10 | `20261125_204253_926458` | 227／1／72 | 75.67% | 54.51 | 110／110 | 9／10 |
| 合計 | | 549／51／300 | 61.00% | 29.22 | 330／330 | 28／30 |

跨世代固定評估涵蓋 G0 到 G50，每 5 代評估 10 位候選，每位候選 300 場。兩次未替換均因提案失敗。

| 檔案 | 內容 |
| --- | --- |
| [manifest.json](manifest.json) | Run IDs、評估協定與 GUI 資料表索引 |
| [points.csv](points.csv) | 自我對弈、多樣性、終測，以及全部與各固定對手的跨世代曲線 |
| [fixed_coverage.csv](fixed_coverage.csv) | 固定評估的候選涵蓋率 |
| [aggregates.csv](aggregates.csv) | 跨 seed 圖表摘要 |
| [opponents.csv](opponents.csv) | 各 seed 與合計的終測對手統計 |
| [fixed_candidates.csv](fixed_candidates.csv) | 330 筆候選的搜尋分數、固定評估勝和敗與平均對局分數 |
| [final_matches.csv](final_matches.csv) | 900 場 G50 終測的對手、地圖、先後手、結果與分數明細 |
| [wmr_decisions.csv](wmr_decisions.csv) | 30 次補強的目標、原候選、提案候選與替換結果 |
| [wmr_opponent_rates.csv](wmr_opponent_rates.csv) | 各補強世代選出目標前，各對手的勝場數、完成場數與勝率 |

GUI 的「實驗分析」可直接選擇 **WMR**。靜態圖包含 [自我對弈](self_play.png)、[固定對手評估](fixed.png) 與 [多樣性](diversity.png)。
