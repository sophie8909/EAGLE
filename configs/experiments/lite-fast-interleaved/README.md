# lite-fast 交錯批次

每個 seed 先跑 `lite-fast-dc`，再跑 `lite-fast-maxsolve`，依序完成 seed 8、9、10、11、12，共十個 run。兩版都從 G1 起每代反思，連續五代最佳 Game Performance 未提高時提前停止，最多演化 50 代。

兩版沿用相同的框架與 1 GPT + 9 Qwen 初始化設定。每次 run 各自執行初始化。同一 seed 的兩次 run 以相同的隨機種子啟動。

在 EAGLE GUI 選取這個設定資料夾，或從 repo 根目錄啟動。

```sh
./experiment.sh configs/experiments/lite-fast-interleaved
```

中斷後可從該資料夾續跑。

```sh
./experiment.sh --resume configs/experiments/lite-fast-interleaved
```

分析頁使用 `lite-fast-interleaved` 比較這兩個版本。
