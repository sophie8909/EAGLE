"""Resume the canonical EA from the latest surviving-population snapshot."""
from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import yaml

from eagle.config import (
    DSL_EVOLUTION_PROTOCOL,
    EVOLUTION_PROTOCOL,
    FRAMEWORK_BUNDLE_VERSION,
    FRAMEWORK_SLOTS_EVOLUTION_PROTOCOL,
    JAVA_COMPILER_VERSION,
    STRATEGY_POLICY_FORMAT,
    ExperimentConfig,
)
from eagle.candidate import FRAMEWORK_SLOTS_MATERIALIZATION_VERSION
from eagle.strategy_dsl import normalize_strategy_dsl
from eagle.evaluation.compiler import require_java_toolchain
from eagle.evaluation.opponents import preflight_evaluation_opponents
from eagle.evaluation.round_states import require_buffered_round_states
from eagle.run_artifacts import (
    FRAMEWORK_BUNDLE_ARTIFACT,
    RUN_SCHEMA_VERSION,
    RESUME_ARCHIVE_PATHS,
    has_framework_startup_checkpoint,
    has_startup_checkpoint,
    load_aos_state,
    load_error_memory,
    load_manifest,
    load_resume_population,
    mark_run_failed,
    mark_run_interrupted,
    mark_run_started,
)
from eagle.evolution.checkpoints import CandidateCheckpoints
from eagle.evolution.generation import stagnation_stop_reason
from eagle.evolution.loop import SearchResult, continue_search, finish_search
from eagle.strategy_diversity import (
    ensure_strategy_archive,
    update_strategy_archive,
)
from eagle.operators.selection import best_candidate
from eagle.evolution.runtime import build_search_runtime
from eagle.self_play import (
    load_self_play_snapshot,
)


def resume_search(
    config: ExperimentConfig | None = None,
    *,
    config_path: Path | None = None,
    run_dir: Path,
    mock: bool = False,
    llm_server_port: int | None = None,
    llm_server_url: str | None = None,
) -> SearchResult:
    """Continue from committed generations and eligible candidate checkpoints."""

    persisted = load_resume_config(run_dir)
    if config is not None:
        validate_resume_config(config, persisted, mock=mock)
    config = replace(persisted, llm_server_port=llm_server_port, llm_server_url=llm_server_url)
    try:
        mark_run_started(run_dir)
        return _resume_search_impl(
            config,
            config_path=config_path,
            run_dir=run_dir,
            mock=mock,
        )
    except KeyboardInterrupt:
        mark_run_interrupted(run_dir)
        raise
    except Exception as exc:
        mark_run_failed(run_dir, exc)
        raise


def load_resume_config(run_dir: Path) -> ExperimentConfig:
    """Load the immutable experiment definition owned by a run."""

    run_config_path = run_dir / "config.yaml"
    if not run_config_path.is_file():
        raise ValueError(f"Resume run has no canonical config.yaml: {run_dir}")
    payload = yaml.safe_load(run_config_path.read_text(encoding="utf-8"))
    mode = payload.get("java_materialization_mode", "llm") if isinstance(payload, dict) else None
    evaluation = payload.get("evaluation") if isinstance(payload, dict) else None
    evaluation = evaluation if isinstance(evaluation, dict) else {}
    if evaluation.get("mode", "fixed_roster") == "self_play" and (
        evaluation.get("self_play_pool_policy") != "tournament-v1"
    ):
        raise ValueError(
            "Cannot resume this self-play run without the explicit "
            "evaluation.self_play_pool_policy: tournament-v1 marker; its opponent "
            "pool policy is historical or unsupported. Start a new run."
        )
    expected_protocol = (
        DSL_EVOLUTION_PROTOCOL
        if mode == "deterministic_dsl"
        else FRAMEWORK_SLOTS_EVOLUTION_PROTOCOL
        if mode == "framework_slots"
        else EVOLUTION_PROTOCOL
    )
    if (
        not isinstance(payload, dict)
        or payload.get("evolution_protocol") != expected_protocol
        or (
            mode != "framework_slots"
            and payload.get("strategy_policy_format") != STRATEGY_POLICY_FORMAT
        )
    ):
        raise ValueError("Resume requires the DSL/pre-crossover evolution protocol; start a new run for legacy experiments.")
    if mode == "deterministic_dsl" and payload.get("java_compiler_version") != JAVA_COMPILER_VERSION:
        raise ValueError("Resume requires a known explicit Java compiler version.")
    if mode == "framework_slots":
        framework = payload.get("framework")
        frozen_path = (run_dir / FRAMEWORK_BUNDLE_ARTIFACT).resolve()
        if (
            payload.get("java_compiler_version") != FRAMEWORK_SLOTS_MATERIALIZATION_VERSION
            or not isinstance(framework, dict)
            or framework.get("bundle_version") != FRAMEWORK_BUNDLE_VERSION
            or Path(str(framework.get("bundle_path") or "")).resolve() != frozen_path
        ):
            raise ValueError("Resume requires the frozen framework_slots bundle and protocol.")
    manifest_path = run_dir / "manifest.json"
    if mode == "framework_slots" and not manifest_path.is_file():
        raise ValueError("Resume framework_slots run has no canonical manifest.json.")
    persisted_config = ExperimentConfig.from_file(run_config_path)
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("self_play_survivor_policy", "diversity_control") != persisted_config.self_play_survivor_policy:
            raise ValueError("Resume config/manifest self-play survivor policy mismatch.")
        if manifest.get("resume_checkpoint_mode", "auto") != persisted_config.resume_checkpoint_mode:
            raise ValueError("Resume checkpoint mode differs from the run manifest.")
        if manifest.get("stagnation_mode", "population") != persisted_config.stagnation_mode:
            raise ValueError("Resume config/manifest stagnation mode mismatch.")
        manifest_protocol = manifest.get("evolution_protocol")
        protocol_mismatch = (
            manifest_protocol != payload.get("evolution_protocol")
            if mode == "deterministic_dsl" or manifest_protocol is not None
            else False
        )
        if manifest.get("java_materialization_mode", "llm") != mode or protocol_mismatch:
            raise ValueError("Resume config/manifest materialization protocol mismatch.")
        if mode == "deterministic_dsl" and manifest.get("java_compiler_version") != payload.get("java_compiler_version"):
            raise ValueError("Resume config/manifest Java compiler version mismatch.")
        if mode == "framework_slots":
            if manifest.get("schema_version") != RUN_SCHEMA_VERSION:
                raise ValueError("Resume framework_slots run has an unsupported manifest schema.")
            framework = payload["framework"]
            if manifest.get("framework_evolution_mode", "local") != framework.get("evolution_mode", "local"):
                raise ValueError("Resume config/manifest framework evolution mode mismatch.")
            if manifest.get("framework_weakest_matchup_repair_interval", 0) != (
                persisted_config.framework_weakest_matchup_repair_interval
            ):
                raise ValueError("Resume config/manifest weakest matchup repair interval mismatch.")
            if manifest.get("framework_weakest_matchup_repair_variant", "full") != (
                persisted_config.framework_weakest_matchup_repair_variant
            ):
                raise ValueError("Resume config/manifest weakest matchup repair variant mismatch.")
            if manifest.get("framework_coach_offspring_probability") != framework.get("coach_offspring_probability"):
                raise ValueError("Resume config/manifest framework Coach offspring probability mismatch.")
            if manifest.get("framework_initial_strategy_mode", "authored") != framework.get("initial_strategy_mode", "authored"):
                raise ValueError("Resume config/manifest framework initial strategy mode mismatch.")
            if manifest.get("framework_gpt_initial_candidates", 0) != framework.get(
                "gpt_initial_candidates", 0
            ):
                raise ValueError(
                    "Resume config/manifest framework GPT initial candidate count mismatch."
                )
            if manifest.get("framework_qwen_initial_candidates", 0) != framework.get(
                "qwen_initial_candidates", 0
            ):
                raise ValueError(
                    "Resume config/manifest framework Qwen initial candidate count mismatch."
                )
            if manifest.get("framework_initial_genome_count", 0) != persisted_config.framework_initial_genome_count:
                raise ValueError(
                    "Resume config/manifest framework initial genome count mismatch."
                )
            manifest_initial_genomes_sha256 = manifest.get(
                "framework_initial_genomes_sha256"
            )
            if (
                manifest_initial_genomes_sha256 is None
                and persisted_config.framework_initial_genome_count
            ) or (
                manifest_initial_genomes_sha256 is not None
                and manifest_initial_genomes_sha256
                != persisted_config.framework_initial_genomes_sha256
            ):
                raise ValueError(
                    "Resume config/manifest framework initial genome hash mismatch."
                )
            if manifest.get("framework_bootstrap_scope", "run") != framework.get(
                "bootstrap_scope", "run"
            ):
                raise ValueError(
                    "Resume config/manifest framework bootstrap scope mismatch."
                )
            if manifest.get("framework_bootstrap_max_attempts", 3) != framework.get(
                "bootstrap_max_attempts", 3
            ):
                raise ValueError(
                    "Resume config/manifest framework bootstrap attempt limit mismatch."
                )
            framework_fences = (
                ("java_compiler_version", payload.get("java_compiler_version")),
                ("framework_bundle_version", framework.get("bundle_version")),
                ("framework_bundle_sha256", framework.get("bundle_sha256")),
                ("framework_bundle_artifact", FRAMEWORK_BUNDLE_ARTIFACT),
            )
            for key, expected in framework_fences:
                if manifest.get(key) != expected:
                    raise ValueError(
                        f"Resume config/manifest framework bundle mismatch: {key}."
                    )
    return persisted_config


def _resume_search_impl(
    config: ExperimentConfig,
    *,
    config_path: Path | None,
    run_dir: Path,
    mock: bool = False,
) -> SearchResult:
    config.validate()
    if config.evaluation_mode == "fixed_roster":
        preflight_evaluation_opponents(config, mock=mock)
    elif not mock:
        require_buffered_round_states(config.microrts_dir)
    manifest = load_manifest(run_dir)
    latest_generation = manifest.get("latest_generation")
    if not mock and manifest.get("status") != "complete" and (
        latest_generation is None or int(latest_generation) < config.generations
    ):
        require_java_toolchain()
    if latest_generation is None:
        if not has_startup_checkpoint(run_dir, manifest=manifest):
            raise ValueError(f"Run has no completed generation to resume: {run_dir}")
        if has_framework_startup_checkpoint(run_dir, manifest=manifest):
            print("Framework bootstrap: resuming frozen checkpoint without provider call", flush=True)
        else:
            print("Generation 0: resuming startup checkpoint", flush=True)
        checkpoints = CandidateCheckpoints.for_generation(config, run_dir.resolve(), 0, mock=mock)
        _restore_startup_checkpoint(run_dir, checkpoints=checkpoints)
        from eagle.evolution.search import run_generation_zero

        return run_generation_zero(config, run_dir=run_dir, mock=mock)
    completed_generation, population = load_resume_population(run_dir)
    from eagle.framework_versions import config_for_population

    config = config_for_population(config, run_dir, population)
    for candidate in population:
        if candidate.java_materialization_mode != config.java_materialization_mode:
            raise ValueError("Resume candidate materialization mode does not match the run.")
        if config.java_materialization_mode == "deterministic_dsl" and candidate.java_compiler_version != config.java_compiler_version:
            raise ValueError("Resume candidate compiler version does not match the run.")
        if config.java_materialization_mode == "framework_slots":
            if candidate.java_compiler_version != config.java_compiler_version:
                raise ValueError("Resume candidate framework materialization version does not match the run.")
            if candidate.framework_bundle_sha256 != config.framework_bundle_sha256:
                raise ValueError("Resume candidate framework bundle hash does not match the run.")
        if config.java_materialization_mode == "deterministic_dsl":
            import hashlib
            from eagle.generation.agent_template import JavaTemplatePaths, load_java_template
            evidence_path = run_dir / "candidates" / candidate.id / "generation" / "compiler_evidence.json"
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            scaffold_hash = hashlib.sha256(load_java_template(JavaTemplatePaths(config.agent_template_path)).encode("utf-8")).hexdigest()
            if evidence.get("scaffold_sha256") != scaffold_hash:
                raise ValueError("Resume deterministic scaffold hash differs from recorded compiler evidence.")
        if config.java_materialization_mode != "framework_slots":
            normalize_strategy_dsl(candidate.strategy_prompt, max_chars=config.max_prompt_chars)
    checkpoints = CandidateCheckpoints.for_generation(config, run_dir.resolve(), completed_generation + 1, mock=mock)
    _restore_completed_generation(run_dir, completed_generation, checkpoints=checkpoints)
    ensure_strategy_archive(run_dir)
    # Backfill the archive from the surviving snapshot when resuming a run
    # created before strategy_archive.json existed.  Older candidates retain
    # the explicit ``unknown`` fallback and are not inferred from prompt text.
    update_strategy_archive(run_dir, population)
    if manifest.get("status") == "complete":
        best = best_candidate(population)
        return SearchResult(run_dir, population, best, completed_generation, manifest.get("stop_reason"))
    snapshot_path = run_dir / "generations" / f"generation_{completed_generation:04d}.json"
    checkpoint = json.loads(snapshot_path.read_text(encoding="utf-8"))
    stagnation = int(checkpoint.get("stagnation_count", 0))
    stop_reason = stagnation_stop_reason(config, stagnation)
    if stop_reason is not None or completed_generation >= config.generations:
        return finish_search(config, run_dir, population, completed_generation, mock=mock, stop_reason=stop_reason)

    candidates_dir = run_dir / "candidates"
    generated_agents_dir = run_dir / "generated_agents"
    classes_dir = run_dir / "classes"
    for directory in (candidates_dir, generated_agents_dir, classes_dir):
        directory.mkdir(parents=True, exist_ok=True)
    runtime = build_search_runtime(
        config,
        mock=mock,
        run_dir=run_dir,
        candidates_dir=candidates_dir,
        controller_state=load_aos_state(run_dir),
    )
    error_memory = load_error_memory(run_dir)
    self_play_opponent_snapshot = (
        load_self_play_snapshot(
            run_dir,
            completed_generation=completed_generation,
            config=config,
        )
        if config.evaluation_mode == "self_play"
        else None
    )

    return continue_search(
        config=config,
        run_dir=run_dir,
        run_id=run_dir.name,
        runtime=runtime,
        population=population,
        completed_generation=completed_generation,
        stagnation_count=stagnation,
        stagnation_best_game_performance=checkpoint.get("stagnation_best_game_performance"),
        error_memory=error_memory,
        self_play_opponent_snapshot=self_play_opponent_snapshot,
        mock=mock,
    )


def _restore_startup_checkpoint(run_dir: Path, *, checkpoints: CandidateCheckpoints | None) -> None:
    """Archive partial generation-zero work and retain committed candidate work."""

    run_root = run_dir.resolve()
    pending: list[Path] = []
    for root_name in (
        "candidates",
        "generated_agents",
        "classes",
        "generations",
        "initialization",
        "llm_logs",
        "final_test",
    ):
        root = run_root / root_name
        if root.is_dir():
            pending.extend(sorted(root.iterdir()))
    archives_root = run_root / "archives"
    if archives_root.is_dir():
        pending.extend(
            path
            for path in sorted(archives_root.iterdir())
            if path.name != "interrupted_work"
        )
    timing_path = run_root / "timing.jsonl"
    if checkpoints is None and timing_path.is_file() and timing_path.stat().st_size:
        pending.append(timing_path)
    if checkpoints is not None:
        pending = checkpoints.uncommitted_paths(pending)
    if not pending:
        return

    interrupted_root = run_root / "archives" / "interrupted_work"
    attempt = 1
    while (interrupted_root / f"startup_attempt_{attempt:04d}").exists():
        attempt += 1
    archive_root = interrupted_root / f"startup_attempt_{attempt:04d}"
    for source in pending:
        resolved = source.resolve()
        destination = archive_root / source.relative_to(run_root)
        if (
            not resolved.is_relative_to(run_root)
            or not destination.resolve().is_relative_to(run_root)
        ):
            raise ValueError(f"Interrupted artifact escapes the run directory: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)
    timing_path.touch(exist_ok=True)
    print(
        "Archived partial generation-0 work "
        f"at {archive_root.relative_to(run_root)}",
        flush=True,
    )


def validate_resume_config(
    config: ExperimentConfig,
    persisted: ExperimentConfig,
    *,
    mock: bool = False,
    allow_experiment_name_alias: bool = False,
) -> None:
    run_mapping = persisted.to_mapping(mock=False)
    requested_mapping = config.to_mapping(mock=mock)
    # The benchmark runs after search and uses the run's persisted settings.
    for mapping in (run_mapping, requested_mapping):
        mapping["evaluation"].pop("final_test_games_per_side")
    if (
        persisted.java_materialization_mode == "framework_slots"
        and config.java_materialization_mode == "framework_slots"
        and (
            persisted.framework_bundle_sha256 == config.framework_bundle_sha256
            or (
                config.framework_bundle_path is None
                and config.framework_design_brief is not None
                and config.framework_design_brief == persisted.framework_design_brief
                and config.framework_model == persisted.framework_model
            )
        )
    ):
        # Bind the original input to its run-owned bundle without regenerating it.
        # Explicit bundles require equal hashes; startup designs require equal brief/model.
        requested_framework = requested_mapping.get("framework")
        run_framework = run_mapping.get("framework")
        if isinstance(requested_framework, dict) and isinstance(run_framework, dict):
            for key in ("bundle_path", "bundle_version", "bundle_sha256"):
                requested_framework[key] = run_framework.get(key)
    if allow_experiment_name_alias:
        # A folder resume is already bound by the exact config-filename-to-run
        # entry in experiment.yaml.  The human-readable experiment name is
        # metadata and may be corrected without changing the immutable run
        # definition used for continued execution.
        run_mapping.pop("experiment_name", None)
        requested_mapping.pop("experiment_name", None)
    mismatches = _mapping_differences(run_mapping, requested_mapping)
    if mismatches:
        raise ValueError("Resume config does not match the run: " + "; ".join(mismatches))


def _mapping_differences(run_value, requested_value, prefix: str = "") -> list[str]:
    if isinstance(run_value, dict) and isinstance(requested_value, dict):
        differences: list[str] = []
        for key in sorted(set(run_value) | set(requested_value)):
            path = f"{prefix}.{key}" if prefix else str(key)
            differences.extend(
                _mapping_differences(run_value.get(key), requested_value.get(key), path)
            )
        return differences
    if run_value == requested_value:
        return []
    return [f"{prefix}: run={run_value!r}, config={requested_value!r}"]


def _restore_completed_generation(
    run_dir: Path, generation: int, *, checkpoints: CandidateCheckpoints | None = None,
) -> None:
    """Preserve unfinished work before replaying its stable task identities."""
    run_root = run_dir.resolve()
    snapshot = json.loads((run_root / "generations" / f"generation_{generation:04d}.json").read_text(encoding="utf-8"))
    pending: list[Path] = []
    for root_name in ("candidates", "generated_agents", "classes", "classes/.generation_attempts"):
        root = run_root / root_name
        for path in sorted(root.glob("gen_*")):
            match = re.match(r"gen_(\d+)_", path.name)
            if match and int(match.group(1)) > generation:
                pending.append(path)
    for path in sorted((run_root / "generations").glob("generation_*")):
        match = re.match(r"generation_(\d+)", path.name)
        if match and int(match.group(1)) > generation:
            pending.append(path)
    for path in sorted((run_root / "archives/opponent_pool_tournaments").glob("generation_*")):
        match = re.fullmatch(r"generation_(\d+)", path.name)
        if match and int(match.group(1)) > generation:
            pending.append(path)
    archived_logs: dict[Path, dict] = {}
    for path in sorted((run_root / "llm_logs").glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        candidate_match = re.match(r"gen_(\d+)_", str(payload.get("candidate_id") or ""))
        log_generation = payload.get("generation")
        if (candidate_match and int(candidate_match.group(1)) > generation) or (
            log_generation is not None and int(log_generation) > generation
        ):
            pending.append(path)
            archived_logs[path] = payload
    archives = snapshot.get("resume_archives")
    if isinstance(archives, dict):
        for name in RESUME_ARCHIVE_PATHS:
            path = run_root / name
            if name in archives and path.is_file() and path.read_text(encoding="utf-8") != archives[name]:
                pending.append(path)
    if checkpoints is not None:
        pending = checkpoints.uncommitted_paths(pending)
    if pending:
        archive_root = run_root / "archives" / "interrupted_work"
        attempt = 1
        while (archive_root / f"attempt_{attempt:04d}").exists():
            attempt += 1
        archive_root = archive_root / f"attempt_{attempt:04d}"
        moved_roots = [source.relative_to(run_root).as_posix() for source in pending]
        for source in pending:
            resolved = source.resolve()
            destination = archive_root / source.relative_to(run_root)
            if not resolved.is_relative_to(run_root) or not destination.resolve().is_relative_to(run_root):
                raise ValueError(f"Interrupted artifact escapes the run directory: {source}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.rename(destination)
            if source in archived_logs:
                payload = archived_logs[source]
                refs = payload.get("artifact_refs")
                if isinstance(refs, dict):
                    prefix = archive_root.relative_to(run_root).as_posix()
                    payload["artifact_refs"] = {
                        key: f"{prefix}/{value}" if isinstance(value, str) and any(
                            value == root or value.startswith(root + "/") for root in moved_roots
                        ) else value
                        for key, value in refs.items()
                    }
                    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if isinstance(archives, dict):
        for name in RESUME_ARCHIVE_PATHS:
            value = archives.get(name)
            if value is not None:
                path = run_root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value, encoding="utf-8")
