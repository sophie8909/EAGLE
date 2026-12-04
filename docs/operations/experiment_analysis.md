# Experiment Analysis

Open **實驗分析** in the local GUI started by `gui.cmd` through WSL.
The sidebar lists published experiment packages from `results/`. While the
analysis tab is visible, it checks for added or updated packages every five
seconds and keeps the current selection. Check experiments to add them to the charts and tables
immediately. The table above the charts shows the selected initialization,
evolution method, completed generation, seeds, and Final Test match count.
The fixed benchmark defaults to all opponents. The opponent selector loads
that opponent's score series where available.

The [result catalog](../../results/README.md) describes available seed ranges
and benchmark coverage. The plots share axes and retain separate seed summaries
for each experiment and recorded evaluation protocol.

## Archive locations and treatment labels

Create `logs/experiment-analysis.yaml` on the machine running the GUI.
Repository-relative paths resolve from the checkout. Path mappings match
directory prefixes, with the longest match taking precedence. The local settings
file lives under the ignored `logs/` directory.

```yaml
schema_version: eagle-analysis-settings-v1
path_mappings:
  /home/mhlab/EAGLE/runs: D:/EAGLE-archive/runs
batches:
  configs/experiments/1108_gpt_vs_local_50x10_seed8_9/experiment.yaml:
    experiment: november-initialization
    treatments:
      10_gpt_initial_seed8_9.yaml:
        id: all-gpt
        label: 10 GPT initial
      1_gpt_9_local_seed8_9.yaml:
        id: one-gpt
        label: 1 GPT + 9 local
runs:
  - path: D:/EAGLE-archive/old/20261109_072720_479146
    experiment: november-initialization
    treatment: one-gpt
    benchmarks:
      - path: D:/EAGLE-archive/evaluation/fixed_evaluation_summary.json
```

Use the same experiment and treatment IDs to group matching conditions across
batches. IDs accept ASCII letters, digits, underscores and hyphens. A run
registration can also resolve ambiguous assignments or attach benchmark evidence
to an indexed run. Give the GUI access to the original `manifest.json`,
`config.yaml`, and the artifacts for the metrics you want to see. Diagnostics
list missing, ambiguous, unassigned, or unreadable sources.

For an archive that retained only a candidate-level fixed-evaluation CSV,
supply the historical `run_id` and integer `seed` on the run registration.
Set the benchmark `path` to the CSV, `label` to its exact treatment label, and
`population_size` to the expected population. A benchmark can also name a
recorded `protocol` JSON. Without it, the GUI shows the imported seed curve
individually.

## Interpret comparisons

Each convergence mean gives each contributing seed equal weight at that
generation. The band is the observed minimum–maximum for two or more seeds.
The analysis API's fixed cohort option uses seeds with observations at every observed checkpoint
in the selected range. Changing opponents affect the interpretation of self-play
scores. The default fixed-benchmark population mean requires complete coverage
of the committed population at the checkpoint. Representative and population-best
views use distinct selection rules. Diversity curves use the verified ordered
probe-state hashes, probe code, and normalization when the dataset files are
available. The source dataset IDs remain in the point records. Without the files,
the analysis uses the recorded dataset identity.

The analysis API's paired mode uses common seeds and a common observed generation horizon. Deltas
subtract the baseline value for the same seed and generation. Final-test endpoints
can come from different generations. Their per-seed rows identify requested and
evaluated generations, including fallback selection. A same-generation delta
requires compatible observations at a shared checkpoint.

Benchmark aggregates and paired deltas require recorded protocol identity.
Old final-test evidence can still show individual scores and match outcomes
when hashes or scoring provenance are missing. Pooled win rate divides wins by
counted wins, draws and losses. Mean seed win rate averages each seed's defined
rate. Errors and contained opponent faults have their own columns.

## Share results

Use **下載可見資料 CSV** to download the checked experiments. To publish a
completed experiment from its batch or local analysis registration, run this
from the checkout with your normal EAGLE Python environment.

```text
python -m eagle.analysis.experiment_dashboard <experiment-id>
```

The CLI and `/api/analysis/export` write `results/<experiment-id>/`. Review and
commit that package to share it. The `runs/` tree stays local and is ignored by
Git. It retains execution evidence for resume, inspection and re-export.

`wmr-lite-dc` and `wmr-lite-maxsolve` refresh their named result packages after
each successful final-test job. The packages accumulate completed seeds.

Each result package contains a `manifest.json`, CSV tables (`points`,
`aggregates`, `deltas`, `opponents`, `fixed_coverage`) and PNG charts. The v2
manifest holds metadata, file locations, column types and table hashes.
`points.csv` includes self-play,
final-test, all-opponent aggregates, and one fixed-opponent cross-generation
curve per recorded opponent. `opponents.csv` contains per-seed and pooled
final-test W/D/L, win rate, and mean match score.

The GUI reads committed packages from `results/` directly, so another machine
only needs the repository checkout to inspect them. It still reads `runs/` only
for live experiment status, resume, candidate browsing, and MicroRTS observation.
The analysis API can still open explicitly selected v1 packages. New exports
always write to `results/`. Use the source runs to export a different scope.
For a completed Harvest repair with zero remaining errors, publication uses its
recovered Final Test and fixed-benchmark summaries.

## Resume an interrupted cross-generation evaluation

Run the standalone fixed evaluator with the original checkpoint list and
selection mode. For example, to resume an all-candidate evaluation at
checkpoints 0, 5, and 10, use:

```text
python -m eagle.fixed_evaluation --run-dir <run> --output-dir <run>/final_test/cross_generation --all-candidates --generations 0 5 10 --resume
```

Include the original `--seed` if the evaluation used a seed override. Resume
validates the frozen protocol and candidate selections and preserves completed
rows and the ordinary Final Test outputs.
