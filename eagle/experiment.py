"""Experiment lifecycle with owned local or already-running LLM endpoints."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import yaml

from eagle.config import (
    ExperimentConfig, WMR_LITE_COMPARISON_NAMES, normalize_llm_server_url, validate_llm_server_port,
)
from eagle.runtime import RuntimeManager, runtime_config_from_experiment
from eagle.experiment_index import (
    EXPERIMENT_INDEX_SCHEMA_VERSION,
    decode_experiment_run_index,
    is_experiment_run_index,
)
from eagle.final_test import (
    SUPPORTED_FINAL_TEST_SCHEMA_VERSIONS,
    main as final_test_main,
)
from eagle.evolution.resume import load_resume_config, resume_search, validate_resume_config
from eagle.run_artifacts import has_framework_startup_checkpoint, has_startup_checkpoint, load_manifest
from eagle.evolution.loop import SearchResult
from eagle.evolution.search import run_search


def resolve_experiment_configs(path: str | Path) -> list[Path]:
    """Resolve a config directory or YAML path into a deterministic list."""

    selected = Path(path).expanduser().resolve()
    if selected.is_dir():
        config_paths = sorted(
            candidate for candidate in selected.iterdir()
            if candidate.is_file() and candidate.suffix.lower() in {".yaml", ".yml"}
            and not is_experiment_run_index(candidate)
        )
        if not config_paths:
            raise ValueError(f"no YAML configs found in directory: {selected}")
        return config_paths

    if not selected.is_file():
        raise ValueError(f"Experiment config is missing: {selected}.")

    if selected.suffix.lower() not in {".yaml", ".yml"}:
        raise ValueError(f"Experiment config must be YAML: {selected}")

    return [selected]


def _run_index_path(selected: Path) -> Path | None:
    """Choose the folder-owned run index without overwriting a legacy config."""

    if not selected.is_dir():
        return None
    path = selected / "experiment.yaml"
    if path.exists() and not is_experiment_run_index(path):
        return None
    return path


def _write_experiment_run_index(index_path: Path, entries: dict[str, list[str]]) -> None:
    temporary = index_path.with_name(index_path.name + ".tmp")
    temporary.write_text(
        yaml.safe_dump(
            {"schema_version": EXPERIMENT_INDEX_SCHEMA_VERSION, "runs": dict(sorted(entries.items()))},
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    temporary.replace(index_path)


def _initialize_experiment_run_index(index_path: Path) -> None:
    """Start a fresh index for the selected directory batch."""

    _write_experiment_run_index(index_path, {})


def _record_experiment_run(
    index_path: Path, config_name: str, run_dir: Path, replicate_index: int,
) -> None:
    """Atomically record one replicate; repeated callbacks update the same slot."""

    entries = decode_experiment_run_index(
        yaml.safe_load(index_path.read_text(encoding="utf-8")), index_path,
    )
    run_dirs = entries.setdefault(config_name, [])
    if not 0 <= replicate_index <= len(run_dirs):
        raise ValueError(f"Experiment run index has a missing replicate: {config_name}[{replicate_index}]")
    folder = str(run_dir.resolve())
    if replicate_index == len(run_dirs):
        run_dirs.append(folder)
    else:
        run_dirs[replicate_index] = folder
    _write_experiment_run_index(index_path, entries)


def _load_experiment_run_index(config_dir: Path) -> dict[str, list[Path]]:
    """Load ordered replicate paths, accepting legacy single-run indices."""

    index_path = config_dir / "experiment.yaml"
    if not index_path.is_file() or not is_experiment_run_index(index_path):
        raise ValueError(
            "Folder resume requires a generated experiment.yaml run index: "
            f"{index_path}"
        )
    payload = decode_experiment_run_index(
        yaml.safe_load(index_path.read_text(encoding="utf-8")), index_path,
    )
    entries: dict[str, list[Path]] = {}
    for config_name, folders in payload.items():
        entries[config_name] = []
        for folder in folders:
            run_dir = Path(folder).expanduser()
            if not run_dir.is_absolute():
                raise ValueError(
                    f"Experiment run index entry must be absolute: {config_name}={folder}"
                )
            entries[config_name].append(run_dir.resolve())
    return entries


def _search_run_is_complete(run_dir: Path) -> bool:
    """Return whether the evolutionary portion of an indexed run is complete."""

    return str(load_manifest(run_dir).get("status") or "") == "complete"


def _final_test_is_complete(run_dir: Path) -> bool:
    """Recognize only a fully written canonical final-test summary."""

    path = run_dir / "final_test" / "final_test_summary.json"
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("schema_version") in SUPPORTED_FINAL_TEST_SCHEMA_VERSIONS
        and payload.get("final_test_valid") is not False
    )


def _batch_entry_is_complete(
    run_dir: Path,
    *,
    mock: bool,
    skip_final_test: bool,
) -> bool:
    if not _search_run_is_complete(run_dir):
        return False
    return mock or skip_final_test or _final_test_is_complete(run_dir)


def _run_final_test_if_eligible(
    runner: Callable[[list[str]], int],
    result: SearchResult,
    *,
    mock: bool,
    skip_final_test: bool,
) -> None:
    if mock or skip_final_test:
        return
    manifest_path = result.run_dir / "manifest.json"
    experiment_name = None
    if manifest_path.is_file():
        manifest = load_manifest(result.run_dir)
        if manifest.get("status") != "complete":
            print("Status: evolutionary run failed; skipping final test.")
            return
        experiment_name = manifest.get("experiment_name")
    print("Final test: evaluating the selected candidate", flush=True)
    status = runner(["--cross-generation", "--run-dir", str(result.run_dir)])
    if status:
        raise RuntimeError(f"Final test failed with exit code {status}.")
    if experiment_name in WMR_LITE_COMPARISON_NAMES:
        from eagle.analysis.experiment_dashboard import export

        repository_root = Path(__file__).resolve().parents[1]
        try:
            package = export(
                repository_root, [result.run_dir.parent.parent],
                {"experiment": experiment_name, "include_all_seeds": True},
            )
        except (OSError, ValueError) as exc:
            print(f"Result publication failed for {experiment_name}: {exc}", flush=True)
        else:
            print(f"Published results: {package['path']}", flush=True)


def resolve_experiment_config(path: str | Path) -> Path:
    """Resolve the folder-first interface to a single YAML document."""

    return resolve_experiment_configs(path)[0]


def _print_evolution_settings(config: ExperimentConfig) -> None:
    selection = "lexicase"
    if config.evaluation_mode == "self_play":
        selection = config.self_play_survivor_policy
    print(f"Survivor selection: {config.survivor_selection} {selection}")
    print(f"Reflection model: {config.active_primary_model.name}")
    if interval := config.framework_weakest_matchup_repair_interval:
        variant = "WMR-Lite" if config.framework_weakest_matchup_repair_variant == "lite" else "WMR"
        print(f"Evolution: local EA with {variant} LLM reflection every {interval} generations.")
    else:
        print(f"Generation model: {config.resolved_generation_model.name}")
        print(f"Reflection operator mode: {config.reflection_operator_mode.value}")


def _print_non_batch_output(
    *,
    config: ExperimentConfig,
    config_path: Path,
    completed_generation: int | None,
) -> None:
    print("EAGLE experiment")
    print(f"Run [1/1] random_seed={config.random_seed}")
    print(f"Experiment: {config.experiment_name}")
    _print_evolution_settings(config)
    print(f"Endpoint: {config.active_primary_model.base_url}")
    if not config.framework_weakest_matchup_repair_interval:
        kind = "initial" if config.reflection_operator_mode.adaptive else "fixed"
        print(f"Strategy {kind} probability: {config.strategy_reflection_probability:.2f}")
        print(f"Prompt {kind} probability: {config.prompt_reflection_probability:.2f}")
        print(f"Code {kind} probability: {config.code_reflection_probability:.2f}")
        print(f"AOS minimum probability: {config.aos_minimum_probability:.2f}")
    print(f"run_dir={config_path}")
    if completed_generation is not None:
        print(f"Generation {completed_generation}/{config.generations}: resuming from checkpoint", flush=True)


def _shares_framework_bootstrap(config: ExperimentConfig) -> bool:
    """Return whether inline framework generation is shared by this batch."""

    return (
        config.java_materialization_mode == "framework_slots"
        and config.framework_bootstrap_scope == "experiment"
    )


def _load_shared_framework_source(run_dir: Path) -> ExperimentConfig:
    frozen = load_resume_config(run_dir)
    if frozen.framework_bundle_path is None or frozen.framework_bundle_sha256 is None:
        raise RuntimeError("Shared framework bootstrap did not produce a frozen bundle.")
    return frozen


def _bind_shared_framework(
    config: ExperimentConfig,
    source: ExperimentConfig,
) -> ExperimentConfig:
    """Bind one run to the exact frozen initial bundle from the first seed."""

    return replace(
        config,
        framework_bundle_path=source.framework_bundle_path,
        framework_bundle_version=source.framework_bundle_version,
        framework_bundle_sha256=source.framework_bundle_sha256,
    )


def _print_batch_header(selected: Path, total: int) -> None:
    print(f"Experiment batch: {selected}")
    print(f"Configs: {total}")


@dataclass
class ExperimentOrchestrator:
    """Owner of config discovery, search, resume, and final-test ordering."""

    search_runner: Callable[..., SearchResult] = run_search
    resume_runner: Callable[..., SearchResult] = resume_search
    final_test_runner: Callable[[list[str]], int] = final_test_main

    def run(
        self,
        *,
        config_path: Path | None,
        resume_dir: Path | None = None,
        mock: bool = False,
        skip_final_test: bool = False,
        connect_only: bool = False,
        llm_server_port: int | None = None,
        llm_server_url: str | None = None,
    ) -> SearchResult:
        if llm_server_url is not None and llm_server_port is not None:
            raise ValueError("Specify either an LLM server URL or a port override.")
        llm_options = {}
        if llm_server_url is not None:
            normalize_llm_server_url(llm_server_url)
            llm_options["llm_server_url"] = llm_server_url
        elif llm_server_port is not None:
            validate_llm_server_port(llm_server_port)
            llm_options["llm_server_port"] = llm_server_port
        if llm_options and not connect_only:
            raise ValueError("An LLM server override requires --connect-only.")
        manager = None

        def ensure_runtime(config: ExperimentConfig) -> None:
            nonlocal manager
            if not mock and not connect_only and config.needs_managed_runtime:
                if manager is None:
                    manager = RuntimeManager()
                print(f"LLM server: checking {config.active_primary_model.name} runtime", flush=True)
                manager.ensure(runtime_config_from_experiment(config))
                print("LLM server: ready", flush=True)

        def resume_run(run_dir: Path) -> SearchResult:
            return self.resume_runner(None, run_dir=run_dir, mock=mock, **llm_options)

        try:
            return self._run(
                config_path=config_path, resume_dir=resume_dir, mock=mock,
                skip_final_test=skip_final_test, ensure_runtime=ensure_runtime,
                llm_options=llm_options, resume_run=resume_run,
            )
        finally:
            if manager is not None:
                manager.stop_owned()

    def _run(
        self, *, config_path: Path | None, resume_dir: Path | None,
        mock: bool, skip_final_test: bool,
        ensure_runtime: Callable[[ExperimentConfig], None],
        llm_options: dict[str, str | int], resume_run: Callable[[Path], SearchResult],
    ) -> SearchResult:
        if resume_dir is not None:
            resume_dir = resume_dir.expanduser().resolve()
            resume_index = resume_dir / "experiment.yaml"
            is_indexed_config_folder = (
                resume_dir.is_dir()
                and resume_index.is_file()
                and is_experiment_run_index(resume_index)
            )
            is_unindexed_config_folder = (
                resume_dir.is_dir()
                and not (resume_dir / "manifest.json").is_file()
                and not (resume_dir / "config.yaml").is_file()
            )
            if is_indexed_config_folder or is_unindexed_config_folder:
                return self._run_directory_resume(
                    resume_dir,
                    mock=mock,
                    skip_final_test=skip_final_test,
                    ensure_runtime=ensure_runtime,
                    llm_options=llm_options,
                    resume_run=resume_run,
                )
            persisted = load_resume_config(resume_dir)
            if config_path is not None:
                requested = ExperimentConfig.from_file(resolve_experiment_config(config_path))
                validate_resume_config(requested, persisted, mock=mock)
            config = replace(persisted, **llm_options)
            config.validate()
            manifest_path = resume_dir / "manifest.json"
            manifest = load_manifest(resume_dir) if manifest_path.is_file() else {}
            latest_generation = manifest.get("latest_generation")
            _print_non_batch_output(
                config=config,
                config_path=config_path or resume_dir / "config.yaml",
                completed_generation=latest_generation,
            )
            stopped_early = manifest.get("status") == "complete" and bool(manifest.get("stop_reason"))
            if not stopped_early and (latest_generation is None or int(latest_generation) < config.generations):
                ensure_runtime(config)
            result = resume_run(resume_dir)
            _run_final_test_if_eligible(
                self.final_test_runner,
                result,
                mock=mock,
                skip_final_test=skip_final_test,
            )
            return result

        if config_path is None:
            raise ValueError("A config path is required unless --resume is supplied.")
        config_paths = resolve_experiment_configs(config_path)
        run_index_path = _run_index_path(config_path.resolve())
        if run_index_path is not None:
            _initialize_experiment_run_index(run_index_path)
        _print_batch_header(config_path.resolve(), len(config_paths))

        last_result: SearchResult | None = None
        for index, resolved_path in enumerate(config_paths, start=1):
            print(f"\n[{index}/{len(config_paths)}] {resolved_path.name}")
            config = replace(ExperimentConfig.from_file(resolved_path), **llm_options)
            _print_evolution_settings(config)
            config.validate()
            shared_framework: ExperimentConfig | None = None
            for replicate_index, effective_seed in enumerate(config.seed_schedule):
                record_run = (
                    None
                    if run_index_path is None
                    else lambda run_dir, name=resolved_path.name, slot=replicate_index: _record_experiment_run(
                        run_index_path, name, run_dir, slot
                    )
                )
                run_config = replace(
                    config,
                    random_seed=effective_seed,
                )
                if shared_framework is not None:
                    run_config = _bind_shared_framework(run_config, shared_framework)
                print(
                    f"Run [{replicate_index + 1}/{config.total_runs}] "
                    f"random_seed={run_config.random_seed}",
                    flush=True,
                )
                ensure_runtime(run_config)
                result = self.search_runner(
                    run_config,
                    config_path=resolved_path,
                    mock=mock,
                    on_run_created=record_run,
                )
                if record_run is not None:
                    record_run(result.run_dir)
                if _shares_framework_bootstrap(config) and shared_framework is None:
                    shared_framework = _load_shared_framework_source(result.run_dir)
                last_result = result
                _run_final_test_if_eligible(
                    self.final_test_runner,
                    result,
                    mock=mock,
                    skip_final_test=skip_final_test,
                )
        if last_result is None:
            raise RuntimeError("No configs were executed.")
        print("Batch complete")
        return last_result

    def _run_directory_resume(
        self,
        config_dir: Path,
        *,
        mock: bool,
        skip_final_test: bool,
        ensure_runtime: Callable[[ExperimentConfig], None],
        llm_options: dict[str, str | int],
        resume_run: Callable[[Path], SearchResult],
    ) -> SearchResult:
        """Resume an interrupted folder batch, then run remaining configs."""

        discovered_paths = resolve_experiment_configs(config_dir)
        run_index_path = config_dir / "experiment.yaml"
        indexed_runs = _load_experiment_run_index(config_dir)
        jobs: list[tuple[Path, int, ExperimentConfig, Path | None]] = []
        shared_frameworks: dict[Path, ExperimentConfig] = {}
        for path in discovered_paths:
            config = replace(ExperimentConfig.from_file(path), **llm_options)
            config.validate()
            run_dirs = indexed_runs.get(path.name, [])
            if len(run_dirs) > config.total_runs:
                raise ValueError(f"Experiment run index exceeds configured replicates: {path.name}")
            for replicate_index, effective_seed in enumerate(config.seed_schedule):
                requested = replace(config, random_seed=effective_seed)
                indexed_run = run_dirs[replicate_index] if replicate_index < len(run_dirs) else None
                if indexed_run is not None:
                    persisted = load_resume_config(indexed_run)
                    validate_resume_config(
                        requested, persisted, mock=mock, allow_experiment_name_alias=True,
                    )
                    persisted.validate()
                    if (
                        replicate_index == 0
                        and _shares_framework_bootstrap(config)
                        and has_framework_startup_checkpoint(indexed_run)
                    ):
                        shared_frameworks[path.resolve()] = persisted
                jobs.append((path, replicate_index, requested, indexed_run))
        # Finish interrupted indexed runs before starting any missing replicate.
        jobs.sort(key=lambda job: not (
            job[3] is not None
            and not _batch_entry_is_complete(job[3], mock=mock, skip_final_test=skip_final_test)
        ))
        _print_batch_header(config_dir, len(discovered_paths))

        last_result: SearchResult | None = None
        last_known_run: Path | None = None


        for resolved_path, replicate_index, requested, indexed_run in jobs:
            print(f"\n{resolved_path.name}: Run [{replicate_index + 1}/{requested.total_runs}] "
                  f"random_seed={requested.random_seed}")
            record_run = lambda run_dir, name=resolved_path.name, slot=replicate_index: _record_experiment_run(
                run_index_path, name, run_dir, slot,
            )
            if indexed_run is not None:
                persisted = load_resume_config(indexed_run)
                last_known_run = indexed_run
                if _batch_entry_is_complete(
                    indexed_run, mock=mock, skip_final_test=skip_final_test,
                ):
                    print(f"Status: complete; skipping {indexed_run}")
                    continue
                manifest = load_manifest(indexed_run)
                search_complete = str(manifest.get("status") or "") == "complete"
                startup_checkpoint = has_startup_checkpoint(
                    indexed_run, manifest=manifest,
                )
                if (
                    not search_complete
                    and manifest.get("latest_generation") is None
                    and not startup_checkpoint
                ):
                    print("Status: interrupted before generation 0; creating a replacement run")
                    indexed_run = None
                else:
                    if startup_checkpoint and manifest.get("latest_generation") is None:
                        print(
                            "Status: resuming startup checkpoint "
                            f"before generation 0: {indexed_run}"
                        )
                    else:
                        print(f"Status: resuming {indexed_run}")
                    latest_generation = manifest.get("latest_generation")
                    if latest_generation is not None:
                        print(
                            f"Generation {latest_generation}/{persisted.generations}: resuming from checkpoint",
                            flush=True,
                        )
                    stopped_early = search_complete and bool(manifest.get("stop_reason"))
                    if not stopped_early and (
                        latest_generation is None or int(latest_generation) < persisted.generations
                    ):
                        ensure_runtime(persisted)
                    result = resume_run(indexed_run)
            if indexed_run is None:
                print("Status: not started; creating a new run")
                if _shares_framework_bootstrap(requested) and replicate_index > 0:
                    shared = shared_frameworks.get(resolved_path.resolve())
                    if shared is None:
                        raise RuntimeError(
                            "Cannot start a later seed before the experiment-scoped "
                            "framework bootstrap has been frozen by seed 0."
                        )
                    requested = _bind_shared_framework(requested, shared)
                ensure_runtime(requested)
                result = self.search_runner(
                    requested,
                    config_path=resolved_path,
                    mock=mock,
                    on_run_created=record_run,
                )
                record_run(result.run_dir)

            if (
                replicate_index == 0
                and _shares_framework_bootstrap(requested)
                and resolved_path.resolve() not in shared_frameworks
            ):
                shared_frameworks[resolved_path.resolve()] = _load_shared_framework_source(
                    result.run_dir
                )

            last_result = result
            last_known_run = result.run_dir
            _run_final_test_if_eligible(
                self.final_test_runner,
                result,
                mock=mock,
                skip_final_test=skip_final_test,
            )

        if last_result is None:
            if last_known_run is None:
                raise RuntimeError("No configs were executed or indexed.")
            manifest = load_manifest(last_known_run)
            last_result = SearchResult(
                last_known_run,
                [],
                None,
                int(manifest.get("latest_generation") or 0),
                manifest.get("stop_reason"),
            )

        print("Batch complete")
        return last_result
