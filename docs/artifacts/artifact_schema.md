# Artifact schema

## Initial framework strategy descriptions (2026-11-04)

The effective `framework.initial_strategy_mode` is persisted in resolved config
and `framework_initial_strategy_mode` in the run manifest; missing legacy values
mean `authored`. Opt-in `llm_plus_authored` preserves generated-description
request/raw-response/validation evidence before complete-genome selection.
Candidate descriptions use the existing `strategy_description` snapshot and
text artifact; active genotype and lineage schema versions remain unchanged.

## DSL and pre-crossover source contract (LLM materialization mode)

New `strategy_prompt` payloads are canonical `eagle-strategy-dsl-v1` JSON;
historical natural-language artifacts are read-only and incompatible resume is
rejected. Each source check owns candidate/check-ID `mutation/code_reflection/`
evidence; source-parent files are never overwritten. Normal children retain
compact `pre_crossover_code_checks` references. Code gate/controller state is v6;
normal AOS rewards cover Strategy and Prompt only.

Each normal child stores `pre_crossover_code_checks` entries with
`source_candidate_id`, `gate_candidate_id`, `healthy`, `reflection_status`,
`revision_required`, and `artifact_path` (`../{gate_id}/mutation/code_reflection`).
Source A uses a deterministic source-check ID; donor B, when needed,
uses a deterministic donor-check ID. Evidence belongs to check candidates, never
the evaluated source-parent directory. A defective/failed check emits its
one-parent diagnosed child, preserving the fixed offspring count.
Healthy audit-only check snapshots use `operator: code_check` (with
`mutation_type: code`); actual corrective offspring use `operator: mutation`.
Semantic analysis excludes `code_check` audits from candidate/unavailable counts,
so population statistics describe actual individuals. Source parents remain unchanged.

Resolved configs carry `evolution_protocol: eagle-dsl-pre-crossover-v1` and
`strategy_policy_format: eagle-strategy-dsl-v1`. Resume requires the protocol
marker before touching run artifacts. Candidate/artifact schema versions remain
current, with an additional `strategy_policy_format` field; operator state uses
`eagle-reflection-operator-v6`. Historical runs remain inspectable, but cannot
resume under the changed algorithm.


This document owns the LLM-mode `eagle-run-v2`, `eagle-generation-v3`, and `eagle-candidate-v6` layout (`phase4-v6`), plus the deterministic-mode artifact version described below. Timing and lineage fields are defined by `timing_schema.md` and `lineage_schema.md`.

## Published experiment results

`results/<experiment-id>/` is the Git-tracked analysis output. The
`eagle-experiment-results-v2` manifest identifies selected runs and protocols,
maps files, and records column types and SHA-256 for the authoritative
`points`, `opponents`, and `fixed_coverage` CSVs. Hashes use UTF-8 text with
normalized LF line endings. The GUI builds its selected summaries from these
tables. Generated aggregate CSVs and PNGs are available for offline use.

`runs/` is the ignored source of execution evidence, including checkpoints,
candidate data, per-match results, and Final Test summaries. Publishing leaves
that evidence in place and records run IDs and relative source names in the
package. Packages can be read without access to the source run directories.

## Run root

Run manifests record `self_play_survivor_policy` alongside the resolved
`evaluation.self_play_survivor_policy` setting. Resume checks the two values and
reads older manifests without the field as `diversity_control`.

GUI-facing fresh runs are grouped as `runs/<version>/seed_<seed>/<attempt>/`.
The version groups resolved initialization, selection, and reflection choices.
On Windows and on WSL runs stored under `/mnt/<drive>`, long version labels use a
short initialization prefix and a digest of the full version label, leaving room
for nested candidate and Java paths.
Each attempt keeps its own canonical `eagle-run-v2` directory. Explicit
`run_id` callers may continue to place a run at the supplied legacy root.

```text
runs/<version>/seed_<seed>/<attempt>/
├── manifest.json
├── config.yaml
├── summary.json
├── timing.jsonl
├── generations/
│   └── generation_NNNN_semantic_distances.jsonl
├── candidates/
├── generated_agents/
├── classes/
├── archives/
│   ├── strategy.json
│   ├── semantic_signature_cache/
│   └── error_memory.jsonl       # created when failures exist
├── llm_logs/
├── framework/                    # framework_slots only
│   └── bundle.json
└── final_test/
```

`config.yaml` is the one immutable, fully resolved experiment definition used by
runtime and search. It contains defaults, absolute runtime paths where needed, the
primary `model` and optional `generation_model`, LLM behavior, EA settings
including `survivor_selection: mu_plus_lambda`, `candidate_java_mode`,
`java_materialization_mode`, `java_compiler_version`, and `parent_evaluation_mode`,
reflection mode/probabilities, and the evaluation matrix. Deterministic mode
requires `candidate_java_mode: generated_phenotype` and
`parent_evaluation_mode: reuse_cached`. `evaluation.match_workers`, model
`gpu_layers`, `threads`, and `parallel` are rejected config keys. The persisted
`evaluation.match_execution` is `parallel` by default and may be `serial` for
one-worker match execution. The runtime uses GPU layers `999`, eight model
threads, two server slots, and two LLM workers. The optional
`evaluation.parallel_match_workers` positive integer is saved in the run config
when specified. Older configs use the ten-worker default in parallel mode;
serial mode uses one. `context_size` remains the per-request limit; the server allocates
twice that amount for two slots. `match_timeout_seconds` controls each match
process limit. Resolved configs record the fixed `match_artifact_mode: compact`
for compatibility. Every resolved `evaluation.maps` entry is a `{path,
tick_limit}` mapping, even when the source config used a string map path and
inherited the top-level fallback. New runs do not write `source_config`,
`resolved_config.json`, or `prompt_snapshot.json`.

For deterministic reference policies, `generation/compiler_evidence.json` and
the projected generation result include `reference_agent` and
`reference_source_sha256`. Both are null for ordinary rule policies. Readers
accept only `WorkerRush` and verify the hash against the vendored canonical
source before reconstructing a successful candidate.

`manifest.json` stays small: schema/run identity, timestamps, status,
experiment/reflection identity, `model_name`, `generation_model_name`, and
`latest_generation`. Terminal status is `complete`, `interrupted`, or `failed`;
interrupted/failed records include resumability and their interruption/failure
metadata without replacing the last atomic generation. It never embeds the
config. `summary.json` stores completion/reporting fields, final population IDs,
and a reference to the best runnable candidate in the final population; the
reference is
null` when every final candidate failed. It does not copy
candidate snapshots.

`timing.jsonl` is the canonical append-only run timing stream. Archive data lives only below `archives/`.

For `framework_slots`, an explicit `framework.bundle_path` is validated during
config resolution and its bundle version and exact-byte SHA-256 are recorded.
Without that path, fresh startup requires `framework.design_brief` and uses
optional `framework.model` (default `openai/gpt-oss-120b`) to create the bundle.
Both paths publish the validated exact bytes as run-owned
`framework/bundle.json` before search and point the runtime config at that file.
The manifest records `framework_bundle_version`, `framework_bundle_sha256`, and
`framework_bundle_artifact: framework/bundle.json`, plus the resolved
`framework_bootstrap_scope` and `framework_bootstrap_max_attempts`. With
`bootstrap_scope: experiment`, the first scheduled seed owns provider attempt
evidence; every later seed stores an independent run-owned copy of the same
initial bytes and hash, then produces only its own later reflection versions.
Once those fields and the
run-owned bytes agree, `startup_checkpoint: framework_frozen` marks the
pre-generation checkpoint and `resumable` is true even when
`latest_generation` is null. Older manifests without the marker remain
compatible when the resolved config, manifest fences, and exact bytes prove the
same checkpoint. The frozen file is immutable.
Resume validates its exact bytes, compares design brief, bootstrap backend/model,
scope/attempt limit, and evolution mode, and never repeats initial bootstrap.
Folder resume uses seed 0's frozen checkpoint as the source for missing later
replicates. When generation zero is
not yet atomic, resume moves partial candidate, class, generation,
initialization, LLM-log, archive, final-test, and run-timing evidence below
`archives/interrupted_work/startup_attempt_<nnnn>/`, then replays generation
zero from the frozen framework. Failed bootstrap preserves
attempts and a failed manifest; pending config cannot resume without a usable
frozen bundle. If recording a startup failure also fails, the original error is
reported and the artifact error is logged as a warning. Failed replicate startup
does not bind a folder-batch index slot.
The resolved `framework.evolution_mode` defaults to `local` and must match on
resume; it does not alter the bundle or materializer version.
When `framework.initial_genomes` is present, the resolved config records the
list while the manifest records its canonical ordered-list hash and count;
these values are part of the startup/resume identity and are mutually exclusive with
`framework_gpt_initial_candidates`.
In `llm_coach` mode, `framework.coach_offspring_probability` is resume-fenced
and recorded as manifest field
`framework_coach_offspring_probability`. A missing field in an older manifest
means `null`, preserving legacy Coach behavior. `null` is the default; numeric
values are in the inclusive range `0.0`–`1.0`. A numeric value requires
`framework.evolution_mode: llm_coach`; config validation rejects it in the other
modes.

In `reflection`, additional immutable bundles live under
`framework/versions/<sha256>/bundle.json`. The initial root bundle/config and
manifest identity remain unchanged. Completed generation snapshots select the
active version; resume validates that version and ignores uncommitted attempt
files. Each accepted version has `reflection.json`
(`eagle-framework-reflection-version-v1`) with its parent/new hashes, generation,
accepted status, and reflection artifact reference.

Reflection invocations live under
`framework/reflections/generation_<nnnn>/invocation_<nnn>/`, retaining previous
bundle, complete survivor-genome/fitness evidence, every request/raw response,
parse/repair result, compilation probes, and final outcome. A replay uses a fresh
invocation, preserving interrupted evidence. Migration evidence
(`eagle-framework-migration-v1`) records parent/replica genomes, source
`framework_coach`, and removed/changed slot IDs; it has no default migration.
Coach attempts live at `coach/attempt_<nnn>/` with `request.txt`,
`response_raw.txt`, and `result.json`. The response schema
`eagle-framework-coach-migration-v1` pins the new exact-byte bundle hash and
contains complete new genomes for exactly all prior source IDs. Coach errors
reject the outer framework proposal and share its repair budget. Source candidate
artifacts remain immutable. Each candidate
references the bundle version that rendered its phenotype. Raw responses precede
parsing; exhaustion records fallback without changing the active version.

Reflection candidates optionally persist `strategy_description` and
`genotype/strategy_description.txt`; missing descriptions in older snapshots
remain compatible. Generation-zero descriptions and Coach slot filling retain
evidence at `initialization/framework_strategy/attempt_<nnn>/`, with
`request.txt`, `response_raw.txt`, and `result.json`. Filling uses
`eagle-framework-coach-migration-v1`; malformed production output exhausts at
most four calls and fails initialization without random/default fallback.
At a boundary, separate strategy-revision attempts
live under `strategy_revision/attempt_<nnn>/` in the reflection invocation,
before the separate `coach/` fill attempts. Evidence retains old and revised
descriptions using response schema `eagle-framework-strategy-revision-v1`,
whose complete ID mapping requires nonempty text but permits equal later
descriptions. Evidence also retains every prior genome/fitness, complete source-ID coverage, and raw
responses before parsing. Revision/fill/schema/compilation failure shares the
outer proposal repair budget, and exhaustion keeps old descriptions, genomes,
and framework together. Local offspring inherit parent A's description.
Successful transitions persist revised descriptions/genomes even if the bundle
bytes remain unchanged.

In `option_reflection`, the root `framework/bundle.json` is the only legal
bundle for every candidate. Invocations live under
`framework/option_reflections/generation_<nnnn>/invocation_<nnn>/` and use
outer result schema `eagle-framework-option-reflection-v1`. They retain the
frozen bundle, complete survivor evidence, numbered strategy-revision and Coach
selection attempts, compilation probes, bounded attempt diagnostics, and
`eagle-framework-migration-v1` records with
`reflection_scope: control_genome`. Candidate operator
`framework_option_reflection` creates one-source replicas pinned to the same
root hash; removed slots are always empty. Exhaustion records `rollback` and
ordinary self-play context refresh preserves the old descriptions/genomes.
No `framework/versions/` or accepted-version `reflection.json` is written.
## Generation snapshot

`generations/generation_<nnnn>.json` contains:

- generation number;
- population entries with candidate ID, status, active-mode fitness, and compact semantic signature;
- best/reporting candidate ID;
- aggregate objective, opponent, diversity, and timing-derived metrics;
- one canonical reflection-operator/AOS generation record.

Generation metric match counts are population totals: `expected_match_count`
and `completed_match_count` sum the corresponding values from every candidate,
including candidates blocked before matches.

Each generation also has a lightweight flat sidecar at
`generations/generation_<nnnn>_policies.jsonl`. It contains one
`eagle-generation-policy-v2` record, in population order, for every population
candidate with a non-empty `strategy_prompt`. Records contain the generation,
candidate ID, strategy-parent ID, operator, mutation type, and a run-relative
reference to the candidate's canonical `genotype/policy_prompt.txt`. When
known, they also reference the parent strategy prompt and the candidate's
Strategy Reflection metadata. Full strategy text is not duplicated in this
index.

Only the non-canonical `parent_evaluation_mode: regenerate_same_genotype`
treatment additionally writes
`generations/generation_<nnnn>_parent_rematerialization.json`. Each record maps
an immutable source parent to its fresh evaluation replica and includes the
three genotype component hashes, source/new Java hashes, replica fitness and
status, corresponding source fitness/status, direct genotype/Java-change flags,
and survivor flag. The old parent candidate directory remains immutable.

The `eagle-reflection-operator-v6` AOS record contains `mode`, probabilities before/after, nullable
Strategy/Prompt rewards, `reward_source`, operator state, and transitions.
Static mode records `reward_source: static`, null rewards, and unchanged
probabilities. Resume restores adaptive state from the latest generation file.
There is no `generation_metrics.jsonl` or `final_population.json` in new runs.

The run config records the stagnation threshold and mode, and the manifest
records the mode for resume validation. Runs with `stagnation_mode:
best_game_performance` record `stagnation_best_game_performance` in each
positive generation snapshot alongside `stagnation_count`. The score is the
running high within the active opponent snapshot, seeded from the evaluated
parents at a refresh. Resume restores both values from the last committed
generation. Older manifests without a mode use `population`.

Candidate recovery adds atomic `eagle-candidate-checkpoint-v1` records under
`checkpoints/generation_<nnnn>/`. Each evaluated-candidate record pins the
replayed input digest and references canonical candidate, Java, and class
artifacts. LLM-dependent stages can record their intermediate candidate state
and the evidence needed to restore it. The run config and manifest record the
checkpoint mode. A non-framework run ready for candidate recovery in
generation zero records `startup_checkpoint: candidate_recovery_ready`.
Generation recovery relies on the existing snapshot and manifest.

Derived `eagle-analysis-v2` agent, opponent-win-rate, and single-match rows are
expanded from these selected-population snapshots. Their `generation` column is
the survivor snapshot generation used on plot axes, while `birth_generation`
retains the candidate's creation generation. A retained parent is consequently
represented in every generation where it remains selected, without copying its
canonical candidate state.

## Candidate snapshot and evidence

```text
candidates/<candidate_id>/
├── candidate.json
├── lineage.json
├── timing.json
├── genotype/
│   ├── policy_prompt.txt
│   ├── strategy_signature.json
│   ├── code_generation_prompt.txt
│   └── inherited_java.java             # inherited_genotype mode only
├── initialization/
│   └── policy_generation/               # LLM-generated seed policies only
│       ├── result.json
│       └── attempts/attempt_<nnn>/
│           ├── request.txt
│           ├── response_raw.txt
│           ├── result.json
│           └── timing.json
├── phenotype/                         # compilation success only
│   └── CandidateAgent.java
├── crossover/provenance.json
├── mutation/
│   ├── strategy_reflection/
│   ├── prompt_reflection/
│   ├── code_reflection/
├── aos/
├── generation/
│   ├── attempts/
│   │   └── attempt_NNN/
│   │       ├── request.txt
│   │       ├── response_raw.txt
│   │       ├── extracted_candidate.java
│   │       ├── normalized_candidate.java
│   │       ├── repair_input.json       # compile_repair only
│   │       ├── validation/
│   │       ├── compilation/
│   │       ├── timing.json
│   │       └── result.json
│   ├── repair_ledger.json
│   ├── failed_candidate.java           # source_without_generation only
│   └── result.json                     # selected/final pointers
├── validation/validation_result.json
├── compilation/
├── integration/
├── matches/
└── evaluation/
    ├── game_performance.json
    ├── commentary_aggregation.json
    ├── code_quality.json
    ├── semantic_signature.json
    └── objectives.json
```

In `framework_slots`, the mode-specific candidate subset replaces prompt files
with `genotype/control_genome.json` and adds
`generation/framework_evidence.json` plus, when rendering produced source,
`generation/rendered_candidate.java`. Candidate/lineage schema versions are
`eagle-candidate-v8` and `4.0`. The candidate index pins
`framework_bundle_sha256`, references `../../framework/bundle.json` for the initial
bundle or the exact immutable version under `framework/versions/`, and records
all `slot_parent_ids`; it does not serialize policy/prompt/Java-parent fields.
For explicit numeric `framework.coach_offspring_probability`, the candidate
index also records `metadata.framework_reproduction_route` as `coach` or
`traditional` for later offspring.
Framework evidence schema `eagle-framework-materialization-v1` records operation
`framework_slot_assembly`, materializer version, framework ID, exact-byte and
canonical bundle hashes, template/genome/source hashes, complete control genome,
and slot provenance. Successful compilation still promotes the only canonical
phenotype to `phenotype/CandidateAgent.java`.

Under `framework.evolution_mode: llm_coach`, initial selection artifacts live
under the candidate's `initialization/framework_coach/` directory; the stage
retains `input.json`, numbered `coach_request_attempt_NNN.json` and
`coach_response_attempt_NNN.json` files, `coach_call.json`, and either
`selection.json` or `failure.json`. Strategy
mutation retains its Commentator and Coach attempts under the candidate's
`mutation/strategy_reflection/` owner. The exact response schema is
`eagle-framework-selection-v1`; raw bytes precede parsing, and each attempt
records validation outcome and timing. A failed initial selection has
`failure_stage: initialization`; a failed Coach child retains its pre-Coach
complete `control_genome`, records `failure_stage: reflection`, and is not
silently replaced by random values. Local mode has no such LLM artifacts unless
`framework.gpt_initial_candidates` is positive.

For that local Gen-0 extension, each of the first N candidate initialization
owners reuses `initialization/framework_coach/` and retains GPT response content
before semantic parsing, request metadata, attempt timing, the exact
`framework_bundle_sha256`, complete `control_genome`, and validation result.
The response schema is still `eagle-framework-selection-v1`; no partial genome
is persisted as a successful candidate and an exhausted/invalid selection is a
failed initialization with no random/default fallback. Local Gen-0 remainder
and offspring have no GPT selection artifact. The resolved count is persisted
in resolved config/manifest and is checked during resume; a changed count is
incompatible even when the frozen bundle is unchanged.

When `framework.initial_genomes` is configured, the resolved config persists
the list and the manifest persists its canonical ordered-list hash and count. The
list must be a complete legal mapping for the same run-frozen bundle and is
mutually exclusive with `framework.gpt_initial_candidates`; its entries occupy
the first Gen-0 candidate prefix exactly as configured. Resume rejects any
change to the list, canonical hash, count, bundle hash, or mode. Because this
path is already validated configuration, it writes no GPT request artifact and
does not contact a provider; it is the portable handoff for reusing a GPT
selected genome value-for-value.

Each canonical generation snapshot references
`generation_NNNN_semantic_distances.jsonl`. The sidecar has one
`eagle-semantic-distance-pair-v1` row for every unordered survivor pair, with
candidate IDs, comparable/unavailable status, nullable normalized Hamming
distance, and a bounded unavailability reason. The generation metrics and
snapshot reference repeat only pair counts and minimum/mean/maximum comparable
distance. No comparable pairs yields null statistics, never fabricated zeros.

`candidate.json` is the only candidate-level index. It stores identity, generation, parents/component provenance, operator, status/failure, active-mode fitness, aggregate Game Performance, compact executable semantic summary, strategy metadata, compact mutation/AOS metadata, timing summary, and relative artifact references. Full canonical probe actions remain in the run-local cache rather than the index. Large data remains in its stage owner: Java source, LLM text, compiler output, match records, and telemetry are never embedded in the index.

For every bounded Java LLM decode, including both inherited initialization modes in
generation zero, every
attempt owns its actual post-truncation
request and hash, raw response, extracted/normalized source, validation,
compilation, and timing. `request_kind` distinguishes `initial_decode`,
`code_reflection_output`, `initial_decode_retry`, and `compile_repair`. Repair records also identify
`repair_of_attempt`, the previous source SHA-256, and a `repair_input.json`
containing only that previous attempt's structured diagnostics. The compact
`repair_ledger.json` links the chain without duplicating source or diagnostics.
Attempt payloads are written once; only the final outcome is updated. The
`generation/result.json` pointers identify selected and final attempts.
`phenotype/CandidateAgent.java` exists only after compilation success;
the candidate index's `failed_generation_source` references the representative
attempt's normalized source. A
`source_without_generation` failure points to `generation/failed_candidate.java`. `generation/result.json` records
`max_attempts`, nullable `selected_attempt`, `final_attempt`, canonical attempt
reference (null on exhaustion), representative selected/final-failure attempt
reference, and the projected request SHA-256. Attempt class workspaces are transient and
candidate-isolated; only promoted canonical classes remain for Integration and
matches. A partial persisted attempt is audit-only and a rerun refuses to
overwrite it; resume starts from the last atomic generation boundary rather than
continuing a half-decoded candidate. Zero-LLM source paths (`initial_java_seed` and self-play refresh) have no
attempts or `generation/attempts/` directory.

`extracted_candidate.java` is the normalized text extracted from the model's
complete-file response and therefore preserves model-authored fixed-region
drift for audit.
normalized_candidate.java` is the configured canonical
scaffold with only that extracted file's strategy region inserted. Structural
envelope and security checks run before this assembly, so normalization does not
turn a partial or prohibited response into a valid source. Validation, javac,
the promoted phenotype, source hashes used by matches, and compile-repair parent
source references all use
normalized_candidate.java`.

For default-mode generation-zero candidates, `genotype/policy_prompt.txt`
retains the configured seed policy and `generation/result.json` records
operation `initial_java_seed`, no attempts, and checked-in source provenance.
No Java LLM request/raw-response files are created. In inherited `configured_seeds` mode,
`genotype/inherited_java.java` retains the exact pre-generation no-op Java input
for each replicated seed candidate; each candidate then owns ordinary bounded
generation attempts and a separately generated phenotype. Later children use
the same file for the selected parent Java component, with `java_parent_id` in
candidate/lineage/crossover provenance. Full inherited Java is never embedded
in candidate or generation JSON.

For `llm_generated_policies`, the first candidate's policy comes from the
configured seed file and the remaining candidates own
`initialization/policy_generation/`. First-wave policy requests use the same
configured-seed snapshot with distinct task seeds. Policy transport is stateless;
only Java-generation request context is thread-local. Results and duplicate
retries are resolved in candidate order. Each attempt persists its exact rendered
request before transport (including the immutable MicroRTS gameplay contract),
raw response before parsing, semantic result, and UTC timing. Attempt results also
retain backend/model/endpoint identity and request/response hashes. The compact
result references `genotype/policy_prompt.txt` rather than duplicating the
accepted policy text. `candidate.json` identifies the policy as configured or
LLM-generated and references the initialization result. Failed or interrupted
attempts remain evidence even when generation zero is not committed. For a valid
first-wave response rejected as a population duplicate, the attempt `result.json`
may include `population_decision` with
`{status: rejected_duplicate, reason, duplicate_of_candidate_id}`. The attempt
keeps `status: success` and `selected: false`; its timing record and run-level LLM
request event also remain successful. The initialization result records the
ordered retry outcome and may fail after `initial_policy_max_attempts` is
exhausted, even when each response was valid but duplicated. Every accepted
policy then owns ordinary bounded Java-generation attempts; its
WorkerRush `genotype/inherited_java.java` is prompt context rather than the
phenotype.

Self-play persists its maintained pool at `archives/self_play_opponents.json`
with schema `eagle-opponent-pool-v1`. The archive records configured capacity,
protected opponent IDs, member references, and phenotype hashes; candidate
artifacts remain the Java-source owner. Pool tournaments are archived at
`archives/opponent_pool_tournaments/generation_NNNN/<entrant_id>/result.json`
with each match result. Pool state is checkpointed in the existing
`resume_archives` and restored before replay.

Each immutable context is written to
`generations/generation_<nnnn>_self_play_snapshot.json` using
`eagle-self-play-snapshot-v4`, member references, and a context hash. Generation
zero evaluates all ten built-in sources under the fixed slots: the protected
four use their actual case IDs, and the other six map to
`self_play_000`…`self_play_005`. Refresh contexts keep the protected case IDs
and use those six diagnostic slots for sampled pool members. Context rows record
`source_opponent_id`; built-ins have null `source_candidate_id` and
`source_generation`. Parent refresh sidecars continue to link source parents
to fresh replicas, Java hashes, old/new context hashes, and survivor status;
replicas reuse the phenotype and make no LLM attempts. Resume restores the pool
checkpoint before replay and validates the exact policy marker. Old
self-play resolved configs without `evaluation.self_play_pool_policy:
tournament-v1` are inspection-only and cannot resume under this contract.
Historical cohort artifacts and readers may remain for inspection but do not
drive active scheduling. See the [architecture spec](../eagle_architecture_spec.md#9-evolution-evaluation)
for admission, tournament, capacity, and context rules.

The v4 snapshot's `runtime_identity` hashes the actual configured MicroRTS
`src`/`bin`/`lib`, builtin opponent JARs, opponent adapters/support libraries,
and configured map file bytes. Snapshot loading verifies these hashes before
reusing cached fitness; changed runtime or map assets require a new run.
`evaluation/game_performance.json` persists `evaluation_configuration`,
`evaluation_context_id`, and `fitness_case_ids` alongside scores. Tournament
results retain a hash for the candidate defender's prepared/renamed runtime
class tree and, when available, builtin source and resolved-class hashes.

Normal evaluation does not call Function Capability or Strategy Alignment and
does not write their diagnostic files or timing. The standalone helper modules
remain available to explicitly invoked tooling.

Prompt Reflection evidence is stored under `mutation/prompt_reflection/`. It
retains the exact alignment-review request/raw response, the separately bounded
prompt-rewrite requests/raw responses, structured reusable-rule delta, attempts,
and errors. The Reviewer sees the policy and selected parent's editable Java
strategy region plus source-matching validation/compiler diagnostics, but no game
performance, opponent scores, W/D/L, match, trace, log, or aggregate-fitness
evidence. The Rewriter deterministically changes only
`genotype/code_generation_prompt.txt`.

Code Reflection evidence is stored under `mutation/code_reflection/`. It
retains `reflection_conclusion.json`, numbered request/raw attempt files, and
`representative_attempt_artifacts` pointers for Reflector and Revision calls, `parent_candidate.java`, `reflected_candidate.java`, hashes, attempt
timing, and terminal status. The parsed conclusion independently records strategy
fidelity and code correctness. The revision request contains the
exact parsed conclusion, the explicit interface/unit reference, and the
source-matching validation/compiler diagnostics supplied to the diagnosis; neither
Code Reflection stage receives gameplay-performance evidence. When every dimension
passes, revision status is
ot_required` and the parent Java is preserved. A
successful reflected source enters the normal generation attempt ledger as
`code_reflection_output` but causes no additional final Generator LLM request.
Between diagnosis and the child's own materialization step, its schema is
`eagle-code-reflection-v6` with `revision_status: pending`; materialization
updates the same artifact to its terminal status without discarding the original
diagnosis/evidence. `reflection_model` and `revision_model` separately identify
the permanently bound reflection and generation models.

Resume rebuilds a `Candidate` from `candidate.json` plus mode-specific active genotype files, optional inactive compatibility data, phenotype, evaluation, code-quality, and timing files. The loader has isolated
fallback reads for old prompt/phenotype paths, but ignores legacy
`previous_code` and phenotype-parent provenance. New writers never emit them.
`individual.json`, `candidate_result.json`, `evaluation/summary.json`, and
`evaluation/matches.json` are not written.

Generic successful LLM-call records use `eagle-llm-call-v2` metadata with canonical run-relative request/response references. The task-specific seed derived from the replicate root `random_seed` is recorded as `sampling_seed` and sent as the OpenAI-compatible request `seed`. Raw bytes are persisted before parsing; failures without durable references retain inline payloads. Mutation requests and responses live in numbered attempt artifacts; selected request/raw convenience aliases are not emitted. Loader fallbacks remain limited to the documented legacy prompt and phenotype paths.

The standalone seed-restart diagnostic writes a versioned stability matrix
outside the canonical run tree: each `seed_<n>/stability_report.json` owns its
raw responses and hashes, while `stability_matrix.json` records cross-seed
comparison and the server restart lifecycle.

Strategy Reflection selection metadata uses `strategy-reflection-match-selection-v3`.
It records `selection_rule` and `sampling_priority`, both set to
`lowest_performance_then_match_id`, `requested_sample_size: 1`, and
`actual_sample_size` of zero or one. The selected parent is resolved by lineage `strategy_parent_id`.
Legacy `sample_count` configuration remains readable but does not change the
requested count; retained `random_provenance` is audit metadata and does not
break equal-score ties. Missing/non-finite performance uses outcome score loss
`-100`, draw `0`, win `100`; failed matches are excluded.

Raw LLM output is persisted before parsing. Mutation retains reflection/rewrite
request, raw response, UTC-bounded attempts, status, and failure evidence even
when later generation fails. Strategy Coach parsed output preserves the model's
parent-policy echo, while validated `coach_result.json` takes the parent policy
from the authoritative input artifact. Bounded Rewrite attempts retain their request/raw files; compact metadata points
to the representative attempt. A retry request includes the prior deterministic
validation error; raw invalid output is never rewritten in place.
Coach and strategy-contract-rewriter responses use rule-per-line JSONL. Each
complete matching rule record is validated independently; accepted rules retain
physical-line order, while non-JSON lines and whole invalid rule records are
discarded. Partial extraction succeeds when at least one legal rule remains;
zero accepted rules follows the bounded retry/failure path. The exact
unfiltered response remains in the numbered attempt artifact. Successful roles
also write `coach_strategy_extraction.json` or
`strategy_contract_rewriter_extraction.json` with schema
`eagle-strategy-rule-extraction-v1`, accepted line numbers, discarded line
reasons, counts, mode, and raw/extracted/canonical hashes. Parsed output stores
the assembled policy as a serialized DSL string for compatibility, and the
candidate stores its canonical form. Legacy whole-policy responses remain
all-or-nothing.
Mutation-role run timing references the candidate-owned evidence without
duplicating its prompt/response under `llm_logs/`. Adaptively credited offspring
retain `aos/reward.json`; its
`comparison_parent_id` resolves the evaluated mutation-evidence parent through
component provenance. Head-to-head match evidence remains below
`aos/head_to_head/`.

In default mode Prompt Reflection metadata records `reviewed_phenotype_artifact`
as a run-relative reference to the evaluated source candidate's canonical Java
phenotype. In inherited mode it instead records `java_parent_id`,
`reviewed_java_input: inherited_java`, and the child's canonical
`reviewed_inherited_java_artifact`; that source is also the explicit Java input
to the Generator. The persisted Prompt Reviewer request contains only that source's
editable strategy region plus the immutable API guide, never fixed scaffold
source. The Prompt Rewriter raw response is a `remove_rule_ids`/`add_rules` delta;
its `rewritten_prompt` field is the deterministic canonical rule rendering that
becomes `genotype/code_generation_prompt.txt`. Neither path restores an
implicit `previous_code` field.

Standalone reflection inspections live below `runs/reflection_inspections/`
and are not `eagle-run-v2` search runs. They run Strategy, Prompt, and Code
independently from one fixed subject and retain matching input/output hashes,
requests, responses, mutation artifacts, and field-level diffs.

## Match ownership

Each normal or head-to-head match has one canonical `result.json`. Distinct specialized evidence remains separate:

```text
matches/<match_id>/
├── result.json
├── raw_result.json
├── match_metadata.json
├── match_trace.jsonl.gz
├── match_trace_integrity.json
├── telemetry.json.gz
├── performance_breakdown.json
├── stdout.txt                         # present only when nonempty
└── stderr.txt                         # present only when nonempty
```

Every normal-evaluation `result.json` and `match_metadata.json` records a
non-null canonical `opponent_id`. The 180 match directories must reconstruct
exactly the ten configured case IDs with 18 matches per opponent, without
mapping Java class names back to fitness cases. Each `result.json` `max_cycles`
and `match_metadata.json` `evaluation_configuration.tick_limit` must equal the
resolved cap of the associated map. Final-test summary map entries likewise
retain `tick_limit` beside map ID and path.

Matches use one buffered, versioned round-state stream per match. Python reads
it once for scoring telemetry and the canonical compressed trace, then removes
the temporary input. Real matches require a compiled MicroRTS build with the
stream writer. `result.json` stores match timing.
Empty stdout/stderr files are absent and have null references. `raw_result.json`
is the unnormalized Java-runner payload and therefore is not a duplicate.
New writers do not emit `match_result.json`.

Mock matches synthesize the initial and final snapshots in memory and use the
same compact artifact writer. Historical match results may still refer to XML
replays and individual round-state logs.

Match records use `round_index` for repeated games. `result.json` and trace
metadata always record the stable positive `match_seed` passed to MicroRTS as
`-Deagle.match.seed`; the seed derives from the EA root seed and match identity.
Resolved configuration omits the obsolete `match_seeds` list and
`deterministic_mode` switch. Generation snapshots include `stagnation_count`
and `resume_archives` (exact text or null for the strategy, error-memory, and
self-play-opponent archives) so resumes preserve stopping and selection context.
Uncommitted generation artifacts and associated LLM logs move to
`archives/interrupted_work/attempt_<nnnn>` before replay; archived log references
point to that preserved evidence. Unfinished opponent-pool tournament generation
directories are also preserved under the interrupted attempt before replay; the
authoritative pool rollback continues to use the existing checkpoint mechanism.
Timing events retain the chronological history.

## Failure and timing rules

Generation, validation, compilation, integration, runtime evaluation, and LLM-backend failures retain their stage evidence and canonical failure classification. A failed stage blocks downstream work without inventing success records. Runtime partial batches retain completed match evidence. All timings use UTC timestamps and non-negative monotonic durations; retries retain per-attempt records.

## Supported schema

Writers, resume, and `eagle.analysis.loader` support only `eagle-run-v2`.
Unknown and historical manifests fail explicitly. The run-local `config.yaml`
is the authoritative model and experiment definition.

## Experiment batch index

When the experiment target is a config directory, the launcher writes
`<config-directory>/experiment.yaml` with
`schema_version: eagle-experiment-index-v1`
and a `runs` mapping from each exact config filename to an ordered list of
absolute run-directory strings. List position is the zero-based replicate
index:

```yaml
schema_version: eagle-experiment-index-v1
runs:
  config.yaml:
    - /absolute/path/run-1
    - /absolute/path/run-2
```
The index is updated atomically as each run is created and is neither a run-root
artifact nor an experiment config. Config discovery excludes it. A pre-existing
`experiment-v2` config named `experiment.yaml` remains a config and is never
overwritten, so that directory cannot also hold the generated index.

For compatibility, legacy plain mappings from filenames to absolute paths are
read as one-item lists and upgraded atomically the next time a run is recorded.
A run directory's canonical `config.yaml` is written before its path is recorded
in the index. Folder resume validates each run's effective seed against its
scheduled slot. It recovers indexed incomplete runs before creating missing
replicate slots. A fresh launch starts a fresh index. If a slot has no
generation-zero evidence, its run path is replaced while prior evidence remains
on disk.
An indexed slot is lifecycle-complete when its run manifest is `complete` and,
for a non-mock invocation that does not use `--skip-final-test`, a canonical
`final_test/final_test_summary.json` exists and has the current
`eagle-final-test-v3` schema. The summary records the requested and selected
generation, including whether an older-generation fallback was used, and the
configured game count per side per map and opponent (`games_per_side_per_map`). It
records contained upstream-opponent
faults separately; a recovered containment is an explicit neutral draw rather
than a candidate win. Incomplete indexed entries are
resumed before unindexed configs; completed entries are skipped. Index paths
written by new batches and accepted by folder resume are absolute.

Fixed cross-generation evaluation writes derived analysis to `fixed_evaluation/` for the standalone entry point, or `final_test/cross_generation/` when invoked through the final-test flow (or to an explicit `--output-dir`). Its frozen `protocol.json` records the root seed and seed scheme, roster, map hashes and tick caps, scoring, and runtime opponent source identities. Representative mode stores one `generation_<nnnn>/`; `--all-candidates` stores one `generation_<nnnn>/<candidate_id>/` for every runnable individual. Each evaluated directory has `compilation.json`, Integration and match evidence, and normal final-test JSON/CSV/Markdown outputs; the shared final-test evaluator also retains `compilation.json` for ordinary final tests. Combined files are `fixed_evaluation_summary.json`, `fixed_evaluation_results.csv`, and `fixed_evaluation_results.md`. Partial progress and failed-match evidence are retained. Asset/source drift leaves `fixed_evaluation_valid: false` in the affected generation's raw summary and excludes that matrix from comparison rows. An explicit output directory must be new or empty; reruns require another directory to preserve prior evidence. These outputs do not alter search artifacts; ordinary `final_test/final_test_summary.json` remains the single-candidate result.


## Deterministic Java materialization artifacts

Deterministic candidates retain canonical `phenotype/CandidateAgent.java` as the
phenotype. The generation directory additionally owns
`generation/compiler_evidence.json` (`eagle-dsl-materialization-v1`),

`generation/normalized_policy.json`, `generation/compiled_candidate.java`, and `generation/scaffold.java`. Evidence records
`operation: deterministic_dsl_compile`, `materialization_mode`, compiler
version, normalized policy, policy/scaffold/source hashes, diagnostics, empty
`llm_attempts`, and compiler timing. `generation/result.json` carries the same
mode/version/hash identity. Deterministic candidates use
`candidate_schema_version: eagle-candidate-v7`; its `generation/result.json`
uses `artifact_schema_version: phase4-v7`. Shared validation, compilation,
integration, and evaluation stage schemas retain their existing versions.
LLM mode retains `eagle-candidate-v6` and `phase4-v6`.

Candidate snapshots identify `active_genotype_components`; this is exactly
`["strategy_prompt"]` in deterministic mode. Stored `generation_prompt` or
inherited Java is inactive compatibility data and does not determine source.
Resume rejects mode/protocol mismatch and unsupported compiler versions before
replay; an absent field in an old config means `llm`.

## Weakest Matchup Repair

`generations/generation_<nnnn>_weakest_matchup_repair/evidence.json` records the
derived tie-break seed, exact win and completed-match counts by opponent slot,
the target and tied slots, and the selected survivors' target-opponent evidence.
`attempts/attempt_<nnn>/` retains `request.txt`, any available `response_raw.txt`,
and `result.json` with model, route, sampling seed, validation status, error,
and timing. The generation sidecar's `result.json` records the proposed
candidate, target Game Performance seat and incumbent, actual replacement, and
evaluation failure details where applicable. The main generation checkpoint
contains the final survivors. A WMR candidate uses the ordinary candidate
artifacts and operator `weakest_matchup_repair`. Resume archives sidecars beyond
the last committed generation with other interrupted generation artifacts.

`framework_weakest_matchup_repair_variant` in the run manifest identifies the
proposal prompt variant. Older manifests imply `full`. WMR-Lite records the same
decision evidence on disk. Its `request.txt` contains the target's natural-language
strategy and the compact table of the survivors' slots and target scores.

## Framework bootstrap

Inline bootstrap stores these artifacts under `<run_dir>/framework/`; the standalone command uses its selected output directory. They are run preparation evidence and do not live inside a candidate:

```text
<bootstrap-output>/
├── prompt.txt
├── bundle.json
├── CandidateAgent.template.java
├── slot_generation_prompt.txt
├── report.json
├── bootstrap.json
└── attempts/attempt_NNN/
    ├── request.json
    ├── response_raw.json
    └── result.json
```

`bootstrap.json` records the selected `groq`, `mistral`, `gpt`, `codex`, or
`local` backend. For `codex`, root `bootstrap.json` records whether Codex or GPT
fallback supplied the canonical `bundle.json`; detailed evidence lives under
`codex_primary/` and, only when needed, `gpt_fallback/`. Codex evidence includes
credential-free command metadata, the exact response schema, stdout, stderr,
last-message bytes, and the validation result. `response_raw.json` is flushed before provider-envelope or generated-content
parsing, including failed responses. Attempt schema
`eagle-groq-framework-attempt-v1` records status/retryability, redacted error,
provider/model/endpoint/HTTP status, UTC boundaries, duration, and exact request
and response hashes, including the provider `finish_reason`. `length` is
accepted only for the local backend after the complete response passes local
bundle validation; Groq still requires `stop`. `eagle-groq-framework-bootstrap-v1` records the selected
attempt, total duration, attempt summaries, and the SHA-256 of the exact
published `bundle.json` bytes.

`framework.bootstrap_max_attempts` controls the total number of HTTP generator
attempts. The tracked shared-bootstrap experiment sets it to `3`; it does not
mean one initial call followed by three additional retries.

The OpenAI-compatible request uses user content in `messages` and
`response_format` JSON Schema named `eagle_framework` with `strict: false`. The normalized bundle, extracted template,
slot-generation prompt, and report are separate convenience views;
`bundle.json` is the sole experiment input.
Local bootstrap requests additionally set
`chat_template_kwargs.enable_thinking: false` so the framework JSON is emitted
in `message.content` instead of consuming the output budget in
`reasoning_content`.
Each `request.json` records the actual response mode for that attempt. A
provider `json_validate_failed` response is retained as a failed attempt before
the bounded retry switches to JSON Object Mode; the same local bundle parser
and validator remain authoritative for the fallback response.

The API key is never an artifact. Groq reads only `GROQ_API_KEY`; Mistral reads
only `api_key/mistral`; direct or fallback GPT reads only `api_key/gpt`. Codex
success never reads the GPT key. The selected key is sent in the HTTP Bearer
authorization header, excluded from request JSON/config, and redacted from
stored errors. A bootstrap target must be new or empty so previous evidence is
never overwritten. See [framework slots](../architecture/framework_slots.md) for
the exact structured schema and retry boundary.
