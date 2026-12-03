"""Experiment configuration for the generated-agent EAGLE pipeline."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from eagle.execution import LLM_WORKERS, MATCH_WORKERS
from eagle.llm import LLMEndpoint
from eagle.strategy_dsl import VERSION as STRATEGY_POLICY_FORMAT, normalize_strategy_dsl


from eagle.generation.agent_template import (
    DEFAULT_AGENT_TEMPLATE_PATH,
    DEFAULT_INITIAL_JAVA_SEED_PATH,
)
from eagle.generation.framework_slots import (
    load_framework_bundle,
    validate_framework_bundle,
    validate_genome,
)

from eagle.candidate import (
    DEFAULT_GENERATION_PROMPT,
    FRAMEWORK_SLOTS_MATERIALIZATION_VERSION,
)
from eagle.operators.adaptive import ReflectionOperatorMode, ReflectionOperatorSettings
from eagle.opponent_cases import LEXICASE_CASES, SELF_PLAY_CASES, OPPONENT_WEIGHTS, OPPONENT_WEIGHT_SUM
from eagle.prompts import DEFAULT_PROMPT_DIR, PromptTemplate


EVOLUTION_PROTOCOL = "eagle-dsl-pre-crossover-v1"
DSL_EVOLUTION_PROTOCOL = "eagle-dsl-compiler-v1"
FRAMEWORK_SLOTS_EVOLUTION_PROTOCOL = "eagle-framework-slots-v1"
FRAMEWORK_BUNDLE_VERSION = "eagle-framework-bundle-v1"
JAVA_COMPILER_VERSION = "eagle-dsl-java-v1"


DEFAULT_EVALUATION_MAPS = (
    "maps/8x8/basesWorkers8x8.xml",
    "maps/16x16/basesWorkers16x16.xml",
    "maps/24x24/basesWorkers24x24.xml",
)
DEFAULT_SEED_POLICY_PATH = Path(__file__).resolve().parents[1] / "seeds" / "blank_policy.txt"
DEFAULT_SEARCH_OPPONENTS = tuple((case, OPPONENT_WEIGHTS[case]) for case in LEXICASE_CASES)
DEFAULT_FINAL_TEST_GAMES_PER_SIDE = 5
FIXED_OPPONENT_WEIGHT_SUM = OPPONENT_WEIGHT_SUM
MU_PLUS_LAMBDA_SELECTION = "mu_plus_lambda"
LEXICASE_SELECTION = "lexicase"
GAME_PERFORMANCE_SEMANTIC_SELECTION = "game_performance_semantic_tiebreak"
WMR_LITE_COMPARISON_NAMES = frozenset({"wmr-lite-dc", "wmr-lite-maxsolve"})
LITE_FAST_COMPARISON_NAMES = frozenset({"lite-fast-dc", "lite-fast-maxsolve"})
FITNESS_TIE_TOLERANCE = 1.0
CANDIDATE_JAVA_MODES = ("generated_phenotype", "inherited_genotype")
INITIAL_POPULATION_MODES = ("configured_seeds", "llm_generated_policies")
PARENT_EVALUATION_MODES = ("reuse_cached", "regenerate_same_genotype")
EVALUATION_MODES = ("fixed_roster", "self_play")
DEFAULT_SEMANTIC_STATE_ROOT = Path(__file__).resolve().parents[1] / "data" / "semantic_states"
DEFAULT_SEMANTIC_REFERENCE_AGENTS = (
    "ai.abstraction.WorkerRush",
    "ai.abstraction.HeavyRush",
)
DEFAULT_SEMANTIC_PHASE_FRACTIONS = (0.10, 0.50, 0.90)

DEFAULT_UNIT_MATERIAL_VALUES = (
    ("Resource", 0.0),
    ("Base", 10.0),
    ("Barracks", 5.0),
    ("Worker", 1.0),
    ("Light", 2.0),
    ("Heavy", 4.0),
    ("Ranged", 2.0),
)


def validate_llm_server_port(port: int) -> None:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("LLM server port must be an integer between 1 and 65535.")


def normalize_llm_server_url(url: str) -> str:
    """Validate a connect-only address and return the base before the API's /v1."""
    error = "LLM server address must be a valid HTTP(S) base URL."
    if not isinstance(url, str):
        raise ValueError(error)
    value = url.strip()
    if any(char.isspace() or char in "\\?#" for char in value):
        raise ValueError(error)
    try:
        address = urlsplit(value)
        port = address.port
    except ValueError as exc:
        raise ValueError(error) from exc
    if address.scheme not in {"http", "https"} or not address.hostname or address.username is not None:
        raise ValueError(error)
    if port is not None:
        validate_llm_server_port(port)
    return address.geturl().rstrip("/").removesuffix("/v1").rstrip("/")


@dataclass(frozen=True)
class ModelConfig:
    """One functional LLM endpoint, optionally backed by an owned local runtime."""

    name: str = "unconfigured"
    path: Path | None = None
    llama_server: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8080
    context_size: int = 32768
    batch_size: int = 512
    startup_timeout_seconds: float = 180.0
    health_timeout_seconds: float = 5.0
    additional_endpoints: tuple[LLMEndpoint, ...] = ()
    base_url_override: str | None = field(default=None, kw_only=True)

    @property
    def base_url(self) -> str:
        if self.base_url_override is not None:
            return self.base_url_override
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    @property
    def manages_runtime(self) -> bool:
        """Return whether this profile supplies local server launch settings."""

        return self.path is not None or self.llama_server is not None

    def validate(self, *, require_files: bool = False) -> None:
        if not self.name.strip():
            raise ValueError("model.name is required.")
        if not self.host or any(character.isspace() for character in self.host):
            raise ValueError(f"model.host is invalid: {self.host!r}")
        if not 1 <= self.port <= 65535:
            raise ValueError("model.port must be between 1 and 65535.")
        for field_name in ("context_size", "batch_size"):
            if int(getattr(self, field_name)) <= 0:
                raise ValueError(f"model.{field_name} must be positive.")
        if self.startup_timeout_seconds <= 0 or self.health_timeout_seconds <= 0:
            raise ValueError("model startup and health timeouts must be positive.")
        if len(self.additional_endpoints) + 1 > LLM_WORKERS:
            raise ValueError(
                f"model supports at most {LLM_WORKERS} total LLM endpoints."
            )
        endpoint_urls = [
            self.base_url.rstrip("/"),
            *(endpoint.base_url.rstrip("/") for endpoint in self.additional_endpoints),
        ]
        if len(set(endpoint_urls)) != len(endpoint_urls):
            raise ValueError("model endpoint base URLs must be unique.")
        if (self.path is None) != (self.llama_server is None):
            raise ValueError(
                "model.path and model.llama_server must be configured together "
                "for an EAGLE-managed runtime, or both omitted for an already-running endpoint."
            )
        if require_files:
            if not self.manages_runtime:
                raise ValueError(
                    "An EAGLE-managed runtime requires model.path and model.llama_server."
                )
            if self.path is None or not self.path.is_file():
                raise ValueError(f"model.path does not exist or is not a file: {self.path}")
            if self.llama_server is None or not self.llama_server.is_file():
                raise ValueError(
                    "model.llama_server does not exist or is not a file: "
                    f"{self.llama_server}"
                )
            import os
            if not os.access(self.llama_server, os.X_OK):
                raise ValueError(f"model.llama_server is not executable: {self.llama_server}")

@dataclass(frozen=True)
class ExperimentConfig:
    seed_prompts: tuple[str, ...]
    seed_prompt_files: tuple[Path, ...] = ()
    initial_population_mode: str = "configured_seeds"
    initial_policy_generation_prompt: str = ""
    initial_policy_generation_prompt_file: Path = DEFAULT_PROMPT_DIR / "initial_policy_generation.txt"
    initial_policy_max_attempts: int = 3
    experiment_name: str = "eagle_experiment"
    model: ModelConfig = field(default_factory=ModelConfig)
    use_remote_llm: bool = False
    remote_model: ModelConfig | None = None
    generation_model: ModelConfig | None = None
    # Operational overrides supplied by the launcher, outside the saved config.
    llm_server_port: int | None = field(default=None, kw_only=True)
    llm_server_url: str | None = field(default=None, kw_only=True)
    runs: int = 1
    generations: int = 1
    population_size: int = 4
    mutation_max_attempts: int = 3
    generation_max_attempts: int = 1
    crossover_rate: float = 0.75
    mutation_rate: float = 0.85
    random_seed: int = 7
    # When configured, ``runs`` is repeated for each listed seed.  With no
    # explicit list, the legacy random_seed + replicate-index schedule stays
    # unchanged.
    random_seeds: tuple[int, ...] = ()
    algorithm: str = LEXICASE_SELECTION
    survivor_selection: str = MU_PLUS_LAMBDA_SELECTION
    execution_mode: str = "openai"
    resume_checkpoint_mode: str = field(default="auto", kw_only=True)
    llm_temperature: float = 0.2
    initial_policy_temperature: float = 0.8
    llm_max_tokens: int | None = None
    match_commentator_enabled: bool = True
    match_commentator_temperature: float = 0.2
    # Retain legacy config values; Strategy Reflection always selects one match.
    match_commentator_sample_count: int = 1
    microrts_dir: Path = Path("third_party/microrts")
    runs_dir: Path = Path("runs")
    agent_template_path: Path = DEFAULT_AGENT_TEMPLATE_PATH
    initial_java_seed_path: Path = DEFAULT_INITIAL_JAVA_SEED_PATH
    candidate_java_mode: str = "generated_phenotype"
    java_materialization_mode: str = "llm"
    java_compiler_version: str = JAVA_COMPILER_VERSION
    framework_bundle_path: Path | None = None
    framework_bundle_version: str | None = None
    framework_bundle_sha256: str | None = None
    framework_initial_strategy_mode: str = "authored"
    framework_evolution_mode: str = "local"
    framework_weakest_matchup_repair_interval: int = 0
    framework_weakest_matchup_repair_variant: str = "full"
    framework_coach_offspring_probability: float | None = None
    # A bounded prefix of generation zero can be selected by the direct GPT
    # API while all later framework-slot evolution remains seeded local EA.
    framework_gpt_initial_candidates: int = 0
    # A bounded prefix of generation zero can be selected by the configured
    # local model; framework-slot evolution remains seeded local EA afterward.
    framework_qwen_initial_candidates: int = 0
    # Explicit complete generation-zero genomes, represented as immutable
    # key/value pairs for frozen-config and resume comparisons.
    framework_initial_genomes: tuple[tuple[tuple[str, Any], ...], ...] = ()
    framework_bootstrap_backend: str = "groq"
    framework_bootstrap_scope: str = "run"
    framework_bootstrap_max_attempts: int = 3
    framework_design_brief: str | None = None
    framework_model: str = "openai/gpt-oss-120b"
    # ``reuse_cached`` is the canonical evolutionary protocol.  The alternate
    # value exists only for an explicitly labelled diagnostic treatment.
    parent_evaluation_mode: str = "reuse_cached"
    evaluation_mode: str = "fixed_roster"
    match_execution: str = "parallel"
    parallel_match_workers: int | None = None
    self_play_refresh_interval: int = 5
    self_play_opponent_library_capacity: int = 50
    self_play_pool_policy: str = "tournament-v1"
    self_play_survivor_policy: str = "diversity_control"
    fitness_tie_tolerance: float = FITNESS_TIE_TOLERANCE
    semantic_probes_enabled: bool = False
    semantic_state_root: Path = DEFAULT_SEMANTIC_STATE_ROOT
    semantic_reference_agents: tuple[str, str] = DEFAULT_SEMANTIC_REFERENCE_AGENTS
    semantic_probe_player_side: int = 0
    semantic_phase_fractions: tuple[float, float, float] = DEFAULT_SEMANTIC_PHASE_FRACTIONS
    semantic_probe_timeout_seconds: float = 120.0
    tick_limit: int = 100
    match_timeout_seconds: float = 120.0
    evaluation_maps: tuple[str, ...] = DEFAULT_EVALUATION_MAPS
    evaluation_map_tick_limits: tuple[int, ...] = ()
    rounds_per_map: int = 3
    swap_player_sides: bool = True
    final_test_games_per_side: int = DEFAULT_FINAL_TEST_GAMES_PER_SIDE
    evaluation_opponents: tuple[tuple[str, float], ...] = DEFAULT_SEARCH_OPPONENTS
    max_prompt_chars: int = 4000
    max_prompt_lines: int = 80
    generation_prompt: str = DEFAULT_GENERATION_PROMPT
    generation_prompt_file: Path = DEFAULT_PROMPT_DIR / "initial_generation.txt"
    mock_score_base: float = 10.0
    mock_score_step: float = 1.0
    result_win_score: float = 100.0
    result_draw_score: float = 0.0
    result_loss_score: float = -100.0
    material_scale: float = 10.0
    resource_scale: float = 10.0
    unit_material_values: tuple[tuple[str, float], ...] = DEFAULT_UNIT_MATERIAL_VALUES
    stagnation_generations: int = 10
    stagnation_mode: str = field(default="population", kw_only=True)
    reflection_operator_mode: ReflectionOperatorMode = ReflectionOperatorMode.AOS_HEAD2HEAD
    strategy_reflection_probability: float = 0.20
    prompt_reflection_probability: float = 0.80
    code_reflection_probability: float = 0.0
    aos_minimum_probability: float = 0.10

    @property
    def match_workers(self) -> int:
        if self.match_execution == "serial":
            return 1
        return self.parallel_match_workers if self.parallel_match_workers is not None else MATCH_WORKERS

    @classmethod
    def from_file(cls, path: str | Path) -> "ExperimentConfig":
        config_path = Path(path)
        raw_config = config_path.read_text(encoding="utf-8")
        payload = json.loads(raw_config) if config_path.suffix.lower() == ".json" else yaml.safe_load(raw_config)
        if not isinstance(payload, dict):
            raise ValueError("Experiment config must contain a YAML mapping.")
        return cls.from_mapping(payload, base_dir=Path(__file__).resolve().parents[1])

    @classmethod
    def from_mapping(
        cls,
        payload: dict[str, Any],
        *,
        base_dir: Path | None = None,
    ) -> "ExperimentConfig":
        materialization_mode = str(payload.get("java_materialization_mode", "llm"))
        framework_slots = materialization_mode == "framework_slots"
        schema_version = payload.get("schema_version")
        if schema_version not in {None, "experiment-v1", "experiment-v2"}:
            raise ValueError(f"Unsupported experiment schema version: {schema_version!r}")
        # Historical configs used either spelling. New matches always use compact artifacts.
        if payload.get("match_artifact_mode", "compact") not in ("compact", "full"):
            raise ValueError("Invalid legacy match_artifact_mode.")
        survivor_selection = str(
            payload.get("survivor_selection", MU_PLUS_LAMBDA_SELECTION)
        )
        if survivor_selection != MU_PLUS_LAMBDA_SELECTION:
            raise ValueError(
                "The canonical EAGLE survivor selection is mu_plus_lambda."
            )
        if payload.get("application", "microrts") != "microrts":
            raise ValueError("The configured application is not supported.")
        if schema_version == "experiment-v2" and materialization_mode == "llm" and not isinstance(payload.get("model"), dict):
            raise ValueError("experiment-v2 requires a model mapping.")
        forbidden = {
            "llm_base_url", "llm_model", "llm_model_path", "model_path",
            "llm_role_topology_path", "servers", "role_mapping", "endpoints",
        }
        found = sorted(forbidden.intersection(payload))
        if found:
            raise ValueError("Experiment config cannot define runtime endpoint fields: " + ", ".join(found))
        repository_root = base_dir or Path(__file__).resolve().parents[1]
        (
            framework_bundle_path,
            framework_bundle_version,
            framework_bundle_sha256,
        ) = _parse_framework_bundle(
            payload.get("framework"),
            repository_root,
            required=framework_slots,
        )
        obsolete_fields = {
            "seed_prompts", "seed_prompt_template", "generation_prompt",
            "generation_backend", "alignment_backend", "opponent",
            "matches_per_candidate", "map_path", "match_workers",
        }
        obsolete = sorted(obsolete_fields.intersection(payload))
        if obsolete:
            raise ValueError(
                "Obsolete experiment fields are not supported: " + ", ".join(obsolete)
                + ". Store prompts in prompts/*.txt and use execution_mode."
            )
        seed_prompt_files = _parse_prompt_files(
            payload.get("seed_prompt_files", (DEFAULT_SEED_POLICY_PATH,)),
            repository_root,
            "seed_prompt_files",
            allow_empty=True,
        )
        seed_prompts = tuple(
            normalize_strategy_dsl(path.read_text(encoding="utf-8"), max_chars=int(payload.get("max_prompt_chars", 4000)))
            for path in seed_prompt_files
        )
        if not seed_prompts:
            raise ValueError("Experiment config must define at least one seed_prompt_files entry.")
        initial_policy_generation_prompt_file = _parse_prompt_files(
            (
                payload.get(
                    "initial_policy_generation_prompt_file",
                    DEFAULT_PROMPT_DIR / "initial_policy_generation.txt",
                ),
            ),
            repository_root,
            "initial_policy_generation_prompt_file",
        )[0]
        initial_policy_generation_prompt = initial_policy_generation_prompt_file.read_text(
            encoding="utf-8"
        ).strip()
        generation_prompt_file_value = payload.get("generation_prompt_file")
        generation_prompt_file = (
            _parse_prompt_files((generation_prompt_file_value,), repository_root, "generation_prompt_file")[0]
            if generation_prompt_file_value is not None and materialization_mode == "llm"
            else DEFAULT_PROMPT_DIR / "initial_generation.txt"
        )
        generation_prompt = (
            generation_prompt_file.read_text(encoding="utf-8").strip()
            if materialization_mode == "llm"
            else ""
        )
        model = _parse_model(payload.get("model"), repository_root, field_name="model")
        use_remote_llm = payload.get("use_remote_llm", False)
        if not isinstance(use_remote_llm, bool):
            raise ValueError("use_remote_llm must be a boolean.")
        remote_model_payload = payload.get("remote_model")
        remote_model = (
            None
            if remote_model_payload is None
            else _parse_model(
                remote_model_payload,
                repository_root,
                field_name="remote_model",
            )
        )
        generation_model_payload = payload.get("generation_model")
        generation_model = (
            None
            if generation_model_payload is None
            else _parse_model(
                generation_model_payload,
                repository_root,
                field_name="generation_model",
            )
        )
        llm_settings = payload.get("llm", {})
        if not isinstance(llm_settings, dict):
            raise ValueError("Experiment llm settings must be a mapping.")
        random_seeds_value = payload.get("random_seeds", ())
        if random_seeds_value is None:
            random_seeds_value = ()
        if not isinstance(random_seeds_value, (list, tuple)):
            raise ValueError("random_seeds must be a list of integers.")
        try:
            random_seeds = tuple(int(seed) for seed in random_seeds_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("random_seeds must be a list of integers.") from exc
        max_tokens = llm_settings.get("max_tokens")
        if "roles" in llm_settings:
            raise ValueError("llm.roles is obsolete; use llm.match_commentator for commentator settings.")
        commentator_settings = llm_settings.get("match_commentator", {})
        if not isinstance(commentator_settings, dict):
            raise ValueError("llm.match_commentator must be a mapping.")
        evaluation_settings = payload.get("evaluation", {})
        if not isinstance(evaluation_settings, dict):
            raise ValueError("evaluation must be a mapping.")
        if "match_workers" in evaluation_settings:
            raise ValueError(
                "Obsolete evaluation.match_workers is not supported; use "
                "evaluation.match_execution instead."
            )
        evaluation_mode = str(evaluation_settings.get("mode", "fixed_roster"))
        match_execution = str(evaluation_settings.get("match_execution", "parallel"))
        self_play_pool_policy = str(
            evaluation_settings.get("self_play_pool_policy", "tournament-v1")
        )
        configured_algorithm = str(payload.get("algorithm", LEXICASE_SELECTION))
        configured_objectives = payload.get("objectives")
        if evaluation_mode == "self_play":
            if configured_algorithm not in {
                LEXICASE_SELECTION,
                GAME_PERFORMANCE_SEMANTIC_SELECTION,
            }:
                raise ValueError(
                    "Self-play uses game_performance_semantic_tiebreak selection."
                )
            if configured_objectives is not None and configured_objectives != {"game_performance": "maximize"} and configured_objectives != {"opponent_cases": "maximize"}:
                raise ValueError("Self-play's only optimizer objective is game_performance.")
            algorithm = GAME_PERFORMANCE_SEMANTIC_SELECTION
        else:
            if configured_algorithm != LEXICASE_SELECTION:
                raise ValueError("Fixed-roster evaluation uses opponent-wise lexicase.")
            if configured_objectives is not None and configured_objectives != {"opponent_cases": "maximize"}:
                raise ValueError("Fixed-roster objectives are the canonical opponent cases.")
            algorithm = LEXICASE_SELECTION
        semantic_settings = evaluation_settings.get("semantic_probes", {})
        if not isinstance(semantic_settings, dict):
            raise ValueError("evaluation.semantic_probes must be a mapping.")
        semantic_enabled = bool(
            semantic_settings.get("enabled", evaluation_mode == "self_play")
        )
        reference_agents_value = semantic_settings.get(
            "reference_agents", DEFAULT_SEMANTIC_REFERENCE_AGENTS
        )
        if not isinstance(reference_agents_value, (list, tuple)) or len(reference_agents_value) != 2:
            raise ValueError("evaluation.semantic_probes.reference_agents must contain two Java class names.")
        phase_fractions_value = semantic_settings.get(
            "phase_fractions", DEFAULT_SEMANTIC_PHASE_FRACTIONS
        )
        if not isinstance(phase_fractions_value, (list, tuple)) or len(phase_fractions_value) != 3:
            raise ValueError("evaluation.semantic_probes.phase_fractions must contain early, mid, and late fractions.")
        if "matches_per_candidate" in evaluation_settings:
            raise ValueError(
                "evaluation.matches_per_candidate is derived from maps, rounds, sides, and opponents."
            )
        tick_limit = int(payload.get("tick_limit", 100))
        evaluation_maps, evaluation_map_tick_limits = _parse_evaluation_maps(
            evaluation_settings.get("maps", payload.get("evaluation_maps", DEFAULT_EVALUATION_MAPS)),
            default_tick_limit=tick_limit,
        )
        rounds_per_map = int(evaluation_settings.get("rounds_per_map", payload.get("rounds_per_map", 3)))
        swap_player_sides = bool(evaluation_settings.get("swap_player_sides", payload.get("swap_player_sides", True)))
        final_test_games_per_side = evaluation_settings.get(
            "final_test_games_per_side", DEFAULT_FINAL_TEST_GAMES_PER_SIDE,
        )
        if type(final_test_games_per_side) is not int or final_test_games_per_side < 1:
            raise ValueError("evaluation.final_test_games_per_side must be a positive integer.")
        if "evaluation_opponents" in payload:
            raise ValueError("evaluation_opponents is fixed by eagle.opponent_cases and must not be overridden.")
        evaluation_opponents = DEFAULT_SEARCH_OPPONENTS
        configured_opponents = evaluation_settings.get("opponents")
        if configured_opponents is not None:
            parsed_opponents = _parse_evaluation_opponents(configured_opponents)
            if parsed_opponents != evaluation_opponents:
                raise ValueError("evaluation.opponents must equal the canonical ten-opponent roster and weights.")
        if "aos" in payload:
            raise ValueError(
                "The nested aos config is obsolete. Use reflection_operator_mode, "
                "strategy_reflection_probability, prompt_reflection_probability, "
                "code_reflection_probability, and "
                "aos_minimum_probability at the top level."
            )
        if (
            "balance_reflection_probability" in payload
            and "prompt_compliance_reflection_probability" in payload
        ):
            raise ValueError(
                "A legacy config cannot contain both balance_reflection_probability and "
                "prompt_compliance_reflection_probability."
            )
        if (
            "prompt_compliance_reflection_probability" in payload
            and "prompt_reflection_probability" in payload
        ):
            raise ValueError(
                "A config cannot mix prompt_reflection_probability with the retired "
                "prompt_compliance_reflection_probability key."
            )
        if "prompt_reflection_probability" not in payload:
            # Unambiguous migration for the previous three-operator schema:
            # old Code becomes Prompt; old Compliance (when present) becomes
            # direct Code. Two-operator historical configs therefore keep the
            # behavior they named Code, now under its canonical Prompt name.
            prompt_probability = payload.get("code_reflection_probability", 0.80)
            code_probability = payload.get(
                "prompt_compliance_reflection_probability",
                payload.get("balance_reflection_probability", 0.0),
            )
        else:
            prompt_probability = payload["prompt_reflection_probability"]
            code_probability = payload.get("code_reflection_probability", 0.0)
        reflection_operator_mode = ReflectionOperatorMode.parse(
            payload.get("reflection_operator_mode", ReflectionOperatorMode.AOS_HEAD2HEAD.value)
        )
        if "eagle_opponent" in payload:
            raise ValueError("eagle_opponent is obsolete; evolutionary evaluation uses only the ten fixed opponents.")
        if "match_seeds" in payload:
            raise ValueError(
                "match_seeds is obsolete: MicroRTS never consumed the configured values. "
                "Remove match_seeds and use round_index to identify repeated matches."
            )
        return cls(
            java_materialization_mode=materialization_mode,
            java_compiler_version=str(
                payload.get("java_compiler_version")
                or (
                    FRAMEWORK_SLOTS_MATERIALIZATION_VERSION
                    if framework_slots
                    else JAVA_COMPILER_VERSION
                )
            ),
            framework_bundle_path=framework_bundle_path,
            framework_bundle_version=framework_bundle_version,
            framework_bundle_sha256=framework_bundle_sha256,
            framework_initial_strategy_mode=str((payload.get("framework") or {}).get("initial_strategy_mode", "authored")),
            framework_evolution_mode=str((payload.get("framework") or {}).get("evolution_mode", "local")),
            framework_weakest_matchup_repair_interval=_parse_wmr_interval(
                (payload.get("framework") or {}).get("weakest_matchup_repair_interval", 0)
            ),
            framework_weakest_matchup_repair_variant=(payload.get("framework") or {}).get(
                "weakest_matchup_repair_variant", "full"
            ),
            framework_coach_offspring_probability=(
                None if (payload.get("framework") or {}).get("coach_offspring_probability") is None
                else float(payload["framework"]["coach_offspring_probability"])
            ),
            framework_gpt_initial_candidates=_parse_framework_gpt_initial_candidates(
                (payload.get("framework") or {}).get("gpt_initial_candidates", 0)
            ),
            framework_qwen_initial_candidates=_parse_framework_gpt_initial_candidates(
                (payload.get("framework") or {}).get("qwen_initial_candidates", 0)
            ),
            framework_initial_genomes=_parse_framework_initial_genomes(
                (payload.get("framework") or {}).get("initial_genomes", ())
            ),
            framework_bootstrap_backend=str((payload.get("framework") or {}).get("bootstrap_backend", "groq")),
            framework_bootstrap_scope=str(
                (payload.get("framework") or {}).get("bootstrap_scope", "run")
            ),
            framework_bootstrap_max_attempts=int(
                (payload.get("framework") or {}).get("bootstrap_max_attempts", 3)
            ),
            framework_design_brief=(payload.get("framework") or {}).get("design_brief"),
            framework_model=(payload.get("framework") or {}).get("model", "openai/gpt-oss-120b"),
            seed_prompts=seed_prompts,
            seed_prompt_files=seed_prompt_files,
            initial_population_mode=str(
                payload.get("initial_population_mode", "configured_seeds")
            ),
            initial_policy_generation_prompt=initial_policy_generation_prompt,
            initial_policy_generation_prompt_file=initial_policy_generation_prompt_file,
            initial_policy_max_attempts=int(payload.get("initial_policy_max_attempts", 3)),
            experiment_name=str(payload.get("experiment_name", "eagle_experiment")),
            model=model,
            use_remote_llm=use_remote_llm,
            remote_model=remote_model,
            generation_model=generation_model,
            runs=int(payload.get("runs", 1)),
            generations=int(payload.get("generations", 1)),
            population_size=int(payload.get("population_size", max(1, len(seed_prompts)))),
            mutation_max_attempts=int(payload.get("mutation_max_attempts", cls.mutation_max_attempts)),
            generation_max_attempts=int(payload.get("generation_max_attempts", cls.generation_max_attempts)),
            crossover_rate=float(payload.get("crossover_rate", 0.75)),
            mutation_rate=float(payload.get("mutation_rate", 0.85)),
            random_seed=int(payload.get("random_seed", 7)),
            random_seeds=random_seeds,
            algorithm=algorithm,
            survivor_selection=survivor_selection,
            execution_mode=str(payload.get("execution_mode", "openai")),
            resume_checkpoint_mode=str(payload.get("resume_checkpoint_mode", "auto")),
            llm_temperature=float(llm_settings.get("temperature", 0.2)),
            initial_policy_temperature=float(
                llm_settings.get("initial_policy_temperature", 0.8)
            ),
            llm_max_tokens=None if max_tokens is None else int(max_tokens),
            match_commentator_enabled=bool(commentator_settings.get("enabled", True)),
            match_commentator_temperature=float(commentator_settings.get("temperature", 0.2)),
            match_commentator_sample_count=int(commentator_settings.get("sample_count", 1)),
            microrts_dir=Path(payload.get("microrts_dir", "third_party/microrts")),
            runs_dir=Path(payload.get("runs_dir", "runs")),
            agent_template_path=_repository_path(payload.get("agent_template_path"), DEFAULT_AGENT_TEMPLATE_PATH),
            initial_java_seed_path=_repository_path(
                payload.get("initial_java_seed_path"),
                DEFAULT_INITIAL_JAVA_SEED_PATH,
            ),
            candidate_java_mode=str(payload.get("candidate_java_mode", "generated_phenotype")),
            parent_evaluation_mode=str(payload.get("parent_evaluation_mode", "reuse_cached")),
            evaluation_mode=evaluation_mode,
            match_execution=match_execution,
            parallel_match_workers=evaluation_settings.get("parallel_match_workers"),
            self_play_refresh_interval=int(
                evaluation_settings.get("self_play_refresh_interval", 5)
            ),
            self_play_opponent_library_capacity=int(
                evaluation_settings.get("self_play_opponent_library_capacity", 50)
            ),
            self_play_pool_policy=self_play_pool_policy,
            self_play_survivor_policy=evaluation_settings.get("self_play_survivor_policy", "diversity_control"),
            fitness_tie_tolerance=float(
                semantic_settings.get(
                    "fitness_tie_tolerance",
                    payload.get("fitness_tie_tolerance", FITNESS_TIE_TOLERANCE),
                )
            ),
            semantic_probes_enabled=semantic_enabled,
            semantic_state_root=_repository_path(
                semantic_settings.get("state_root"),
                DEFAULT_SEMANTIC_STATE_ROOT,
            ),
            semantic_reference_agents=(
                str(reference_agents_value[0]),
                str(reference_agents_value[1]),
            ),
            semantic_probe_player_side=int(
                semantic_settings.get("player_side", 0)
            ),
            semantic_phase_fractions=tuple(float(value) for value in phase_fractions_value),
            semantic_probe_timeout_seconds=float(
                semantic_settings.get("timeout_seconds", 120.0)
            ),
            tick_limit=tick_limit,
            match_timeout_seconds=float(payload.get("match_timeout_seconds", 120.0)),
            evaluation_maps=evaluation_maps,
            evaluation_map_tick_limits=evaluation_map_tick_limits,
            rounds_per_map=rounds_per_map,
            swap_player_sides=swap_player_sides,
            final_test_games_per_side=final_test_games_per_side,
            evaluation_opponents=evaluation_opponents,
            max_prompt_chars=int(payload.get("max_prompt_chars", 4000)),
            max_prompt_lines=int(payload.get("max_prompt_lines", 80)),
            generation_prompt=generation_prompt,
            generation_prompt_file=generation_prompt_file,
            mock_score_base=float(payload.get("mock_score_base", 10.0)),
            mock_score_step=float(payload.get("mock_score_step", 1.0)),
            result_win_score=float(payload.get("result_win_score", 100.0)),
            result_draw_score=float(payload.get("result_draw_score", 0.0)),
            result_loss_score=float(payload.get("result_loss_score", -100.0)),
            material_scale=float(payload.get("material_scale", 10.0)),
            resource_scale=float(payload.get("resource_scale", 10.0)),
            unit_material_values=_parse_unit_material_values(payload.get("unit_material_values")),
            stagnation_generations=int(payload.get("stagnation_generations", 10)),
            stagnation_mode=str(payload.get("stagnation_mode", "population")),
            reflection_operator_mode=reflection_operator_mode,
            strategy_reflection_probability=float(payload.get("strategy_reflection_probability", 0.20)),
            prompt_reflection_probability=float(prompt_probability),
            code_reflection_probability=float(code_probability),
            aos_minimum_probability=float(payload.get("aos_minimum_probability", 0.10)),
        )

    def validate(self) -> None:
        if self.java_materialization_mode not in {"llm", "deterministic_dsl", "framework_slots"}:
            raise ValueError(
                "java_materialization_mode must be llm, deterministic_dsl, or "
                "framework_slots."
            )
        if self.java_materialization_mode == "deterministic_dsl":
            if self.java_compiler_version != JAVA_COMPILER_VERSION:
                raise ValueError(f"Unsupported Java compiler version: {self.java_compiler_version!r}")
            if self.candidate_java_mode != "generated_phenotype":
                raise ValueError("deterministic_dsl requires candidate_java_mode=generated_phenotype.")
            if self.parent_evaluation_mode != "reuse_cached":
                raise ValueError("deterministic_dsl requires parent_evaluation_mode=reuse_cached.")
        if self.framework_evolution_mode not in {
            "local", "llm_coach", "reflection", "option_reflection",
        }:
            raise ValueError(
                "framework.evolution_mode must be local, llm_coach, reflection, "
                "or option_reflection."
            )
        if (
            self.framework_evolution_mode in {"reflection", "option_reflection"}
            and self.evaluation_mode != "self_play"
        ):
            raise ValueError(
                f"framework.evolution_mode={self.framework_evolution_mode} requires "
                "evaluation.mode=self_play."
            )
        if _parse_wmr_interval(self.framework_weakest_matchup_repair_interval) and (
            self.java_materialization_mode != "framework_slots"
            or self.framework_evolution_mode != "local"
            or self.evaluation_mode != "self_play"
        ):
            raise ValueError(
                "framework.weakest_matchup_repair_interval requires framework_slots, "
                "framework.evolution_mode=local, and evaluation.mode=self_play."
            )
        if self.framework_weakest_matchup_repair_variant not in ("full", "lite"):
            raise ValueError("framework.weakest_matchup_repair_variant must be full or lite.")
        if (
            self.framework_weakest_matchup_repair_variant == "lite"
            and not self.framework_weakest_matchup_repair_interval
        ):
            raise ValueError("WMR-Lite requires a positive framework.weakest_matchup_repair_interval.")
        if self.framework_initial_strategy_mode not in {"authored", "llm_plus_authored"}:
            raise ValueError("framework.initial_strategy_mode must be authored or llm_plus_authored.")
        if self.framework_initial_strategy_mode == "llm_plus_authored" and (
            self.java_materialization_mode != "framework_slots" or self.population_size != 10
            or self.framework_gpt_initial_candidates
            or self.framework_qwen_initial_candidates
            or self.framework_initial_genomes
        ):
            raise ValueError("framework.initial_strategy_mode=llm_plus_authored requires framework_slots population_size=10 and no initial genomes or GPT initial candidates.")
        if self.framework_coach_offspring_probability is not None:
            if not 0.0 <= self.framework_coach_offspring_probability <= 1.0:
                raise ValueError("framework.coach_offspring_probability must be in [0, 1].")
            if self.framework_evolution_mode != "llm_coach":
                raise ValueError("framework.coach_offspring_probability requires framework.evolution_mode=llm_coach.")
        if (
            not isinstance(self.framework_gpt_initial_candidates, int)
            or isinstance(self.framework_gpt_initial_candidates, bool)
            or self.framework_gpt_initial_candidates < 0
            or self.framework_gpt_initial_candidates > self.population_size
        ):
            raise ValueError(
                "framework.gpt_initial_candidates must be an integer in "
                "[0, population_size]."
            )
        if self.framework_gpt_initial_candidates and (
            self.java_materialization_mode != "framework_slots"
            or self.framework_evolution_mode != "local"
        ):
            raise ValueError(
                "framework.gpt_initial_candidates requires "
                "java_materialization_mode=framework_slots and "
                "framework.evolution_mode=local."
            )
        if self.framework_qwen_initial_candidates and (
            self.java_materialization_mode != "framework_slots"
            or self.framework_evolution_mode != "local"
        ):
            raise ValueError(
                "framework.qwen_initial_candidates requires "
                "java_materialization_mode=framework_slots and "
                "framework.evolution_mode=local."
            )
        if (
            not isinstance(self.framework_qwen_initial_candidates, int)
            or isinstance(self.framework_qwen_initial_candidates, bool)
            or self.framework_qwen_initial_candidates < 0
            or self.framework_qwen_initial_candidates > self.population_size
        ):
            raise ValueError(
                "framework.qwen_initial_candidates must be an integer in "
                "[0, population_size]."
            )
        if len(self.framework_initial_genomes) > self.population_size:
            raise ValueError(
                "framework.initial_genomes may contain at most population_size genomes."
            )
        if self.framework_initial_genomes and (
            self.java_materialization_mode != "framework_slots"
            or self.framework_evolution_mode != "local"
        ):
            raise ValueError(
                "framework.initial_genomes requires "
                "java_materialization_mode=framework_slots and "
                "framework.evolution_mode=local."
            )
        if self.framework_initial_genomes and (
            self.framework_gpt_initial_candidates or self.framework_qwen_initial_candidates
        ):
            raise ValueError(
                "framework.initial_genomes is mutually exclusive with "
                "framework.gpt_initial_candidates/framework.qwen_initial_candidates."
            )
        if self.framework_gpt_initial_candidates + self.framework_qwen_initial_candidates > self.population_size:
            raise ValueError(
                "framework.gpt_initial_candidates and framework.qwen_initial_candidates "
                "must total at most population_size."
            )
        if self.framework_bootstrap_backend not in {"groq", "mistral", "gpt", "codex", "local"}:
            raise ValueError(
                "framework.bootstrap_backend must be groq, mistral, gpt, codex, or local."
            )
        if self.framework_bootstrap_scope not in {"run", "experiment"}:
            raise ValueError("framework.bootstrap_scope must be run or experiment.")
        if self.framework_bootstrap_max_attempts <= 0:
            raise ValueError("framework.bootstrap_max_attempts must be positive.")
        if self.framework_evolution_mode != "local" and self.java_materialization_mode != "framework_slots":
            raise ValueError("framework.evolution_mode requires framework_slots materialization.")
        if self.java_materialization_mode == "framework_slots":
            if self.java_compiler_version != FRAMEWORK_SLOTS_MATERIALIZATION_VERSION:
                raise ValueError(
                    "Unsupported framework_slots materialization version: "
                    f"{self.java_compiler_version!r}."
                )
            if self.candidate_java_mode != "generated_phenotype":
                raise ValueError(
                    "framework_slots requires candidate_java_mode=generated_phenotype."
                )
            if self.parent_evaluation_mode != "reuse_cached":
                raise ValueError(
                    "framework_slots requires parent_evaluation_mode=reuse_cached."
                )
            if self.reflection_operator_mode is not ReflectionOperatorMode.STATIC:
                raise ValueError(
                    "framework_slots requires reflection_operator_mode=static."
                )
            if self.framework_design_brief is not None and (
                not isinstance(self.framework_design_brief, str)
                or not self.framework_design_brief.strip()
            ):
                raise ValueError("framework.design_brief must be a non-empty string.")
            if not isinstance(self.framework_model, str) or not self.framework_model.strip():
                raise ValueError("framework.model must be a non-empty string.")
            if self.framework_bundle_path is None:
                if self.framework_design_brief is None:
                    raise ValueError("framework_slots requires framework.design_brief or framework.bundle_path.")
                if self.framework_bundle_version is not None or self.framework_bundle_sha256 is not None:
                    raise ValueError("framework bundle identity requires framework.bundle_path.")
            else:
                _validate_framework_bundle(
                    self.framework_bundle_path,
                    expected_version=self.framework_bundle_version,
                    expected_sha256=self.framework_bundle_sha256,
                )
                bundle = load_framework_bundle(
                    self.framework_bundle_path,
                    expected_sha256=self.framework_bundle_sha256,
                )
                for index, genome in enumerate(self.framework_initial_genomes):
                    try:
                        validate_genome(bundle, dict(genome))
                    except ValueError as exc:
                        raise ValueError(
                            f"framework.initial_genomes[{index}] is invalid: {exc}"
                        ) from exc
        for policy in self.seed_prompts:
            normalize_strategy_dsl(policy, max_chars=self.max_prompt_chars)
        if not self.experiment_name.strip():
            raise ValueError("experiment_name must not be empty.")
        self.model.validate()
        if not isinstance(self.use_remote_llm, bool):
            raise ValueError("use_remote_llm must be a boolean.")
        if self.use_remote_llm and self.remote_model is None:
            raise ValueError("use_remote_llm=true requires remote_model.")
        if self.remote_model is not None:
            self.remote_model.validate()
            if self.remote_model.manages_runtime:
                raise ValueError(
                    "remote_model must be an already-running endpoint; omit "
                    "remote_model.path and remote_model.llama_server."
                )
        if self.generation_model is not None:
            self.generation_model.validate()
        if self.llm_server_url is not None or self.llm_server_port is not None:
            if self.llm_server_url is not None and self.llm_server_port is not None:
                raise ValueError("Specify either an LLM server URL or a port override.")
            if self.llm_server_port is not None:
                validate_llm_server_port(self.llm_server_port)
            self.active_primary_model.validate()
        if self.runs < 1:
            raise ValueError("runs must be at least 1.")
        if self.random_seeds and len(set(self.random_seeds)) != len(self.random_seeds):
            raise ValueError("random_seeds must not contain duplicates.")
        gen_zero_only = (
            self.generations == 0
            and self.java_materialization_mode == "framework_slots"
            and self.framework_evolution_mode == "local"
            and self.framework_gpt_initial_candidates > 0
        )
        if self.generations < 1 and not gen_zero_only:
            raise ValueError(
                "generations must be at least 1, except for direct-GPT "
                "framework-slot Gen-0-only treatments."
            )
        if self.population_size < 1:
            raise ValueError("population_size must be at least 1.")
        if self.initial_population_mode not in INITIAL_POPULATION_MODES:
            raise ValueError(
                "initial_population_mode must be configured_seeds or llm_generated_policies."
            )
        if self.initial_policy_max_attempts < 1:
            raise ValueError("initial_policy_max_attempts must be at least 1.")
        if self.survivor_selection != MU_PLUS_LAMBDA_SELECTION:
            raise ValueError(
                "survivor_selection must be the canonical mu_plus_lambda mode."
            )
        expected_algorithm = (
            GAME_PERFORMANCE_SEMANTIC_SELECTION
            if self.evaluation_mode == "self_play"
            else LEXICASE_SELECTION
        )
        if self.algorithm != expected_algorithm:
            raise ValueError(
                f"evaluation.mode={self.evaluation_mode} requires algorithm={expected_algorithm}."
            )
        if self.self_play_survivor_policy not in ("diversity_control", "maxsolve"):
            raise ValueError("evaluation.self_play_survivor_policy must be diversity_control or maxsolve.")
        if self.self_play_survivor_policy == "maxsolve" and self.evaluation_mode != "self_play":
            raise ValueError("The maxsolve survivor policy requires evaluation.mode=self_play.")
        if not 0.0 <= self.crossover_rate <= 1.0:
            raise ValueError("crossover_rate must be in [0, 1].")
        if not 0.0 <= self.mutation_rate <= 1.0:
            raise ValueError("mutation_rate must be in [0, 1].")
        if self.mutation_max_attempts < 1:
            raise ValueError("mutation_max_attempts must be at least 1.")
        if self.generation_max_attempts < 1:
            raise ValueError("generation_max_attempts must be at least 1.")
        if self.stagnation_generations < 0:
            raise ValueError("stagnation_generations must be at least 0.")
        if self.stagnation_mode not in {"population", "best_game_performance"}:
            raise ValueError("stagnation_mode must be population or best_game_performance.")
        if self.stagnation_mode == "best_game_performance" and self.evaluation_mode != "self_play":
            raise ValueError("stagnation_mode best_game_performance requires self_play evaluation.")
        self.reflection_operator_settings.validate()
        if self.tick_limit < 1:
            raise ValueError("tick_limit must be at least 1.")
        if self.execution_mode not in {"mock", "openai"}:
            raise ValueError("execution_mode must be mock or openai.")
        if self.resume_checkpoint_mode not in {"auto", "candidate", "generation"}:
            raise ValueError("resume_checkpoint_mode must be auto, candidate, or generation.")
        if self.candidate_java_mode not in CANDIDATE_JAVA_MODES:
            raise ValueError(
                "candidate_java_mode must be generated_phenotype or inherited_genotype."
            )
        if self.parent_evaluation_mode not in PARENT_EVALUATION_MODES:
            raise ValueError(
                "parent_evaluation_mode must be reuse_cached or "
                "regenerate_same_genotype."
            )
        if self.parent_evaluation_mode == "regenerate_same_genotype":
            if self.candidate_java_mode != "inherited_genotype":
                raise ValueError(
                    "parent_evaluation_mode=regenerate_same_genotype requires "
                    "candidate_java_mode=inherited_genotype."
                )
            if self.reflection_operator_mode is not ReflectionOperatorMode.STATIC:
                raise ValueError(
                    "parent_evaluation_mode=regenerate_same_genotype requires "
                    "reflection_operator_mode=static."
                )
        if self.evaluation_mode not in EVALUATION_MODES:
            raise ValueError("evaluation.mode must be fixed_roster or self_play.")
        if self.match_execution not in {"parallel", "serial"}:
            raise ValueError("evaluation.match_execution must be parallel or serial.")
        workers = self.parallel_match_workers
        if workers is not None and (type(workers) is not int or workers < 1):
            raise ValueError("evaluation.parallel_match_workers must be a positive integer.")
        if self.self_play_refresh_interval < 1:
            raise ValueError("evaluation.self_play_refresh_interval must be at least 1.")
        if self.self_play_opponent_library_capacity < 1:
            raise ValueError(
                "evaluation.self_play_opponent_library_capacity must be at least 1."
            )
        if self.self_play_pool_policy != "tournament-v1":
            raise ValueError(
                "evaluation.self_play_pool_policy must be tournament-v1."
            )
        if (
            self.evaluation_mode == "self_play"
            and self.self_play_opponent_library_capacity < 10
        ):
            raise ValueError(
                "evaluation.self_play_opponent_library_capacity must be at least 10 "
                "for self-play (4 protected opponents plus at least 6 tournament slots)."
            )
        if not math.isfinite(self.fitness_tie_tolerance) or self.fitness_tie_tolerance < 0:
            raise ValueError("fitness_tie_tolerance must be finite and non-negative.")
        if self.semantic_probe_player_side not in {0, 1}:
            raise ValueError("semantic probe player_side must be 0 or 1.")
        if len(self.semantic_reference_agents) != 2 or any(
            not item.strip() for item in self.semantic_reference_agents
        ):
            raise ValueError("semantic probes require two reference-agent class names.")
        if (
            len(self.semantic_phase_fractions) != 3
            or tuple(sorted(self.semantic_phase_fractions)) != self.semantic_phase_fractions
            or any(value <= 0.0 or value >= 1.0 for value in self.semantic_phase_fractions)
        ):
            raise ValueError(
                "semantic phase fractions must be three strictly increasing values in (0, 1)."
            )
        if self.semantic_probe_timeout_seconds <= 0:
            raise ValueError("semantic probe timeout_seconds must be positive.")
        if self.evaluation_mode == "self_play" and not self.semantic_probes_enabled:
            raise ValueError(
                "self-play requires semantic probes for the fitness tie-break contract."
            )
        if self.evaluation_mode == "self_play":
            if self.parent_evaluation_mode != "reuse_cached":
                raise ValueError(
                    "evaluation.mode=self_play requires parent_evaluation_mode=reuse_cached; "
                    "snapshot refresh performs its own phenotype-preserving parent refresh."
                )
            if self.reflection_operator_mode is not ReflectionOperatorMode.STATIC:
                raise ValueError(
                    "evaluation.mode=self_play requires reflection_operator_mode=static."
                )
        if self.candidate_java_mode == "inherited_genotype" and len(self.seed_prompts) != 1:
            raise ValueError(
                "candidate_java_mode=inherited_genotype requires exactly one seed_prompt_files entry."
            )
        if self.initial_population_mode == "llm_generated_policies":
            if self.candidate_java_mode != "inherited_genotype" and self.java_materialization_mode != "deterministic_dsl":
                raise ValueError(
                    "initial_population_mode=llm_generated_policies requires "
                    "candidate_java_mode=inherited_genotype."
                )
            if self.population_size <= len(self.seed_prompts):
                raise ValueError(
                    "initial_population_mode=llm_generated_policies requires population_size "
                    "to exceed the configured seed count."
                )
            if not self.initial_policy_generation_prompt.strip():
                raise ValueError("initial policy generation prompt must not be empty.")
            PromptTemplate(
                prompt_id="initial_policy_generation",
                role="seed",
                stages=("population_initialization",),
                required_variables=(
                    "sample_index",
                    "population_size",
                    "diversity_directive",
                    "gameplay_contract",
                    "existing_strategy_prompts",
                    "prior_error",
                ),
                template=self.initial_policy_generation_prompt,
                source_path=self.initial_policy_generation_prompt_file,
            ).validate()
        if len(self.evaluation_maps) != 3:
            raise ValueError("evaluation.maps must contain exactly three maps.")
        map_tick_limits = self.resolved_evaluation_map_tick_limits
        if len(map_tick_limits) != len(self.evaluation_maps):
            raise ValueError("evaluation map tick limits must align with evaluation.maps.")
        if any(limit < 1 for limit in map_tick_limits):
            raise ValueError("evaluation map tick limits must be at least 1.")
        if self.rounds_per_map != 3:
            raise ValueError("evaluation.rounds_per_map must be exactly 3.")
        if not self.swap_player_sides:
            raise ValueError("evaluation.swap_player_sides must be true.")
        microrts_root = self.microrts_dir
        for map_path in self.evaluation_maps:
            if not (microrts_root / map_path).is_file():
                raise ValueError(f"Configured evaluation map does not exist: {microrts_root / map_path}")
        if self.match_timeout_seconds <= 0:
            raise ValueError("match_timeout_seconds must be greater than zero.")
        if tuple(item[0] for item in self.evaluation_opponents) != LEXICASE_CASES:
            raise ValueError("evaluation_opponents must use the canonical ten-opponent order.")
        if any(weight <= 0 for _, weight in self.evaluation_opponents):
            raise ValueError("evaluation opponent weights must be positive.")
        if abs(self.fixed_opponent_weight_sum - FIXED_OPPONENT_WEIGHT_SUM) > 1e-9:
            raise ValueError(f"fixed opponent weights must sum to {FIXED_OPPONENT_WEIGHT_SUM}.")
        if self.llm_temperature < 0:
            raise ValueError("llm.temperature must not be negative.")
        if self.initial_policy_temperature < 0:
            raise ValueError("llm.initial_policy_temperature must not be negative.")
        if self.llm_max_tokens is not None and self.llm_max_tokens < 1:
            raise ValueError("llm.max_tokens must be positive.")
        if self.match_commentator_temperature < 0:
            raise ValueError("llm.match_commentator.temperature must not be negative.")
        if self.match_commentator_sample_count < 1:
            raise ValueError("llm.match_commentator.sample_count must be positive.")
        from eagle.generation.agent_template import JavaTemplatePaths, validate_java_template
        if self.material_scale <= 0 or self.resource_scale <= 0:
            raise ValueError("material_scale and resource_scale must be greater than zero.")
        if not self.unit_material_values:
            raise ValueError("unit_material_values must not be empty.")
        if any(value < 0 for _, value in self.unit_material_values):
            raise ValueError("unit material values must be non-negative.")
        if self.java_materialization_mode in {"llm", "deterministic_dsl"}:
            validate_java_template(JavaTemplatePaths(self.agent_template_path))
        if self.java_materialization_mode == "llm":
            validate_java_template(JavaTemplatePaths(self.initial_java_seed_path))

    def validate_runtime_files(self) -> None:
        """Validate external model assets immediately before a production launch."""

        if not self.needs_managed_runtime:
            return
        self.active_primary_model.validate(require_files=True)

    def validate_runtime_routing(self) -> None:
        """Reject endpoint layouts that cannot be used by an active search."""

        if (
            self.java_materialization_mode == "llm"
            and self.generation_model is not None
            and self.generation_model.base_url.lower()
            == self.active_primary_model.base_url.lower()
            and self.generation_model.name != self.active_primary_model.name
        ):
            raise ValueError(
                "model and generation_model use the same LLM endpoint with "
                "different model names. Start each model on a distinct server "
                "host/port and point generation_model at its running endpoint; "
                "EAGLE no longer swaps models at phase boundaries."
            )

    @property
    def seed_schedule(self) -> tuple[int, ...]:
        """Return the ordered effective seed for every direct-config run."""

        if self.random_seeds:
            return tuple(
                seed
                for seed in self.random_seeds
                for _ in range(self.runs)
            )
        return tuple(self.random_seed + index for index in range(self.runs))

    @property
    def total_runs(self) -> int:
        """Return the number of direct-config runs represented by this config."""

        return len(self.seed_schedule)

    def to_mapping(self, *, mock: bool = False) -> dict[str, Any]:
        """Return the complete resolved experiment document persisted by a run."""

        mapping = {
            "schema_version": "experiment-v2",
            "evolution_protocol": self.evolution_protocol,
            "java_materialization_mode": self.java_materialization_mode,
            "java_compiler_version": (
                self.java_compiler_version
                if self.java_materialization_mode in {"deterministic_dsl", "framework_slots"}
                else None
            ),
            "active_genotype_components": (
                ["control_genome"]
                if self.java_materialization_mode == "framework_slots"
                else ["strategy_prompt"]
                if self.java_materialization_mode == "deterministic_dsl"
                else [
                    "strategy_prompt",
                    "generation_prompt",
                    *(("inherited_java",) if self.candidate_java_mode == "inherited_genotype" else ()),
                ]
            ),
            "strategy_policy_format": STRATEGY_POLICY_FORMAT,
            "experiment_name": self.experiment_name,
            "algorithm": self.algorithm,
            "survivor_selection": self.survivor_selection,
            "application": "microrts",
            "objectives": (
                {"game_performance": "maximize"}
                if self.algorithm == GAME_PERFORMANCE_SEMANTIC_SELECTION
                else {"opponent_cases": "maximize"}
            ),
            "model": _model_mapping(self.model),
            "seed_prompt_files": [str(path) for path in self.seed_prompt_files],
            "initial_population_mode": self.initial_population_mode,
            "initial_policy_generation_prompt_file": str(
                self.initial_policy_generation_prompt_file
            ),
            "initial_policy_max_attempts": self.initial_policy_max_attempts,
            "runs": self.runs,
            "generations": self.generations,
            "population_size": self.population_size,
            "mutation_max_attempts": self.mutation_max_attempts,
            "generation_max_attempts": self.generation_max_attempts,
            "crossover_rate": self.crossover_rate,
            "mutation_rate": self.mutation_rate,
            "random_seed": self.random_seed,
            "execution_mode": "mock" if mock else self.execution_mode,
            "resume_checkpoint_mode": self.resume_checkpoint_mode,
            "reflection_operator_mode": self.reflection_operator_mode.value,
            "strategy_reflection_probability": self.reflection_operator_settings.strategy_probability,
            "prompt_reflection_probability": self.reflection_operator_settings.prompt_probability,
            "code_reflection_probability": self.reflection_operator_settings.code_probability,
            "aos_minimum_probability": self.aos_minimum_probability,
            "llm": {
                "temperature": self.llm_temperature,
                "initial_policy_temperature": self.initial_policy_temperature,
                "max_tokens": self.llm_max_tokens,
                "match_commentator": {
                    "enabled": self.match_commentator_enabled,
                    "temperature": self.match_commentator_temperature,
                    "sample_count": self.match_commentator_sample_count,
                },
            },
            "microrts_dir": str(self.microrts_dir.resolve()),
            "runs_dir": str(self.runs_dir.resolve()),
            "agent_template_path": str(self.agent_template_path.resolve()),
            "initial_java_seed_path": str(self.initial_java_seed_path.resolve()),
            "candidate_java_mode": self.candidate_java_mode,
            "parent_evaluation_mode": self.parent_evaluation_mode,
            "tick_limit": self.tick_limit,
            "match_timeout_seconds": self.match_timeout_seconds,
            "match_artifact_mode": "compact",
            "evaluation": {
                "mode": self.evaluation_mode,
                "match_execution": self.match_execution,
                **(
                    {"parallel_match_workers": self.parallel_match_workers}
                    if self.parallel_match_workers is not None else {}
                ),
                "self_play_refresh_interval": self.self_play_refresh_interval,
                "self_play_opponent_library_capacity": self.self_play_opponent_library_capacity,
                "self_play_pool_policy": self.self_play_pool_policy,
                "self_play_survivor_policy": self.self_play_survivor_policy,
                "semantic_probes": {
                    "enabled": self.semantic_probes_enabled,
                    "state_root": str(self.semantic_state_root.resolve()),
                    "reference_agents": list(self.semantic_reference_agents),
                    "player_side": self.semantic_probe_player_side,
                    "phase_fractions": list(self.semantic_phase_fractions),
                    "timeout_seconds": self.semantic_probe_timeout_seconds,
                    "fitness_tie_tolerance": self.fitness_tie_tolerance,
                },
                "maps": [
                    {"path": path, "tick_limit": tick_limit}
                    for path, tick_limit in zip(
                        self.evaluation_maps,
                        self.resolved_evaluation_map_tick_limits,
                        strict=True,
                    )
                ],
                "rounds_per_map": self.rounds_per_map,
                "swap_player_sides": self.swap_player_sides,
                "final_test_games_per_side": self.final_test_games_per_side,
                "opponents": [
                    {"id": opponent_id, "weight": weight}
                    for opponent_id, weight in self.evaluation_opponents
                ],
            },
            "max_prompt_chars": self.max_prompt_chars,
            "max_prompt_lines": self.max_prompt_lines,
            "generation_prompt_file": str(self.generation_prompt_file),
            "mock_score_base": self.mock_score_base,
            "mock_score_step": self.mock_score_step,
            "result_win_score": self.result_win_score,
            "result_draw_score": self.result_draw_score,
            "result_loss_score": self.result_loss_score,
            "material_scale": self.material_scale,
            "resource_scale": self.resource_scale,
            "unit_material_values": dict(self.unit_material_values),
            "stagnation_generations": self.stagnation_generations,
            "stagnation_mode": self.stagnation_mode,
        }
        if self.random_seeds:
            mapping["random_seeds"] = list(self.random_seeds)
        if self.java_materialization_mode == "framework_slots":
            mapping.pop("strategy_policy_format", None)
            mapping["framework"] = {"evolution_mode": self.framework_evolution_mode}
            if self.framework_weakest_matchup_repair_interval:
                mapping["framework"]["weakest_matchup_repair_interval"] = (
                    self.framework_weakest_matchup_repair_interval
                )
                if self.framework_weakest_matchup_repair_variant != "full":
                    mapping["framework"]["weakest_matchup_repair_variant"] = (
                        self.framework_weakest_matchup_repair_variant
                    )
            if self.framework_initial_strategy_mode != "authored":
                mapping["framework"]["initial_strategy_mode"] = self.framework_initial_strategy_mode
            if self.framework_coach_offspring_probability is not None:
                mapping["framework"]["coach_offspring_probability"] = self.framework_coach_offspring_probability
            if self.framework_gpt_initial_candidates:
                mapping["framework"]["gpt_initial_candidates"] = self.framework_gpt_initial_candidates
            if self.framework_qwen_initial_candidates:
                mapping["framework"]["qwen_initial_candidates"] = self.framework_qwen_initial_candidates
            if self.framework_initial_genomes:
                mapping["framework"]["initial_genomes"] = [
                    dict(genome) for genome in self.framework_initial_genomes
                ]
            if self.framework_bootstrap_backend != "groq":
                mapping["framework"]["bootstrap_backend"] = self.framework_bootstrap_backend
            if self.framework_bootstrap_scope != "run":
                mapping["framework"]["bootstrap_scope"] = self.framework_bootstrap_scope
                mapping["framework"]["bootstrap_max_attempts"] = self.framework_bootstrap_max_attempts
            elif self.framework_bootstrap_max_attempts != 3:
                mapping["framework"]["bootstrap_max_attempts"] = self.framework_bootstrap_max_attempts
            if self.framework_design_brief is not None:
                mapping["framework"]["design_brief"] = self.framework_design_brief
            if self.framework_design_brief is not None or self.framework_gpt_initial_candidates:
                mapping["framework"]["model"] = self.framework_model
            if self.framework_bundle_path is not None:
                mapping["framework"].update(
                    bundle_path=str(self.framework_bundle_path.resolve()),
                    bundle_version=self.framework_bundle_version,
                    bundle_sha256=self.framework_bundle_sha256,
                )
        if self.generation_model is not None:
            mapping["generation_model"] = _model_mapping(self.generation_model)
        if self.remote_model is not None:
            mapping["use_remote_llm"] = self.use_remote_llm
            mapping["remote_model"] = _model_mapping(self.remote_model)
        elif self.use_remote_llm:
            mapping["use_remote_llm"] = True
        return mapping

    @property
    def active_primary_model(self) -> ModelConfig:
        """Return the selected reflection/initialization LLM profile."""

        model = self.model
        if self.use_remote_llm:
            if self.remote_model is None:
                raise ValueError("use_remote_llm=true requires remote_model.")
            model = self.remote_model
        if self.llm_server_url is not None:
            model = replace(model, base_url_override=normalize_llm_server_url(self.llm_server_url))
        elif self.llm_server_port is not None:
            model = replace(model, port=self.llm_server_port)
        return model

    @property
    def llm_base_url(self) -> str:
        return self.active_primary_model.base_url

    @property
    def llm_model(self) -> str:
        return self.active_primary_model.name

    @property
    def llm_model_path(self) -> str | None:
        model = self.active_primary_model
        return None if model.path is None else str(model.path)

    @property
    def resolved_generation_model(self) -> ModelConfig:
        """Return the final Java materialization model for this experiment."""

        return self.generation_model or self.active_primary_model

    def model_for_phase(self, phase: str) -> ModelConfig:
        if phase == "reflection":
            return self.active_primary_model
        if phase == "generation":
            return self.resolved_generation_model
        raise ValueError(f"Unknown LLM model phase: {phase!r}.")

    @property
    def evolution_protocol(self) -> str:
        if self.java_materialization_mode == "deterministic_dsl":
            return DSL_EVOLUTION_PROTOCOL
        if self.java_materialization_mode == "framework_slots":
            return FRAMEWORK_SLOTS_EVOLUTION_PROTOCOL
        return EVOLUTION_PROTOCOL

    @property
    def framework_initial_genome_count(self) -> int:
        """Return the configured frozen generation-zero genome prefix length."""

        return len(self.framework_initial_genomes)

    @property
    def framework_initial_genomes_sha256(self) -> str:
        """Return the canonical resume fence for configured initial genomes."""

        payload = [dict(genome) for genome in self.framework_initial_genomes]
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @property
    def needs_llm_runtime(self) -> bool:
        if self.java_materialization_mode == "framework_slots":
            return (
                self.framework_evolution_mode in {
                    "llm_coach", "reflection", "option_reflection",
                }
                or self.framework_initial_strategy_mode == "llm_plus_authored"
                or self.framework_qwen_initial_candidates > 0
                or self.framework_weakest_matchup_repair_interval > 0
                or (
                    self.framework_bundle_path is None
                    and self.framework_bootstrap_backend == "local"
                )
            )
        return self.java_materialization_mode == "llm" or self.mutation_rate > 0 or self.initial_population_mode == "llm_generated_policies"

    @property
    def needs_managed_runtime(self) -> bool:
        return self.needs_llm_runtime and self.active_primary_model.manages_runtime

    def checkpoints_candidates(self, generation: int, *, mock: bool) -> bool:
        """Select candidate recovery for generations that can issue LLM requests."""
        if self.resume_checkpoint_mode != "auto":
            return self.resume_checkpoint_mode == "candidate"
        if mock:
            return False
        if self.java_materialization_mode == "framework_slots":
            mode = self.framework_evolution_mode
            if generation == 0:
                return (
                    mode in {"llm_coach", "reflection", "option_reflection"}
                    or self.framework_initial_strategy_mode == "llm_plus_authored"
                    or self.framework_gpt_initial_candidates > 0
                    or self.framework_qwen_initial_candidates > 0
                )
            interval = self.framework_weakest_matchup_repair_interval
            return (
                (mode == "llm_coach" and self.framework_coach_offspring_probability != 0
                 and (self.framework_coach_offspring_probability is not None or self.mutation_rate > 0))
                or (interval > 0 and generation % interval == 0)
                or (mode in {"reflection", "option_reflection"} and generation > 1
                    and (generation - 1) % self.self_play_refresh_interval == 0)
            )
        if generation == 0:
            return (
                self.initial_population_mode == "llm_generated_policies"
                or (self.java_materialization_mode == "llm" and self.candidate_java_mode == "inherited_genotype")
            )
        return self.java_materialization_mode == "llm" or self.mutation_rate > 0

    @property
    def reflection_operator_settings(self) -> ReflectionOperatorSettings:
        return ReflectionOperatorSettings(
            mode=ReflectionOperatorMode.parse(self.reflection_operator_mode),
            strategy_probability=1.0 if self.java_materialization_mode == "deterministic_dsl" else self.strategy_reflection_probability,
            prompt_probability=0.0 if self.java_materialization_mode == "deterministic_dsl" else self.prompt_reflection_probability,
            code_probability=0.0 if self.java_materialization_mode == "deterministic_dsl" else self.code_reflection_probability,
            minimum_probability=self.aos_minimum_probability,
        )

    @property
    def fixed_matches_per_opponent(self) -> int:
        return len(self.evaluation_maps) * self.rounds_per_map * 2

    @property
    def resolved_evaluation_map_tick_limits(self) -> tuple[int, ...]:
        """Return one effective tick cap for each configured evaluation map."""

        if not self.evaluation_map_tick_limits:
            return (self.tick_limit,) * len(self.evaluation_maps)
        return tuple(int(limit) for limit in self.evaluation_map_tick_limits)

    @property
    def expected_match_count(self) -> int:
        return self.fixed_matches_per_opponent * len(self.evaluation_opponents)

    @property
    def fixed_opponent_weight_sum(self) -> float:
        return round(sum(weight for _, weight in self.evaluation_opponents), 6)

    @property
    def evaluation_opponent_ids(self) -> tuple[str, ...]:
        return tuple(item[0] for item in self.evaluation_opponents)

    @property
    def lexicase_case_ids(self) -> tuple[str, ...]:
        return (
            ("allinbot", "mayari", "coac", "tma", *SELF_PLAY_CASES[:6])
            if self.evaluation_mode == "self_play"
            else LEXICASE_CASES
        )


def _parse_evaluation_opponents(value: object) -> tuple[tuple[str, float], ...]:
    if not isinstance(value, list | tuple):
        raise ValueError("evaluation_opponents must be a list of {id, weight} mappings.")
    parsed: list[tuple[str, float]] = []
    for item in value:
        if isinstance(item, dict):
            opponent_id = str(item.get("id", ""))
            weight = float(item.get("weight"))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            opponent_id, weight = str(item[0]), float(item[1])
        else:
            raise ValueError("Each evaluation opponent must contain id and weight.")
        if not opponent_id:
            raise ValueError("Evaluation opponent id must not be empty.")
        parsed.append((opponent_id, weight))
    return tuple(parsed)


def _parse_prompt_files(
    value: object,
    base_dir: Path,
    field_name: str,
    *,
    allow_empty: bool = False,
) -> tuple[Path, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of prompt file paths.")
    paths: list[Path] = []
    for item in value:
        path = Path(str(item)).expanduser()
        path = path.resolve() if path.is_absolute() else (base_dir / path).resolve()
        if path.suffix != ".txt":
            raise ValueError(f"{field_name} entries must be .txt files: {path}")
        if not path.is_file():
            raise ValueError(f"{field_name} prompt file does not exist: {path}")
        if not allow_empty and not path.read_text(encoding="utf-8").strip():
            raise ValueError(f"{field_name} prompt file must not be empty: {path}")
        paths.append(path)
    return tuple(paths)


def _parse_wmr_interval(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("framework.weakest_matchup_repair_interval must be a non-negative integer.")
    return value


def _parse_framework_gpt_initial_candidates(value: object) -> int:
    """Parse a strictly integral bounded initial-selection count."""

    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("framework.gpt_initial_candidates must be an integer.")
    return value


def _parse_framework_initial_genomes(
    value: object,
) -> tuple[tuple[tuple[str, Any], ...], ...]:
    """Parse immutable complete genomes; slot-domain validation needs the bundle."""

    if not isinstance(value, (list, tuple)):
        raise ValueError("framework.initial_genomes must be a list of mappings.")
    genomes: list[tuple[tuple[str, Any], ...]] = []
    for index, genome in enumerate(value):
        if not isinstance(genome, dict) or any(not isinstance(key, str) for key in genome):
            raise ValueError(
                f"framework.initial_genomes[{index}] must be a mapping with string slot IDs."
            )
        try:
            ordered = tuple(sorted(genome.items()))
            json.dumps(dict(ordered), ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"framework.initial_genomes[{index}] must contain JSON scalar values."
            ) from exc
        genomes.append(ordered)
    return tuple(genomes)


def _parse_framework_bundle(
    value: object,
    base_dir: Path,
    *,
    required: bool,
) -> tuple[Path | None, str | None, str | None]:
    if not required:
        if value is not None:
            raise ValueError(
                "framework is supported only when "
                "java_materialization_mode=framework_slots."
            )
        return None, None, None
    if not isinstance(value, dict):
        raise ValueError(
            "framework_slots requires a framework mapping with design_brief or bundle_path."
        )
    unknown = sorted(
        set(value).difference({
            "bundle_path", "bundle_version", "bundle_sha256", "evolution_mode",
            "coach_offspring_probability", "gpt_initial_candidates", "qwen_initial_candidates", "initial_genomes", "bootstrap_backend", "initial_strategy_mode",
            "bootstrap_scope", "bootstrap_max_attempts", "design_brief", "model",
            "weakest_matchup_repair_interval", "weakest_matchup_repair_variant",
        })
    )
    if unknown:
        raise ValueError(
            "Unknown framework configuration fields: " + ", ".join(unknown)
        )
    raw_path = value.get("bundle_path")
    if raw_path is None and "design_brief" in value:
        if value.get("bundle_version") is not None or value.get("bundle_sha256") is not None:
            raise ValueError("framework bundle identity requires framework.bundle_path.")
        return None, None, None
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("framework.bundle_path is required.")
    path = Path(raw_path).expanduser()
    path = path.resolve() if path.is_absolute() else (base_dir / path).resolve()
    configured_version = value.get("bundle_version")
    configured_sha256 = value.get("bundle_sha256")
    version, digest = _validate_framework_bundle(
        path,
        expected_version=(
            None if configured_version is None else str(configured_version)
        ),
        expected_sha256=(
            None if configured_sha256 is None else str(configured_sha256)
        ),
    )
    return path, version, digest


def _validate_framework_bundle(
    path: Path,
    *,
    expected_version: str | None,
    expected_sha256: str | None,
) -> tuple[str, str]:
    if not path.is_file():
        raise ValueError(f"framework.bundle_path does not exist or is not a file: {path}")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise ValueError(
            "framework.bundle_sha256 does not match the exact bundle bytes: "
            f"expected {expected_sha256}, got {digest}."
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"framework.bundle_path must contain UTF-8 JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError("framework bundle must contain a JSON object.")
    version = payload.get("schema_version")
    if version != FRAMEWORK_BUNDLE_VERSION:
        raise ValueError(f"Unsupported framework bundle version: {version!r}.")
    try:
        bundle = validate_framework_bundle(payload)
    except ValueError as exc:
        raise ValueError(f"Invalid framework bundle {path}: {exc}") from exc
    if expected_version is not None and expected_version != version:
        raise ValueError(
            "framework.bundle_version does not match the bundle schema_version: "
            f"expected {expected_version!r}, got {version!r}."
        )
    if bundle.schema_version != version:
        raise ValueError("Validated framework bundle version mismatch.")
    return str(version), digest


def _parse_model(
    value: object,
    base_dir: Path,
    *,
    field_name: str = "model",
) -> ModelConfig:
    if value is None:
        return ModelConfig()
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be a mapping.")

    obsolete = sorted({"gpu_layers", "threads", "parallel"}.intersection(value))
    if obsolete:
        raise ValueError(f"Obsolete {field_name} runtime controls are not supported: " + ", ".join(obsolete))

    raw_additional_endpoints = value.get("additional_endpoints", ())
    if not isinstance(raw_additional_endpoints, (list, tuple)):
        raise ValueError(f"{field_name}.additional_endpoints must be a list.")
    additional_endpoints: list[LLMEndpoint] = []
    for index, endpoint in enumerate(raw_additional_endpoints):
        if not isinstance(endpoint, dict):
            raise ValueError(
                f"{field_name}.additional_endpoints[{index}] must be a mapping."
            )
        unknown = sorted(set(endpoint).difference({"base_url", "model"}))
        if unknown:
            raise ValueError(
                f"Unknown {field_name}.additional_endpoints[{index}] fields: "
                + ", ".join(unknown)
            )
        try:
            additional_endpoints.append(
                LLMEndpoint(
                    base_url=str(endpoint.get("base_url", "")).strip(),
                    model=str(endpoint.get("model", "")).strip(),
                )
            )
        except ValueError as exc:
            raise ValueError(
                f"Invalid {field_name}.additional_endpoints[{index}]: {exc}"
            ) from exc

    def path_value(key: str) -> Path | None:
        raw = value.get(key)
        if raw in (None, ""):
            return None
        path = Path(str(raw)).expanduser()
        return path.resolve() if path.is_absolute() else (base_dir / path).resolve()

    try:
        result = ModelConfig(
            name=str(value.get("name", "")).strip(),
            path=path_value("path"),
            llama_server=path_value("llama_server"),
            host=str(value.get("host", "127.0.0.1")).strip(),
            port=int(value.get("port", 8080)),
            context_size=int(value.get("context_size", 32768)),
            batch_size=int(value.get("batch_size", 512)),
            startup_timeout_seconds=float(value.get("startup_timeout_seconds", 180)),
            health_timeout_seconds=float(value.get("health_timeout_seconds", 5)),
            additional_endpoints=tuple(additional_endpoints),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field_name} configuration: {exc}") from exc
    result.validate()
    return result


def _model_mapping(model: ModelConfig) -> dict[str, object]:
    mapping: dict[str, object] = {
        "name": model.name,
        "path": None if model.path is None else str(model.path),
        "llama_server": None if model.llama_server is None else str(model.llama_server),
        "host": model.host,
        "port": model.port,
        "context_size": model.context_size,
        "batch_size": model.batch_size,
        "startup_timeout_seconds": model.startup_timeout_seconds,
        "health_timeout_seconds": model.health_timeout_seconds,
    }
    if model.additional_endpoints:
        mapping["additional_endpoints"] = [
            {"base_url": endpoint.base_url, "model": endpoint.model}
            for endpoint in model.additional_endpoints
        ]
    return mapping


def _parse_evaluation_maps(
    value: object,
    *,
    default_tick_limit: int,
) -> tuple[tuple[str, ...], tuple[int, ...]]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("evaluation.maps must be a list of paths or {path, tick_limit} mappings.")
    paths: list[str] = []
    tick_limits: list[int] = []
    for item in value:
        if isinstance(item, dict):
            path_value = item.get("path")
            tick_limit_value = item.get("tick_limit", default_tick_limit)
        else:
            path_value = item
            tick_limit_value = default_tick_limit
        path = str(path_value or "").strip()
        if not path:
            raise ValueError("evaluation map paths must not be empty.")
        try:
            tick_limit = int(tick_limit_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"evaluation map tick_limit must be an integer: {path}") from exc
        paths.append(path)
        tick_limits.append(tick_limit)
    return tuple(paths), tuple(tick_limits)

def _parse_unit_material_values(value: object) -> tuple[tuple[str, float], ...]:
    resolved = dict(DEFAULT_UNIT_MATERIAL_VALUES)
    if value is None:
        return tuple(resolved.items())
    if not isinstance(value, dict):
        raise ValueError("unit_material_values must be a mapping.")
    resolved.update({str(name): float(cost) for name, cost in value.items()})
    return tuple(sorted(resolved.items()))


def _repository_path(value: object | None, default: Path) -> Path:
    if value is None:
        return default
    path = Path(str(value))
    return path if path.is_absolute() else DEFAULT_AGENT_TEMPLATE_PATH.parents[2] / path
