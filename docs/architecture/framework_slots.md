# Framework bootstrap and finite-slot evolution

## All-ten direct-GPT initialization (2026-11-05)

With `evolution_mode: local`, `gpt_initial_candidates: 10` and population 10,
direct GPT chooses every initial complete genome. The population receives the
ten distinct authored profiles, including WorkerRush at index 0; each request
contains the corresponding description. `framework.model` chooses the GPT
model, with the API key loaded from `api_key/gpt`. Later variation stays local.
The authored profile count and uniqueness checks also apply to this path.
Distinct descriptions need not produce different genomes or behavior.

## Description-guided 1+9 initialization (2026-11-04)

`framework.initial_strategy_mode: llm_plus_authored` opts a new framework-slot
run into exactly ten initial descriptions. The configured experiment LLM first
writes one new nonempty description for index 0, distinct from the nine authored
profiles at indices 1–9 (`framework_initial_strategies.txt` entries 2–10).
WorkerRush is replaced only in this opt-in mode. A separate batch Coach stage
then selects every individual's complete legal genome following its description.
Generation and slot filling each have bounded attempts, preserve raw responses
before validation, and fail initialization on exhaustion without fallback.

The setting requires population 10 and rejects `gpt_initial_candidates` and
`initial_genomes`. Its default `authored` preserves existing mode-specific
initialization, including historical local sampling. The effective mode is
persisted and resume-fenced; missing legacy values mean `authored`.
Even with `evolution_mode: local`, the opt-in needs the experiment LLM at Gen 0;
all later local offspring retain the existing crossover/mutation path and inherit
parent A's description. Initial/offspring Coach prompts include descriptions
when present. `control_genome` remains the only active genotype; description
uniqueness does not guarantee distinct genomes or executable behavior.
Mock mode uses a deterministic new description plus the nine authored profiles
and sampled genomes, with no provider calls.

`java_materialization_mode: framework_slots` uses a configurable fresh-run
bootstrap when no external bundle is configured, then evolves only typed slot
values. Startup
validates the generated framework, writes it under the run-owned `framework/`
directory, and freezes its exact bytes and hash before search. Opt-in framework
reflection can activate additional immutable versions at refresh boundaries.
API bootstrap is
outside the evolutionary loop; bounded retries belong to startup bootstrap.
This document is the canonical owner of the framework-bundle, slot-domain, and
bootstrap boundary. The shared downstream Java and MicroRTS stages remain owned
by [Java generation](java_generation.md) and the
[evaluation pipeline](../evaluation/evaluation_pipeline.md).

## Evolution policy

Local evolution can combine the Gen-0 GPT and Qwen selection counts. Each fresh
run sends the first `gpt_initial_candidates` strategy descriptions to the
authenticated OpenAI API and the next `qwen_initial_candidates` descriptions to
the configured Qwen endpoint. Their total may not exceed the population. Any
remaining initial genomes use seeded sampling, and later generations use local
crossover and slot mutation. The 1114 mixed treatment uses 1 GPT and 9 Qwen.

`framework.evolution_mode` selects how complete `control_genome` values are
chosen. It defaults to `local`, preserving seeded local sampling, per-slot
crossover, and at-most-one-slot mutation. The opt-in `llm_coach` mode keeps the
same bundle schema, exact-byte run freeze, active genotype, renderer, and
materializer/protocol version (`eagle-framework-slots-v1`). The resolved mode is
part of run identity; resume rejects a mode mismatch.

The local policy also supports a bounded direct-GPT Gen-0 initialization extension:
`framework.gpt_initial_candidates` defaults to `0`. When it is a positive
integer, it is allowed only with `java_materialization_mode: framework_slots`
and `framework.evolution_mode: local`; direct GPT reads `api_key/gpt`, uses
`framework.model`, and selects exactly the first N complete generation-zero
genomes. Each response must satisfy the strict
`eagle-framework-selection-v1` schema and the exact SHA-256 of the frozen
`framework/bundle.json`. The remaining generation-zero candidates use seeded
local sampling, and every offspring uses the unchanged local crossover and
single-slot mutation path. This is a one-time initialization treatment, not
`llm_coach`, and it does not call GPT after Gen 0. The resolved count is part of
run identity; resume rejects a changed value, and credentials never enter
config or artifacts.

The same local policy also accepts an optional `framework.initial_genomes`
list of complete `control_genome` mappings. It is valid only with
`java_materialization_mode: framework_slots` and `framework.evolution_mode:
local`, and is mutually exclusive with `framework.gpt_initial_candidates`.
The list is an exact prefix: its N entries occupy the first N Gen-0 slots in
order, while the remaining slots use seeded local sampling and all offspring
use local variation. Each mapping must contain every frozen bundle slot exactly
once and use only declared domain values. The resolved config stores the list;
its canonical hash and count are stored in the manifest and resume-fenced. This permits
the GPT result from treatment 1 to be copied into treatment 3 and reused
value-for-value on another computer without another GPT request.

`option_reflection` is the periodic, population-wide Coach policy with a frozen
framework. It requires self-play and uses the same G6/G11/G16/... refresh
barriers and generation-zero authored strategy descriptions as `reflection`,
but the initial bundle bytes, hash, Java template, slot IDs, domains, expression
choices, report, and architecture never change. At each boundary Qwen first
revises every survivor's `strategy_description`, then selects one complete legal
`control_genome` per source individual against the same bundle hash. The
transition is transactional and compilation-gated; four exhausted attempts
retain the old descriptions/genomes and ordinary context refresh proceeds.
Local offspring between boundaries continue to use seeded per-slot crossover
and at-most-one-slot mutation. This mode never creates `framework/versions/`.

`reflection` is a separate opt-in policy requiring self-play. Initial framework
design uses the configured bootstrap backend/model (the new experiment uses
the OpenAI API with `gpt-6.1-sol`); local Qwen subsequently reflects on the complete
active framework and every survivor from the immediately completed generation,
including each candidate's complete `control_genome` slot list and fitness.
Generation zero starts from ten distinct natural-language strategy descriptions,
including one faithful to the vendored WorkerRush implementation. These
descriptions are authored inputs; one Coach stage fills complete slot genomes
from each description and the initial framework. Each individual preserves its
`strategy_description`. Local crossover/mutation inherit parent A's description;
they make no LLM request and do not claim that inherited prose describes every
subsequent slot-level variation exactly.
Distinctness applies only to initialization. Later revisions and survivor
populations may converge; selection has no description-uniqueness constraint.
The ten profiles are registered in `prompts/framework_initial_strategies.txt`
and loaded by `FRAMEWORK_INITIAL_STRATEGIES` in initialization. Malformed
production initial filling gets at most four calls, then fails initialization;
it does not silently substitute random or default genomes.
`coach_offspring_probability` is rejected in this policy.

Reflection occurs with opponent-snapshot refresh after completed evolutionary
intervals. For interval 5, G1 performs only the ordinary initial opponent
refresh; G6/G11/G16 reflect on G5/G10/G15 before constructing the next generation.
No extra reflection runs after the terminal generation. Qwen may change the
whole Java framework, add/remove slots, change slot domains/choices, and revise
the architecture, while preserving the strict finite-slot bundle schema and
CandidateAgent safety/interface contracts.

Each proposed bundle is schema-validated and checked through Java validation and
compilation with defaults, independent expression choices/numeric endpoints,
and every Coach-selected transition genome before activation. These probes do not exhaust
the Cartesian product of slot values. An initial
reflection call may be followed by at most three diagnostic-guided repair calls.
Exhaustion retains the preceding active bundle and normal evolution continues.
An accepted bundle is stored at `framework/versions/<sha256>/bundle.json`;
the initial `framework/bundle.json` and resolved root config remain immutable.
Completed generation snapshots identify the active version; interrupted work
cannot activate a version merely by leaving its files on disk.

For every proposed new framework, a separate batch Qwen strategy revision first
reflects on performance and returns a complete source-ID-to-description mapping.
Its descriptions must be nonempty, with complete source-ID coverage; later
descriptions may coincide. A following, separate Coach
stage receives the old/new framework descriptions, the revised strategy
descriptions, and every preceding individual's complete slots and fitness. It
selects a complete new `control_genome` following each revised description,
including all new slots. The response must pin the new exact-byte
bundle hash, cover exactly every source ID, and satisfy every new slot domain.
There is no automatic retention/default migration. Coach parsing, selection,
description revision, or compilation failure rejects the whole proposal and sends diagnostics through
the same outer framework repair budget; there is no nested Coach retry loop.
Exhaustion keeps the old framework, descriptions, and population together.

At activation, fresh parent replicas use those Coach-selected genomes and are
rendered and reevaluated against the refreshed opponents before mating and
survivor selection. Source candidates, their fitness, and their bundle references
remain unchanged. Resume restores the version referenced by the last completed
generation and validates its exact-byte hash.
A successful revision/fill transition can update descriptions and genomes even
when the proposed framework is unchanged.
Mock mode retains sampled initial genomes with the distinct authored
descriptions, skips boundary reflection, and performs no external request.

In `llm_coach`, optional `framework.coach_offspring_probability` selects the
Coach offspring route before crossover. `null` (the default) preserves legacy
Coach behavior for existing configurations; a numeric value from `0.0` through
`1.0` routes that fraction of offspring to Coach. This choice is independent of
`mutation_rate`; selection is stochastic per offspring, not an exact
per-generation quota, and uses an independent seeded RNG. A Coach-routed child
copies parent A's genome and asks Coach for a complete genome, without
crossover or parent B. A traditionally routed child uses the configured
`crossover_rate` and existing donor-selection behavior, followed by the local
single-slot mutation at `mutation_rate`. These are
exclusive offspring routes, not a Coach-versus-local-mutation choice. At `0.0`
all offspring use the traditional route; at `1.0` all use Coach. Generation-zero
genomes remain Coach-selected in `llm_coach` regardless of this setting. The
resolved probability is resume-fenced; older manifests without the field mean
`null`, and changing it requires a new run.

Without `framework.bundle_path`, fresh startup requires `framework.design_brief`
and optionally accepts `framework.model` (default `openai/gpt-oss-120b`).
`framework.bootstrap_backend` selects `groq` (the default API path), `mistral`
(the Mistral API path), `gpt` (the direct OpenAI API path), `codex` (one Codex
CLI attempt followed by GPT API fallback only on failure), or `local` (the
configured local llama-server, without an API key). The standalone
`python -m eagle framework` command remains available to prepare an external
bundle for reuse. `framework.bootstrap_scope` defaults to `run`. Setting it to
`experiment` makes the first scheduled seed the only inline-bootstrap owner;
later seeds copy those exact bytes into their own run-owned bundle before they
diverge. `framework.bootstrap_max_attempts` is the total bounded HTTP-generator
attempt count, not an initial request plus that many retries. The bootstrap
requests at least 24
nonconstant slots, including at least six `expression_choice` slots with at least
four distinct choices each, covering economy, production, targeting, combat,
conditions, and priorities. These are requested design targets, not a guarantee
of strategic diversity. Bundle bytes, template, slot IDs, domains, and expressions
are frozen within each version; `local` and `llm_coach` retain one version for
the entire run.
With `llm_coach`, the configured experiment model selects one complete initial
genome for each generation-zero population slot. Under legacy
`coach_offspring_probability: null` behavior, an assigned Strategy mutation
proposes one complete replacement genome after crossover. With an explicit
numeric probability, Coach is a separate offspring operator selected before
crossover; it copies parent A and has no parent-B donor. Both Coach paths reuse
the existing evidence protocol: select exactly the evaluated mutation-context
parent's (parent A's) one worst completed match, have Match Commentator
diagnose that match, then give the Coach that diagnosis and the parent's
all-match summary.
The Coach returns only the complete fixed-shape object below; it cannot
edit the Java template, bundle, slot schema, prompts, or arbitrary Java:

```json
{
  "schema_version": "eagle-framework-selection-v1",
  "framework_bundle_sha256": "<exact-byte frozen hash>",
  "control_genome": {
    "<every exact bundle slot_id>": "<one legal value for that slot>"
  }
}
```

The genome must contain every bundle slot exactly once. Numeric values must be
on their declared lattice; expression values must be declared `choice_id`
strings. Unknown or missing slot IDs, extra response keys, arbitrary Java,
prompt text, and values outside a slot's domain fail validation. Raw response
bytes are persisted before parsing, and every bounded attempt has request,
response, result, and timing evidence. Initial selection is candidate-owned under
`initialization/framework_coach/`; failed selection retains the sampled genome
and marks the candidate failed at `initialization`. Failed Strategy mutation
preserves the child's complete pre-Coach genome and lineage, then marks it failed
at `reflection`; it never substitutes a random genome or partially applies a
response. `slot_parent_ids` continues to describe the pre-mutation genotype's
slot sources, while Coach metadata and its result artifacts record the complete
selected genome, changed slot IDs, and evidence parent.

`llm_coach` makes no candidate-time Java-generation, Code Reflection, source
repair, or compile-repair request. Its only candidate-time LLM work is initial
genome selection and the existing Commentator/Coach Strategy path. Rendering
and Java validation remain local and deterministic.

The direct-GPT Gen-0 extension uses the same complete finite-genome shape but
only for the configured first N local-initialization slots. Selection evidence
is candidate-owned and retains response content, request metadata, attempt
timing, exact bundle hash, complete genome, and validation outcome. Invalid or
exhausted GPT selection fails initialization; it never falls back to a random
or default genome. The local remainder and all later offspring do not create
GPT evidence. Such a treatment may set `generations: 0` to stop immediately
after the fully evaluated generation-zero checkpoint; other experiment modes
still require at least one evolutionary generation.

Configured `framework.initial_genomes` uses no provider and therefore creates
no GPT-selection evidence. Its validated mappings are recorded as the frozen
Gen-0 prefix identity; malformed, incomplete, out-of-domain, or
hash-inconsistent entries fail configuration/initialization rather than
falling back to sampling.


## Minimal use

Put the design brief and bootstrap model in the experiment config. The model is
optional and defaults to `openai/gpt-oss-120b` for the default Groq backend.
Select `gpt` and `gpt-6.1-sol` for the direct OpenAI bootstrap path:

```yaml
java_materialization_mode: framework_slots
reflection_operator_mode: static
framework:
  bootstrap_backend: gpt  # direct API; codex, groq, mistral, and local are also supported
  design_brief: "Design a complete CandidateAgent framework with a rich finite control surface."
  model: gpt-6.1-sol
  evolution_mode: reflection
```

For `groq`, set `GROQ_API_KEY` in the environment. For `mistral`, EAGLE reads
the key from `api_key/mistral`; for direct `gpt`, it reads `api_key/gpt`. The
`codex` route uses the current Codex login first and reads `api_key/gpt` lazily
only if Codex cannot return a valid framework. For `local`,
the top-level experiment `model` profile supplies the independently running llama-server
and no API key is read. Provider keys are bootstrap-only. In `reflection` mode,
all later framework, strategy-description, and genome reflection calls use the
top-level local experiment model. Start
the ordinary experiment with
`python -m eagle experiment --config-dir configs/experiments/framework.yaml` or
`./experiment.sh configs/experiments/framework.yaml`. The top-level experiment
`model` still configures the experiment endpoint and local server launch settings. Omit `evolution_mode` for the
local EA. For mock/offline runs, provide an existing `framework.bundle_path`;
mock mode rejects an inline brief without that bundle. An explicit shared bundle
path also holds the framework constant across replicate seeds. The standalone
`python -m eagle framework` command remains available to prepare that bundle.

The repository includes a ready-to-run fixed-initialization example at
`configs/framework_coach_mock.yaml`. It uses the real checked-in
`configs/framework_bundles/fixed_worker_combat/bundle.json`, which contains a
complete compilable `CandidateAgent` scaffold and 27 finite controls across
economy, construction, production, army composition, attack timing, targeting,
rallying, fallback, and defense. The explicit `bundle_path` skips only fresh
framework bootstrap; `execution_mode: openai` and
`framework.evolution_mode: llm_coach` retain normal EA LLM calls through the
managed local primary plus the configured additional endpoint. Java compilation,
Integration, semantic probes, and MicroRTS scoring remain enabled.

## Gen-0 GPT slot ablation

The checked-in `configs/experiments/1030_gpt_framework_slot_ablation_seed8_10/`
folder compares three treatments against the same immutable
`configs/framework_bundles/gpt_finite_rule_market_v1/bundle.json`: one GPT
selected Gen-0 candidate only, pure local initialization/evolution, and one GPT
selected candidate plus local initialization/evolution. Treatments 2 and 3 use
seeds 8, 9, and 10 and run through generation 100. After each completed run,
one fixed-evaluation invocation can evaluate generations `20 30 40 50 75 100`;
this creates six benchmark checkpoints without six evolutionary runs. Treatment
1 is a Gen-0-only benchmark and requests generation `0`. To make treatment 3
independent of GPT availability, copy its validated first genome into
`framework.initial_genomes` and rerun with the same frozen bundle; the configured
prefix is deterministic and does not call GPT.

## Startup and evolution boundary

1. On a fresh run without `bundle_path`, startup requires `design_brief`, calls
   the backend selected by `framework.bootstrap_backend` (default `groq`) with `framework.model` (default
   `openai/gpt-oss-120b`), and writes bootstrap evidence under run-owned
   `framework/`. `GROQ_API_KEY` is read only for `groq`; `api_key/mistral` is
   read only for `mistral`; `api_key/gpt` is read only for `gpt`; the local
   backend reads no API key. Each fresh replicate designs a separate framework
   under the default `bootstrap_scope: run`. Under `bootstrap_scope: experiment`,
   seed 0 bootstraps once and every later seed receives a run-owned exact-byte
   copy with the same SHA-256. With `codex`, the primary process runs
   once in read-only, ephemeral mode with the checked-in response schema. A
   missing executable, timeout, nonzero exit, empty/malformed result, or local
   bundle-validation failure activates the existing bounded GPT API generator.
2. The Groq backend sends the checked-in `groq_framework_design` prompt to
   `https://api.groq.com/openai/v1/chat/completions` with Bearer authorization.
   The Mistral backend sends the same prompt to
   `https://api.mistral.ai/v1/chat/completions` with Bearer authorization and
   uses Mistral JSON Object Mode with `max_tokens`. The GPT backend sends it to
   `https://api.openai.com/v1/chat/completions` with the `eagle_framework` JSON
   Schema, `max_completion_tokens`, and `reasoning_effort: low`; it omits
   sampling temperature because GPT-6.1 Sol reasoning requests do not accept it.
   GPT bootstrap reserves 32,768 completion tokens independently of the local
   experiment model's smaller configured completion budget.
   The local backend sends the
   same prompt to the configured local
   `llama-server/v1/chat/completions` endpoint without authorization and starts
   with the framework JSON Schema plus `chat_template_kwargs.enable_thinking: false` so
   the Qwen reasoning channel does not consume the framework output budget. The
   first Groq request uses the `eagle_framework` JSON Schema. If Groq returns
   `json_validate_failed`, EAGLE retains that raw response and performs a
   bounded retry in JSON Object Mode; local bundle validation remains
   authoritative. Bootstrap also validates the generated Java envelope before
   publication: it must use `ai.generated.CandidateAgent extends
   AbstractionLayerAI`, both `CandidateAgent(UnitTypeTable)` and
   `CandidateAgent(UnitTypeTable, AStarPathFinding)` constructors, and the
   `getAction(int, GameState)`, `reset()`, and `clone()` lifecycle signatures.
   Invalid templates remain raw attempt evidence and consume the bounded retry
   budget; they are never frozen into a run. On failure, attempt artifacts and a
   failed manifest remain with the pending config. The failed run cannot resume
   until a valid frozen
   bundle exists; the unsuccessful replicate is not added to the folder-batch
   index, so a folder rerun can retry the missing slot.
3. EAGLE validates and normalizes one `eagle-framework-bundle-v1` bundle. The
   run-owned framework directory retains the exact prompt, request bodies, raw
   responses, timing, hashes, generated template, slot prompt, report, and
   manifest.
4. With an explicit `bundle_path`, config resolution validates that external
   file. Otherwise, startup generates the bundle in the run-owned directory.
   Both paths freeze exact bytes and hash before search. Resume reads only that
   frozen bundle, checks its version/hash, compares `design_brief`, bootstrap
   backend/model, bootstrap scope/attempt limit, and `evolution_mode`, and never
   repeats initial bootstrap.
   The frozen bundle plus resolved config and manifest is a resumable startup
   checkpoint before generation zero. If generation zero is absent, resume
   archives partial post-bootstrap work, including reflection initialization
   attempts, and replays initialization in the same run without a provider
   request.
   In `reflection`, the last completed generation additionally selects and
   validates its immutable active version.
5. In `local`, generation zero samples legal values and later seeded EA
   operators cross over values independently by slot and mutate at most one slot.
   In `llm_coach`, the experiment model selects complete initial genomes.
   Legacy `null` Coach behavior returns a complete genome for each assigned
   Strategy mutation; an explicit numeric setting selects the exclusive Coach
   offspring operator before crossover.
   In `option_reflection`, the generation-zero Coach follows the ten authored
   descriptions and later batch option reflections keep the root framework hash
   fixed while replacing only complete legal genomes at refresh boundaries.
6. Rendered Java follows the existing validation, one-attempt `javac`,
   Integration, semantic-probe, and evaluation pipeline. Fixed-roster evaluation
   remains ten opponents x three maps x three rounds x two sides (180 matches
   per successfully evaluated candidate).

The standalone bootstrap command remains a compatibility path for preparing a
bundle to use through `framework.bundle_path`. Both inline and external bundles
use the same frozen run artifact contract.
## Exact bundle schema

The top-level object has exactly these keys:

```json
{
  "schema_version": "eagle-framework-bundle-v1",
  "framework_id": "nonempty_stable_identifier",
  "java_template": "complete ai.generated.CandidateAgent source",
  "slots": [],
  "slot_generation_prompt": "nonempty prompt explaining how the finite slots were chosen",
  "report": {}
}
```

Each `slots` entry has exactly these keys:

```json
{
  "slot_id": "lower_snake_case",
  "kind": "integer | number | expression_choice",
  "marker": "{{EAGLE_SLOT:<slot_id>}}",
  "default": 0,
  "minimum": 0,
  "maximum": 10,
  "step": 1,
  "choices": [],
  "purpose": "nonempty explanation"
}
```

An `integer` or `number` slot has finite numeric `default`, `minimum`, `maximum`,
and positive `step`; its range is exactly divisible by `step`, its default lies
on that lattice, and `choices` is empty. An `expression_choice` has string
`default`, null `minimum`/`maximum`/`step`, and a nonempty finite `choices` list.
Each choice has exactly:

```json
{
  "choice_id": "lower_snake_case",
  "java_expression": "one complete predeclared Java expression",
  "description": "nonempty explanation"
}
```

Candidate genomes store the `choice_id`; deterministic materialization substitutes
the corresponding `java_expression`. Formula evolution therefore means choosing
among reviewed, bundle-frozen expressions. Candidates cannot synthesize arbitrary
Java, expression text, identifiers, statements, methods, or prompts.

`java_template` is a complete `ai.generated.CandidateAgent` extending
`AbstractionLayerAI`. Every slot marker is canonical, declared once, appears
exactly once in the template, and lies inside the single editable strategy
region. Undeclared, duplicate, malformed, or unresolved markers are invalid.

## Exact report and prompt contract

`report` has exactly these keys:

```json
{
  "architecture_summary": "nonempty string",
  "decision_flow": ["nonempty string"],
  "invariants": ["nonempty string"],
  "slot_rationale": {
    "<exact slot_id>": "nonempty string"
  },
  "assumptions": ["nonempty string"],
  "risks": ["nonempty string"]
}
```

`slot_rationale` is an object whose keys are exactly the declared slot IDs. The
other lists may be empty, but every item they contain is nonempty. The report is
audit evidence; it does not alter selection, rendering, or evaluation.

The checked-in bootstrap prompt is `prompts/groq_framework_design.txt`,
registered as `groq_framework_design` in `prompts/manifest.toml`. Its exact
rendering inputs are `design_brief`, `gameplay_contract`, and `action_api_guide`.
It instructs the model to return the exact bundle above and to place in
`slot_generation_prompt` the reusable instructions that guided the finite
control-surface design. The stored prompt is explanatory provenance only after
bootstrap: candidate generation, mutation, repair, and evaluation never execute
it.

## Candidate and local EA contract

The active genotype is exactly `control_genome`. It maps every declared slot ID
to one valid domain value and contains no unknown or missing key. Candidate
snapshots pin `framework_bundle_sha256`; lineage records `slot_parent_ids` for
every slot. Framework source, report, and prompt are immutable version input, not
candidate genes.

In `local`, generation-zero sampling and variation derive independent per-slot
RNG streams from the experiment seed and stable identities. `reflection` uses
Coach for description-guided generation-zero genomes and local seeded variation
afterwards. Uniform crossover
chooses each slot from one parent and retains exact slot provenance. Mutation
selects at most one mutable slot and chooses a different legal lattice point or
expression choice. Equal seed, bundle, parents, generation, and child index must
produce the same genome and source bytes regardless of mapping insertion order
or worker completion order. In `llm_coach`, initial selection and Strategy
mutation return complete validated genomes; their external model outputs are
recorded with exact bundle-hash and slot-domain validation evidence.

This mode requires:

- `candidate_java_mode: generated_phenotype`;
- `parent_evaluation_mode: reuse_cached`;
- `reflection_operator_mode: static`;
- evolution protocol and materializer version `eagle-framework-slots-v1`;
- active genotype metadata `['control_genome']`.

With `framework.evolution_mode: local`, the EA performs no candidate-time
provider or other LLM request by default. The mutually exclusive
`gpt_initial_candidates` prefix and `initial_strategy_mode: llm_plus_authored`
are bounded Gen-0 exceptions. Strategy Reflection, Prompt Reflection, Code
Reflection/source gating, Java Generation, and compile-guided repair are all
disabled. Under `llm_coach`, only initial genome selection and the
Commentator/Coach Strategy path make candidate-time requests; Prompt Reflection,
Code Reflection/source gating, Java Generation, source repair, and compile
repair remain disabled. `reflection` uses separate description-guided initial
slot filling and boundary strategy-revision/slot-filling stages, while mating
and mutation remain local. Whole-framework reflection uses its independent bounded
repair before version activation. A candidate render, validation, or compilation failure remains at
its actual stage with hashes and diagnostics; it never falls back to an LLM.
`option_reflection` uses the same description-guided initialization and boundary
two-stage population reflection, but both prompts and response schemas pin the
original bundle and permit only legal `control_genome` values. Its bounded
transition attempts are stored below `framework/option_reflections/`; it never
publishes a framework version.

## Bootstrap artifacts and security

Standalone and direct-provider inline bootstraps use this layout under the
run-owned `framework/` directory:

```text
<output>/
|-- prompt.txt
|-- bundle.json
|-- CandidateAgent.template.java
|-- slot_generation_prompt.txt
|-- report.json
|-- bootstrap.json
`-- attempts/
    `-- attempt_NNN/
        |-- request.json
        |-- response_raw.json
        `-- result.json
```

`response_raw.json` is written before provider-envelope or generated JSON
parsing. Attempt records include UTC boundaries, monotonic duration, status,
retryability, HTTP status, model/endpoint, redacted error, and request/response
SHA-256. `bootstrap.json` identifies the selected attempt and exact published
bundle bytes. The command refuses a nonempty output directory. Flushed stdout
reports bootstrap start, each request attempt and its bounded outcome, final
bundle freeze, and the handoff into generation zero without printing credentials
or full prompts/responses.

The `codex` route instead publishes the canonical `framework/bundle.json` and
route-level `framework/bootstrap.json`, with process evidence under
`framework/codex_primary/`. If and only if Codex fails, the normal bounded HTTP
evidence is added under `framework/gpt_fallback/`. The route record identifies
the selected provider and retains both safe failure diagnostics when neither
transport succeeds.

Failed bootstrap attempts and manifest remain while config is pending; resume requires a usable frozen bundle. A usable frozen bundle is also the startup checkpoint when no generation snapshot exists; partial generation-zero work is archived under `archives/interrupted_work/startup_attempt_<nnnn>/` before deterministic replay. Each fresh replicate designs its own framework unless replicates share an explicit `bundle_path` or select experiment-scoped bootstrap. Folder resume recovers the first seed's frozen checkpoint before creating any missing later seed. Provider credentials remain outside config and artifacts. Credentials are never accepted in YAML or CLI arguments, embedded in request
bodies, or persisted in any artifact. Only the HTTP Bearer authorization header
receives the selected provider key; stored errors redact that value. Bundle content is
untrusted generated input until strict schema, Java-envelope, marker, normal
validation, `javac`, and Integration checks succeed.

During a run, candidate evidence must make the result reconstructible from the
candidate-pinned immutable bundle, `control_genome`, materializer version, and hashes. Partial
materialization evidence survives failure. Resume starts from either the frozen
pre-generation startup checkpoint or an atomic generation, reloads the relevant
active run-owned bundle, verifies its byte hash and version,
and rejects external bundle drift rather than silently adopting it.

## Weakest Matchup Repair

The `1122-wmr` treatment uses the same frozen framework, one direct GPT and nine
Qwen Gen-0 selections, and seeded local EA as its 1122 baseline. It sets
`framework.weakest_matchup_repair_interval: 5`. The interval is independent of
opponent refresh: WMR runs after G5, G10, and subsequent multiples, including a
terminal multiple. The G6/G11 opponent refresh and parent evaluation still run
at the start of those generations.

1. Complete ordinary parent-plus-offspring selection against the current immutable
   self-play snapshot. Use the ten selected survivors' complete opponent matrices.
2. For each snapshot opponent, divide the survivors' total wins by their total
   completed matches. Draws and losses count as matches. Resolve exact ties
   through a separate generation-specific seeded draw over the tied slot IDs.
3. Ask the configured experiment model (local Qwen in `1122-wmr`) to reflect on
   the target and propose one strategy description and complete legal slot genome
   pinned to the run's exact-byte bundle hash. Opponent evidence includes W/D/L,
   per-map results, and the identity pinned by the snapshot. Each survivor
   supplies its description, genome, and target-opponent result.
4. Materialize and evaluate the proposal against that same snapshot through the
   normal candidate pipeline. On success it takes the last score-ranked seat
   (eighth of ten) regardless of its own score. The two diversity seats retain
   their occupants. Exhausted proposal attempts or a failed evaluation retain
   the original ten. The committed generation contains the resulting ten.

With the MaxSolve survivor policy, the proposal can take the last seat filled
by Game Performance. Coverage selections stay in the generation. If every
seat was selected for coverage, the evaluated proposal is recorded with
`coverage_protected` and the selected population is committed.

Local reproduction continues through the ordinary EA operators in every
generation. The WMR candidate has its own identity and lists the survivors in
its evidence metadata. WMR does not assign inherited slot provenance. The
[artifact schema](../artifacts/artifact_schema.md#weakest-matchup-repair) defines
the audit record.

### WMR-Lite

Set `framework.weakest_matchup_repair_variant: lite` with a positive repair
interval to use the compact prompt. The [WMR-Lite experiment](../../configs/experiments/1122_wmr_lite_1gpt_9qwen_50x10_seed8_12.yaml)
pairs it with the original WMR setup. The prompt presents the target's
natural-language strategy and a table with each survivor's mean match score
against that target and its complete slot values. The table lists slot IDs once
in bundle order. Built-in opponents use short authored descriptions. Evolved
opponents use their recorded strategy description, falling back to the
descriptions of their selected categorical choices when needed.

Target selection, proposal validation, evaluation, and replacement follow the
WMR procedure above. The backend receives the legal response schema as structured
output metadata. Each Lite retry uses the same compact prompt with its own
sampling seed. The run manifest records the variant for resume and comparison.

The [lite-fast comparison](../../configs/experiments/lite-fast-interleaved/README.md)
uses interval `1` in both its DC and MaxSolve configs,
so they run WMR-Lite after survivor selection in every evolutionary generation.
After the repair, [convergence termination](evolutionary_flow.md#convergence-termination)
stops the search after five consecutive generations without a higher best
Game Performance.

## Downstream semantics

Framework slots change only genotype construction and deterministic Java
materialization. They do not change the Java security envelope, compiler or
Integration checks, fixed/self-play match scheduling, Game Performance,
opponent-wise lexicase, survivor selection, semantic diagnostics, failure
sentinels, final test, or match evidence ownership. The generated framework has
more architectural freedom than the fixed DSL compiler, but every evolved
degree of freedom remains finite, explicit, typed, and reconstructible.
