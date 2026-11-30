# EAGLE 實驗總索引

## 2026-11-30 現況（台北時間）

本次盤點依據 Git 內的 `results/`、本 checkout 可讀的 `runs/` 和歷史報告。終測是選定代表候選的固定對手成績。跨世代固定評估則是在指定世代評估整個族群。兩項各有自己的完成狀態。

### 已發布的結果

| 實驗 | Seeds／世代 | 每 seed 終測場次 | 合計勝／和／敗 | 勝率 | 終測平均分數 |
|---|---|---:|---:|---:|---:|
| [1114｜10 Qwen 初始＋純 EA](../results/1114_qwen_gen0_local_evolution_50x10_seed8_12/manifest.json) | 8–12／G50 | 600 | 1656／37／1307 | 55.20% | 13.24 |
| [1122｜1 GPT＋9 Qwen 初始＋純 EA](../results/1122_1gpt_9qwen_gen0_local_evolution_50x10_seed8_12/manifest.json) | 8–12／G50 | 300 | 836／71／593 | 55.73% | 17.28 |
| [1122-WMR｜每 5 代補強最弱對局](../results/1122-wmr/README.md) | 8–10／G50 | 300 | 549／51／300 | 61.00% | 29.22 |
| [單一 GPT baseline](../results/gpt_baseline_gen0/README.md) | 8／G0 | 600 | 265／10／325 | 44.17% | −9.51 |

1114、1122 各有五個 seeds 完成搜尋、終測與跨世代固定評估。兩組終測場次和評估協定不同，上表呈現各自的結果，正式配對比較需要同一套協定。單一 GPT baseline 只有 seed 8 的 G0 單點。發布的 seed 8 已分別選用 1114 的 11/21 WSL 重跑與 1122 的 11/23 完整重跑。[結果包與 GUI 說明](../results/README.md)

1122-WMR 的 seeds 8–10 各完成 110 筆跨世代固定評估。實驗設定涵蓋 seeds 8–12，目前缺少兩個 WMR seeds 的來源結果。[WMR 設定](../configs/experiments/1122_wmr_1gpt_9qwen_50x10_seed8_12.yaml)

### Original 與 Diversity control

兩組共用 `1 GPT + 9 local` 初始化及族群大小 10，seeds 8–12 均完成 G50。Original 依 Game Performance 分層選擇。Diversity control 先保留 8 名高分個體，另外 2 席按行為距離選擇。每個 run 的代表候選終測為 600 場。Seeds 10–12 每 5 代固定評估 10 個候選，從 G0 到 G50 共 110 筆。[設定與 runtime 版本](../configs/experiments/slide78_1gpt_9local_seed10_12/README.md)

| Seed | 版本 | Run ID | G50 終測勝／和／敗 | 跨世代固定評估 |
|---:|---|---|---:|---|
| 8 | Original | `20261109_072720_479146` | 364／9／227 | 110 筆全族群分數 |
| 8 | Diversity control | `20261111_131257_292954` | 463／11／126 | 無已保存數據 |
| 9 | Original | `20261109_150205_472817` | 431／0／169 | 110 筆全族群分數 |
| 9 | Diversity control | `20261112_011300_617215` | 352／10／238 | 無已保存數據 |
| 10 | Original | `20261128_023707_017744` | 377／5／218 | 110/110 |
| 10 | Diversity control | `20261125_123326_193861` | 417／6／177 | 110/110，11/29 續跑完成 |
| 11 | Original | `20261128_140038_130309` | 359／5／236 | 110/110 |
| 11 | Diversity control | `20261126_012842_240429` | 305／3／292 | 110/110，採用 `harvest_recovery` |
| 12 | Original | `20261129_013720_566473` | 400／5／195 | 110/110 |
| 12 | Diversity control | `20261127_131914_414762` | 324／10／266 | 110/110 |

- 六次補跑都到 G50，各有 600 場有效終測與 110 筆完整的跨世代固定評估。Diversity control seed 10 的 `20261125_184955_896739` 在產出 G0 前中斷，這個額外嘗試未納入表格。
- Diversity control seed 10 於 11/29 14:33（台北時間）沿用原評估協定補完原先中斷的跨世代評估，保留 69 筆完成結果，新增 41 筆共 24,600 場，零錯誤。完整摘要位於 `final_test/cross_generation/fixed_evaluation_summary.json`。
- Diversity control seed 11 的原始終測有 10 場錯誤，原始跨世代評估另有 320 場錯誤。`final_test/harvest_recovery/` 以修補過的 Harvest 類別重播這 330 場。補齊的 600 場終測已寫入分析工具預設讀取的 `final_test/final_test_summary.json`，原始終測摘要與表格保存在 `final_test/original_final_test/`。跨世代評估的修復結果仍在 `final_test/harvest_recovery/cross_generation/`。
- Seeds 8、9 的資料源自已保存的結果表。各 seed 保留來源記錄的評估協定。兩組在 seed 12 的終測與跨世代固定評估協定一致，seeds 10、11 使用不同的 MicroRTS 版本身分。[Seeds 8–9 對照結果](../Meeting/1113/report.md)
- 補跑的原始摘要在本機 `runs/`，按表中 Run ID 定位。GUI 可直接讀取合併後的 seeds 8–12。[Original 結果包](../results/original_1gpt_9local_seed8_12/) · [Diversity control 結果包](../results/diversity_control_1gpt_9local_seed8_12/)

### 已有設定及歷史資料

| 實驗 | 可查閱的內容 |
|---|---|
| [1113｜初始化與多樣性控制](../Meeting/1113/report.md) | 10 GPT 對 1 GPT＋9 local 的 G100 比較有 seeds 8–10，G50 比較有 seeds 8、9。另有 Original 對 Diversity control 的 G50 seeds 8、9。 |
| [1030｜GPT slot-selection ablation](../configs/experiments/1030_gpt_framework_slot_ablation_seed8_10/RESULTS.md) | 單一 GPT、純 local evolution、GPT 初始個體加 local evolution 的歷史結果。 |
| 9–10 月早期實驗 | Code Reflection、生成模型、framework stability、nearest 與 reflection。見 [0907 後結果](../docs/experiment_results_after_0907.md)、[10/29 實驗比較](../Meeting/20261029_experiment_comparison/source_report.md) 及下方快照。 |

1113 報告與舊收斂報告的 G100、1 GPT＋9 local、seed 10 表列值有出入。原始比較 CSV 與 1113 報告對應 `43.40`，舊報告表格寫成 `5.84`。[G100 原始比較 CSV](all_gpt_vs_one_gpt_convergence/comparison.csv) · [舊收斂報告](20261107_all_gpt_vs_one_gpt_convergence.md)

## 2026-10-24 歷史快照

整理日期：2026-10-24

本索引統一整理 `runs/` 下的 48 個 manifest-backed runs，以及 4 個非標準資料目錄。既有 run 目錄不搬移，避免破壞 artifact 內的相對路徑、resume 參照與 provenance。

### 狀態總覽

| 類別 | 數量 | 說明 |
|---|---:|---|
| manifest-backed runs | 48 | 可由 `manifest.json`、`config.yaml`、`summary.json` 追蹤 |
| complete | 42 | 有完整 generation checkpoint |
| running | 2 | `20261018_111217_933817`、`20261020_004608_464397` |
| initialized | 3 | 尚未產生完整 generation |
| interrupted | 1 | `20261023_151144_972582` |
| 非標準目錄 | 4 | framework bootstrap、LLM stability、reflection inspection 資料 |

### 實驗組別

| 實驗名稱 | Runs | 完成 | generations | best fitness 平均 | 備註 |
|---|---:|---:|---:|---:|---|
| `ministral3_8b_deterministic_dsl_3x2_seed8_3runs` | 2 | 2 | 3 / 20 | 31.742 | deterministic DSL 早期基準 |
| `fixed_worker_combat_framework_fixed_init_coach_20x10_seed8_1run` | 1 | 1 | 20 | 0.248 | framework coach |
| `qwen3_5_9b_framework_coach_tournament_pool_20x10_seed8_1run` | 1 | 1 | 20 | -61.810 | framework coach tournament pool |
| `qwen3_5_9b_gen2_pop3_smoke` | 1 | 1 | 2 | -46.903 | smoke run |
| `qwen3_5_9b_gen2_pop3_seed8_13_2run` | 4 | 4 | 2 | -49.548 | population 3、generation 2 |
| `qwen3_5_9b_rich_framework_local_20x10_seed8_1run` | 2 | 2 | 20 | 1.272 | seed 8 重複 run |
| `qwen3_5_9b_rich_framework_local_20x10_seed9_1run` | 1 | 1 | 20 | 25.733 | seed 9 |
| `qwen3_5_9b_rich_framework_local_20x10_seed10_1run` | 1 | 1 | 20 | -32.037 | seed 10 |
| `qwen3_5_9b_rich_framework_local_20x10_seed11_1run` | 3 | 1 | 9 / 20 | 10.988 | 1 complete、1 running、1 initialized |
| `qwen3_5_9b_rich_framework_local_20x10_seed12_1run` | 1 | 1 | 20 | 6.761 | seed 12 |
| `qwen3_5_9b_rich_framework_local_20x10_seed13_1run` | 1 | 1 | 20 | 18.267 | seed 13 |
| `qwen3_5_9b_rich_framework_local_20x20_seed8_1run` | 1 | 0 | 14 | — | running、population 20 |
| `qwen3_5_9b_rich_framework_stability_20x10_seed8_13_1run` | 13 | 12 | 20 | 4.758 | stability 重複試驗 |
| `qwen3_5_9b_rich_framework_stability_20x10_seed8_13_2run` | 5 | 4 | 20 | 12.488 | seed 8 / 13 重複試驗 |
| `qwen3_5_9b_rich_framework_stability_20x10_seed14_17_1run` | 4 | 4 | 20 | -8.499 | seed 14–17 |
| `qwen3_5_9b_rich_framework_local_nearest_20x10_seed8_13_1run` | 7 | 6 | 20 | 10.688 | 最新主實驗；另有 1 interrupted |

### Run 對照表

#### Deterministic / framework / smoke

| Run | 狀態 | Seed | Latest generation | Best fitness |
|---|---|---:|---:|---:|
| `20261015_002808_801634` | complete | 8 | 3 | 1.000 |
| `20261015_003919_084002` | complete | 8 | 20 | 62.484 |
| `20261016_164627_002786` | complete | 8 | 20 | 0.248 |
| `20261017_204454_103571` | complete | 8 | 20 | -61.810 |
| `20261023_114130_876274` | complete | 8 | 2 | -46.903 |
| `20261023_121202_353868` | complete | 8 | 2 | -46.902 |
| `20261023_122938_462298` | complete | 8 | 2 | -46.909 |
| `20261023_124713_922225` | complete | 13 | 2 | -52.190 |
| `20261023_130629_120085` | complete | 13 | 2 | -52.189 |

#### Rich framework local runs

| Run | 狀態 | Seed | Latest generation | Best fitness |
|---|---|---:|---:|---:|
| `20261018_111217_933817` | running | 8 | 14 | — |
| `20261018_221813_144537` | complete | 8 | 20 | -3.049 |
| `20261019_103405_871333` | complete | 10 | 20 | -32.037 |
| `20261019_152601_037528` | complete | 8 | 20 | 5.592 |
| `20261019_182037_312877` | complete | 9 | 20 | 25.733 |
| `20261020_004608_464397` | running | 11 | 9 | — |
| `20261020_135305_553916` | initialized | 11 | — | — |
| `20261020_135403_027378` | complete | 11 | 20 | 10.988 |
| `20261020_170514_392422` | complete | 12 | 20 | 6.761 |
| `20261020_195907_969170` | complete | 13 | 20 | 18.267 |

#### Stability runs

| Run | 狀態 | Seed | Best fitness |
|---|---|---:|---:|
| `20261021_000802_079435` | complete | 8 | -3.340 |
| `20261021_000858_164126` | initialized | 8 | — |
| `20261021_002848_496277` | complete | 8 | -3.342 |
| `20261021_032835_200412` | complete | 9 | 22.144 |
| `20261021_034914_985024` | complete | 9 | 23.000 |
| `20261021_072155_634143` | complete | 10 | -32.023 |
| `20261021_074505_348782` | complete | 10 | -32.033 |
| `20261021_125407_989371` | complete | 11 | 8.062 |
| `20261021_131355_062329` | complete | 11 | 13.118 |
| `20261021_163608_762480` | complete | 12 | 7.050 |
| `20261021_165442_013504` | complete | 12 | 8.561 |
| `20261021_200241_561743` | complete | 13 | 22.947 |
| `20261021_202021_187555` | complete | 13 | 22.949 |
| `20261022_015253_469117` | complete | 14 | 6.448 |
| `20261022_050957_656912` | complete | 15 | -49.480 |
| `20261022_094546_883680` | complete | 16 | -14.165 |
| `20261022_130947_147866` | complete | 17 | 23.201 |
| `20261022_165926_955459` | complete | 8 | 1.489 |
| `20261022_195201_240568` | complete | 8 | 3.373 |
| `20261022_224427_107383` | complete | 13 | 22.109 |
| `20261023_021814_646736` | complete | 13 | 22.981 |
| `20261023_114039_170495` | initialized | 8 | — |

#### 當時最新的 nearest runs

| Run | 狀態 | Seed | Best fitness |
|---|---|---:|---:|
| `20261023_151144_972582` | interrupted | 8 | — |
| `20261023_151204_341358` | complete | 8 | 2.068 |
| `20261023_180405_787806` | complete | 9 | 23.514 |
| `20261023_212812_281819` | complete | 10 | -14.280 |
| `20261024_011410_881302` | complete | 11 | 17.450 |
| `20261024_042841_102310` | complete | 12 | 13.635 |
| `20261024_072749_959729` | complete | 13 | 21.738 |

### 非標準資料目錄

| 目錄 | 用途 |
|---|---|
| `runs/framework_bootstrap/` | framework bundle/bootstrap 輸入與報告 |
| `runs/llm_stability/` | LLM stability report |
| `runs/llm_stability_restart/` | stability restart matrix |
| `runs/reflection_inspections/` | reflection inspection 實驗摘要與 timing |

### Artifact 保留與清理策略

保留：

- `manifest.json`、`config.yaml`、`summary.json`
- generation snapshots、policy records、lineage、genotype、phenotype
- candidate/evaluation/objective/game-performance 摘要
- compilation/integration 結果與 command metadata
- match `result.json`、`raw_result.json`、`performance_breakdown.json`、`match_metadata.json`
- `timing.jsonl` 與必要的 raw LLM artifacts

清理：

- 逐場 `telemetry.json.gz`
- 逐場 `match_trace.jsonl.gz`
- 逐場及 integration/compilation 的 `stdout.txt`、`stderr.txt`
- match commentary 目錄

清理不影響 generation summary、fitness、W/L/D 統計或 final-test summary；但不再保留逐場 trace、telemetry 與 process console 輸出。
