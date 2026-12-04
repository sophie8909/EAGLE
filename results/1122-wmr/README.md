# 1122-WMR 實驗結果

G0 由 1 GPT＋9 Qwen 選擇初始 genome，之後執行本地演化，每 5 代進行一次最弱對局補強（Weakest Matchup Repair）。Seeds 8–12 均完成 G50，並使用相同的終測與跨世代固定評估協定。Seeds 11、12 於 2026-12-02 補齊。[實驗設定](../../configs/experiments/1122_wmr_1gpt_9qwen_50x10_seed8_12.yaml)

| Seed | Run ID | G50 終測勝／和／敗 | 勝率 | 平均每場分數 | 跨世代固定評估 | WMR 替換／嘗試 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 8 | `20261123_195252_410565` | 156／30／114 | 52.00% | 14.76 | 110／110 | 10／10 |
| 9 | `20261124_183953_844446` | 166／20／114 | 55.33% | 18.37 | 110／110 | 9／10 |
| 10 | `20261125_204253_926458` | 227／1／72 | 75.67% | 54.51 | 110／110 | 9／10 |
| 11 | `20261130_131128_988206` | 186／0／114 | 62.00% | 26.36 | 110／110 | 10／10 |
| 12 | `20261201_133816_451624` | 152／16／132 | 50.67% | 7.88 | 110／110 | 10／10 |
| 合計 | | 887／67／546 | 59.13% | 24.38 | 550／550 | 48／50 |

跨世代固定評估涵蓋 G0 到 G50，每 5 代評估 10 位候選，每位候選 300 場。兩次未替換均因提案失敗。

| 檔案 | 內容 |
| --- | --- |
| [manifest.json](manifest.json) | Run IDs、評估協定與 GUI 資料表索引 |
| [points.csv](points.csv) | 自我對弈、多樣性、終測，以及全部與各固定對手的跨世代曲線 |
| [fixed_coverage.csv](fixed_coverage.csv) | 固定評估的候選涵蓋率 |
| [aggregates.csv](aggregates.csv) | 跨 seed 圖表摘要 |
| [opponents.csv](opponents.csv) | 各 seed 與合計的終測對手統計 |
| [fixed_candidates.csv](fixed_candidates.csv) | 550 筆候選的搜尋分數、固定評估勝和敗與平均對局分數 |
| [final_matches.csv](final_matches.csv) | 1,500 場 G50 終測的對手、地圖、先後手、結果與分數明細 |
| [wmr_decisions.csv](wmr_decisions.csv) | 50 次補強的目標、原候選、提案候選與替換結果 |
| [wmr_opponent_rates.csv](wmr_opponent_rates.csv) | 各補強世代選出目標前，各對手的勝場數、完成場數與勝率 |

GUI 的「實驗分析」可直接選擇 **1122-WMR**。靜態圖包含 [自我對弈](self_play.png)、[固定對手評估](fixed.png) 與 [多樣性](diversity.png)。
