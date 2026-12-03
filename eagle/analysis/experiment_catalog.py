"""Build a disposable experiment catalog from batch indices and local assignments."""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from eagle.config import ExperimentConfig, LITE_FAST_COMPARISON_NAMES, WMR_LITE_COMPARISON_NAMES
from eagle.experiment_index import EXPERIMENT_INDEX_SCHEMA_VERSION, decode_experiment_run_index
from eagle.run_artifacts import RUN_SCHEMA_VERSION

SETTINGS_PATH = "logs/experiment-analysis.yaml"
SETTINGS_SCHEMA = "eagle-analysis-settings-v1"
CATALOG_SCHEMA = "eagle-experiment-catalog-v1"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")
_READ_ERRORS = (OSError, ValueError, TypeError, yaml.YAMLError)


def _mapping(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Expected a mapping.")
    return value


def _yaml(path: Path) -> dict:
    return _mapping(yaml.safe_load(path.read_text(encoding="utf-8")))


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("IDs must contain only letters, numbers, underscores, and hyphens.")
    return value


def _default_id(value: str) -> str:
    if _ID.fullmatch(value):
        return value
    prefix = re.sub(r"[^A-Za-z0-9_-]", "-", value).strip("-_")[:110] or "item"
    suffix = hashlib.sha256(value.encode()).hexdigest()[:12]
    return f"{prefix}-{suffix}"


def _relocate(value: str, root: Path, mappings: dict) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected a nonempty artifact path.")
    normalized = value.replace("\\", "/")
    for source in sorted(mappings, key=len, reverse=True):
        prefix = source.replace("\\", "/").rstrip("/")
        windows = re.match(r"^[A-Za-z]:/", prefix) or prefix.startswith("//")
        left, right = (normalized.casefold(), prefix.casefold()) if windows else (normalized, prefix)
        if left == right or left.startswith(right + "/"):
            destination = (root / mappings[source]).expanduser().resolve()
            target = (destination / normalized[len(prefix):].lstrip("/")).resolve()
            if not target.is_relative_to(destination):
                raise ValueError("Relocated path escapes its mapped directory.")
            return target
    path = Path(normalized).expanduser()
    if (normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized)) and not path.is_absolute():
        raise ValueError("Foreign absolute path needs an explicit path mapping.")
    return (root / path).resolve()


def _settings(path: Path) -> tuple[dict, dict, list]:
    payload = _yaml(path)
    if payload.get("schema_version") != SETTINGS_SCHEMA:
        raise ValueError(f"Expected settings schema {SETTINGS_SCHEMA}.")
    mappings = _mapping(payload.get("path_mappings", {}))
    if any(not isinstance(key, str) or not key or not isinstance(value, str) or not value
           for key, value in mappings.items()):
        raise ValueError("Path mappings require nonempty source and destination strings.")
    batches = _mapping(payload.get("batches", {}))
    runs = payload.get("runs", [])
    if not isinstance(runs, list):
        raise ValueError("The runs field must be a list.")
    return mappings, batches, runs


def _benchmarks(value: object, root: Path, mappings: dict) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("The benchmarks field must be a list.")
    items = []
    for raw in value:
        item = {"path": raw} if isinstance(raw, str) else _mapping(raw)
        path = _relocate(item.get("path"), root, mappings)
        if path.is_dir():
            path /= "fixed_evaluation_summary.json"
        entry = {"path": str(path)}
        if item.get("protocol") is not None:
            entry["protocol"] = str(_relocate(item["protocol"], root, mappings))
        if item.get("label") is not None:
            if not isinstance(item["label"], str):
                raise ValueError("Benchmark label must be a string.")
            entry["label"] = item["label"]
        if item.get("population_size") is not None:
            size = item["population_size"]
            if type(size) is not int or size < 1:
                raise ValueError("Benchmark population_size must be a positive integer.")
            entry["population_size"] = size
        items.append(entry)
    return items


def _planned_seeds(path: Path) -> tuple[int, ...]:
    # Cataloging archived runs should not require the launcher's model or bundle files.
    payload = _yaml(path)
    repeats = int(payload.get("runs", 1))
    raw_seeds = payload.get("random_seeds") or ()
    if not isinstance(raw_seeds, (list, tuple)) or repeats < 1:
        raise ValueError("Expected a list of random_seeds and a positive runs count.")
    return ExperimentConfig(
        seed_prompts=(), runs=repeats,
        random_seed=int(payload.get("random_seed", 7)),
        random_seeds=tuple(int(seed) for seed in raw_seeds),
    ).seed_schedule


def _run_metadata(path: Path) -> dict:
    manifest = _mapping(json.loads((path / "manifest.json").read_text(encoding="utf-8")))
    if manifest.get("schema_version") != RUN_SCHEMA_VERSION:
        raise ValueError(f"Expected run schema {RUN_SCHEMA_VERSION}.")
    config = _yaml(path / "config.yaml")
    seed = config.get("random_seed")
    if type(seed) is not int:
        raise ValueError("Resolved config.yaml has no integer random_seed.")
    generation = manifest.get("latest_generation")
    planned = config.get("generations")
    return {
        "run_id": _identifier(manifest.get("run_id") or path.name),
        "path": str(path),
        "seed": seed,
        "status": manifest.get("status", "unknown"),
        "latest_generation": generation if type(generation) is int and generation >= 0 else None,
        "planned_generation": planned if type(planned) is int and planned >= 0 else None,
    }


def _model_location(profile: dict) -> str:
    if profile.get("path") and profile.get("llama_server"):
        return "yes"
    configured = [profile, *(profile.get("additional_endpoints") or [])]
    hosts = []
    for item in configured:
        if not isinstance(item, dict):
            continue
        address = item.get("base_url") or item.get("host")
        if address:
            hosts.append(urlsplit(str(address) if "://" in str(address) else f"//{address}").hostname)
    if any(host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} for host in hosts):
        return "yes"
    if hosts and all(hosts):
        return "no"
    return "yes" if profile.get("name") else "unknown"


def _comparison_metadata(path: Path) -> dict[str, str]:
    """Describe initialization and generation 1+ as separate conditions."""
    config = _yaml(path if path.is_file() else path / "config.yaml")
    framework = _mapping(config.get("framework", {}))
    evaluation = _mapping(config.get("evaluation", {}))
    population = int(config.get("population_size", 10))
    gpt_count = int(framework.get("gpt_initial_candidates", 0) or 0)
    qwen_count = int(framework.get("qwen_initial_candidates", 0) or 0)
    mode = str(framework.get("evolution_mode", "local"))
    wmr_interval = int(framework.get("weakest_matchup_repair_interval", 0) or 0)
    wmr_lite = framework.get("weakest_matchup_repair_variant") == "lite"
    initial_genomes = framework.get("initial_genomes") or ()
    generations = int(config.get("generations", 1))
    experiment_name = config.get("experiment_name")
    if gpt_count and qwen_count:
        init_name = f"{gpt_count} GPT + {qwen_count} Qwen"
        initialization = f"G0 由 {init_name} 選 genome"
        init_id = f"{gpt_count}_gpt_{qwen_count}_qwen_initial"
    elif qwen_count:
        initialization = f"Qwen 只在 G0 選 {qwen_count} 個 genome"
        init_id = f"{qwen_count}_qwen_initial"
        init_name = "Qwen 初始" if qwen_count >= population else f"{qwen_count} Qwen + 其餘本地初始"
    elif generations == 0 and gpt_count:
        initialization = "GPT initial genome；依 strategy description"
        init_id = "gpt_initial_genome"
        init_name = "GPT 初始"
    elif gpt_count >= population:
        initialization = f"{population} GPT；依 {population} 份 strategy description"
        init_id = f"{population}_gpt_description"
        init_name = f"{population} GPT 初始"
    elif initial_genomes and len(initial_genomes) == population:
        initialization = f"G0 共用 {population} 個凍結 genome"
        init_id = f"{population}_frozen_initial_genomes"
        init_name = "凍結 G0"
    elif initial_genomes:
        initialization = "1 GPT genome + 其餘 local；GPT genome 來自 description"
        init_id = "1_gpt_9_local_description"
        init_name = "1 GPT + 本地初始"
    elif framework.get("initial_strategy_mode") == "llm_plus_authored":
        initialization = "GPT description + authored descriptions"
        init_id = "gpt_description_authored"
        init_name = "GPT 策略描述"
    elif mode == "llm_coach" or config.get("initial_population_mode") == "llm_generated_policies":
        initialization = "LLM 初始化"
        init_id = "llm_initial"
        init_name = initialization
    else:
        initialization = "Local seeded initialization"
        init_id = "local_seeded"
        init_name = "本地規則初始"
    is_self_play = str(evaluation.get("mode", "fixed_roster")) == "self_play"
    if is_self_play:
        survivor = "每代：Game Performance elites + 2 max-min diversity seats"
        selection_id = "game_performance_plus_diversity_per_generation"
        parent = "每個 offspring：最高 Game Performance tier + nearest semantic mate"
        if evaluation.get("self_play_survivor_policy") == "maxsolve":
            survivor = "每代：優先保留能贏更多對手的覆蓋個體，再按 Game Performance 補滿"
            selection_id = "maxsolve_opponent_coverage_per_generation"
    else:
        survivor = "每代：opponent-wise lexicase"
        selection_id = "opponent_wise_lexicase_per_generation"
        parent = "每個 offspring：opponent-wise lexicase"
    interval = evaluation.get("self_play_refresh_interval", 5)
    refresh = f"每 {interval} 代更新" if is_self_play else "固定對手"
    materialization = config.get("java_materialization_mode")
    primary_key = "remote_model" if config.get("use_remote_llm") else "model"
    primary = config.get(primary_key) or {}
    if config.get("use_remote_llm") and not (primary.get("base_url") or primary.get("host")):
        primary = {}
    mock = config.get("execution_mode") in {"mock", "offline_mock"}
    if generations == 0:
        evolution = "僅初始化"
        evolution_id = "initialization_only"
        local_llm = "no"
    elif wmr_interval:
        wmr_name = "WMR-Lite" if wmr_lite else "WMR"
        reflection_kind = "模擬反思" if mock else "LLM 反思"
        evolution = f"本地 EA + {wmr_name}（每 {wmr_interval} 代 {reflection_kind}）"
        evolution_id = "weakest_matchup_repair_lite" if wmr_lite else "weakest_matchup_repair"
        local_llm = _model_location(primary)
    elif mode in {"reflection", "option_reflection"} or (
        mode == "llm_coach" and float(framework.get("coach_offspring_probability", 1.0)) > 0
    ):
        evolution = {
            "llm_coach": "LLM Coach",
            "reflection": "Framework Reflection",
            "option_reflection": "Option Reflection",
        }[mode]
        evolution_id = mode
        local_llm = _model_location(primary)
    elif materialization in {"framework_slots", "deterministic_dsl"} or framework:
        evolution = "本地演化（無 LLM）"
        evolution_id = "local_ea"
        local_llm = "no"
    elif materialization == "llm":
        evolution = "LLM 產生 Java"
        evolution_id = "llm_generation"
        routes = {_model_location(primary), _model_location(config.get("generation_model") or primary)}
        local_llm = "yes" if "yes" in routes else "no" if routes == {"no"} else "unknown"
    else:
        evolution = "演化設定未記錄"
        evolution_id = "unknown"
        local_llm = "unknown"
    if mock:
        local_llm = "no"

    if wmr_interval and generations > 0:
        reflection = f"每 {wmr_interval} 代留存後進行 {wmr_name} {reflection_kind}，並提出補強個體"
        reflection_id = f"{evolution_id}_every_{wmr_interval}_generations"
    elif mode == "option_reflection":
        reflection = "每 5 代邊界（G6、G11…）：Option Reflection"
        reflection_id = "option_reflection_every_5_generations"
    elif mode == "reflection":
        reflection = "每 5 代邊界（G6、G11…）：Framework Reflection"
        reflection_id = "framework_reflection_every_5_generations"
    elif evolution_id in {"llm_coach", "llm_generation"} and str(config.get("reflection_operator_mode", "static")) == "static" and float(config.get("strategy_reflection_probability", 0.0)) == 1.0:
        reflection = "每個 offspring：Strategy Reflection（使用 1 場最差 completed match）"
        reflection_id = "strategy_reflection_per_offspring"
    else:
        reflection = "未啟用"
        reflection_id = "no_reflection"
    short_name = f"{init_name} · {evolution}"
    if gpt_count and qwen_count:
        chart_init = f"{init_name} init"
    elif qwen_count:
        chart_init = f"{qwen_count} Qwen init"
    elif gpt_count:
        chart_init = f"{gpt_count} GPT init"
    elif initial_genomes and len(initial_genomes) == population:
        chart_init = "Frozen G0"
    elif initial_genomes:
        chart_init = "GPT + local init"
    else:
        chart_init = "Local or authored init" if init_id != "llm_initial" else "LLM init"
    chart_evolution = {
        "initialization_only": "Init only", "local_ea": "EA only", "llm_coach": "LLM Coach",
        "reflection": "Framework Reflection", "option_reflection": "Option Reflection",
        "weakest_matchup_repair": "WMR", "weakest_matchup_repair_lite": "WMR-Lite",
        "llm_generation": "LLM Java", "unknown": "Evolution unknown",
    }[evolution_id]
    framework_hash = str(framework.get("bundle_sha256") or "unknown")
    identity = f"{init_id}__{selection_id}__{evolution_id}__{local_llm}__{reflection_id}"
    if framework_hash != "unknown":
        identity += f"__{framework_hash[:10]}"
    chart_name = f"{chart_init} · {chart_evolution}"
    if experiment_name in WMR_LITE_COMPARISON_NAMES | LITE_FAST_COMPARISON_NAMES:
        chart_name = short_name = experiment_name
    return {
        "name": short_name,
        "short_name": short_name,
        "chart_name": chart_name,
        "id": _default_id(identity),
        "initialization_group": init_name,
        "evolution": evolution,
        "local_llm_evolution": local_llm,
        "framework": framework_hash,
        "initialization": initialization,
        "parent_selection": parent,
        "survivor_selection": survivor,
        "opponent_refresh": refresh,
        "strategy_reflection": reflection,
        "prompt_reflection": "啟用" if evolution_id == "llm_generation" and config.get("prompt_reflection_probability") else "未啟用",
        "code_reflection": "啟用" if evolution_id == "llm_generation" and config.get("code_reflection_probability") else "未啟用",
    }


def _availability(run: dict) -> dict:
    path = Path(run["path"])
    latest = run["latest_generation"]
    generation = path / "generations" / f"generation_{latest:04d}.json" if latest is not None else None
    return {
        "committed_generation": bool(generation and generation.is_file()),
        "fixed": any(Path(item["path"]).is_file() for item in run["benchmarks"]) or any(
            (path / folder / "fixed_evaluation_summary.json").is_file()
            for folder in ("fixed_evaluation", "final_test/cross_generation")
        ) or any((path / "final_test").glob("cross_generation_retry_*/fixed_evaluation_summary.json")),
        "final": (path / "final_test/final_test_summary.json").is_file(),
    }


def _run_directories(root: Path):
    for directory, subdirectories, files in os.walk(root):
        if {"manifest.json", "config.yaml"}.issubset(files):
            yield Path(directory).resolve()
            subdirectories.clear()


def discover(root: Path, runs_roots) -> dict:
    """Read source metadata only. Never modify a run or launcher index."""
    root = root.resolve()
    issues = []

    def issue(source: object, reason: object) -> None:
        issues.append({"source": str(source), "reason": str(reason)})

    settings_path = root / SETTINGS_PATH
    mappings, batches, registrations = {}, {}, []
    if settings_path.exists():
        try:
            mappings, batches, registrations = _settings(settings_path)
        except _READ_ERRORS as exc:
            issue(settings_path, exc)

    # A path can occur in multiple source indices. Require an explicit assignment
    # whenever those indices disagree about its experiment or treatment.
    claims = defaultdict(list)
    treatments = {}
    indices = set((root / "configs").rglob("experiment.yaml"))
    indices.update(
        path.parent / "experiment.yaml"
        for path in (root / "configs/experiments").glob("*/*.y*ml")
        if path.suffix in {".yaml", ".yml"}
    )
    batch_options = {}
    for source, raw in batches.items():
        try:
            index = _relocate(source, root, mappings)
            if index.name != "experiment.yaml":
                raise ValueError("A batch index must be named experiment.yaml.")
            indices.add(index)
            batch_options[index] = _mapping(raw)
        except _READ_ERRORS as exc:
            issue(source, exc)

    def treatment(experiment: str, identity: str, label: str, seeds=(), comparison=None) -> None:
        key = experiment, identity
        item = treatments.setdefault(key, {
            "experiment": experiment, "treatment": identity, "label": label, "expected_seeds": set(),
        })
        if label != item["label"]:
            issue(f"{experiment}/{identity}", f"Conflicting treatment labels: {item['label']} and {label}.")
        item["expected_seeds"].update(seeds)
        if comparison:
            item.setdefault("comparison", comparison)

    for index in sorted(indices):
        try:
            payload = _yaml(index) if index.exists() else {
                "schema_version": EXPERIMENT_INDEX_SCHEMA_VERSION, "runs": {},
            }
            if payload.get("schema_version") == "experiment-v2":
                if index in batch_options:
                    raise ValueError("This experiment.yaml is an input config, not a batch index.")
                continue
            entries = decode_experiment_run_index(payload, index)
            options = batch_options.get(index, {})
            overrides = _mapping(options.get("treatments", {}))
            if index.parent.is_relative_to(root / "configs/experiments"):
                batch_id = index.parent.relative_to(root / "configs/experiments").as_posix()
            elif index.parent.is_relative_to(root):
                batch_id = index.parent.relative_to(root).as_posix()
            else:
                batch_id = index.parent.name
            experiment = _identifier(options.get("experiment", _default_id(batch_id)))
            filenames = set(entries) | set(overrides)
            filenames.update(
                path.name for path in index.parent.iterdir()
                if path.is_file() and path != index and path.suffix.lower() in {".yaml", ".yml"}
            )
        except _READ_ERRORS as exc:
            issue(index, exc)
            continue
        for name in sorted(filenames, key=str):
            source = f"{index} ({name})"
            try:
                if not isinstance(name, str) or Path(name).name != name or "/" in name or "\\" in name:
                    raise ValueError("Expected an exact config filename.")
                override = _mapping(overrides.get(name, {}))
                stem = Path(name).stem
                if sum(isinstance(filename, str) and Path(filename).stem == stem
                       for filename in filenames) > 1:
                    stem = name
                identity = _identifier(override.get("id", _default_id(stem)))
                label = override.get("label", identity)
                if not isinstance(label, str) or not label.strip():
                    raise ValueError("Treatment label must be a nonempty string.")
            except _READ_ERRORS as exc:
                issue(source, exc)
                continue
            seeds = ()
            comparison = None
            try:
                config_path = index.parent / name
                seeds = _planned_seeds(config_path)
                planned = _yaml(config_path)
                planned_name = planned.get("experiment_name")
                if not override and isinstance(planned_name, str) and planned_name in LITE_FAST_COMPARISON_NAMES:
                    identity = label = planned_name
                if planned.get("java_materialization_mode") or _mapping(planned.get("framework") or {}).get("evolution_mode"):
                    comparison = _comparison_metadata(config_path)
            except _READ_ERRORS as exc:
                issue(source, f"Unable to read planned config: {exc}")
            treatment(experiment, identity, label, seeds, comparison)
            for replicate, folder in enumerate(entries.get(name, ())):
                try:
                    path = _relocate(folder, root, mappings)
                    claims[path].append({
                        "experiment": experiment, "treatment": identity, "label": label,
                        "indexed": True, "source": source, "replicate_index": replicate, "benchmarks": [],
                    })
                except _READ_ERRORS as exc:
                    issue(f"{source}[{replicate}] {folder}", exc)

    manual = defaultdict(list)
    external = {}
    for registration in registrations:
        source = settings_path
        try:
            item = _mapping(registration)
            path = _relocate(item.get("path"), root, mappings)
            source = path
            experiment = _identifier(item.get("experiment"))
            identity = _identifier(item.get("treatment"))
            label = item.get("label", treatments.get((experiment, identity), {}).get("label", identity))
            if not isinstance(label, str) or not label.strip():
                raise ValueError("Treatment label must be a nonempty string.")
            benchmarks = _benchmarks(item.get("benchmarks", []), root, mappings)
            if item.get("run_id") is not None or item.get("seed") is not None:
                run_id, seed = _identifier(item.get("run_id")), item.get("seed")
                if type(seed) is not int or not benchmarks:
                    raise ValueError("An external-only run requires an integer seed and registered benchmarks.")
                external[path] = {
                    "run_id": run_id, "path": str(path), "seed": seed, "status": "archived",
                    "latest_generation": None, "planned_generation": None,
                }
            treatment(experiment, identity, label)
            manual[path].append({
                "experiment": experiment, "treatment": identity, "label": label,
                "indexed": False, "source": str(settings_path), "replicate_index": None,
                "benchmarks": benchmarks,
            })
        except _READ_ERRORS as exc:
            issue(source, exc)

    paths = set(claims) | set(manual)
    for runs_root in runs_roots:
        paths.update(_run_directories(Path(runs_root).resolve()))
    # Fresh GUI runs carry comparison identity in the version/seed layout.
    # Legacy flat runs still require an index or explicit catalog assignment.
    for path in sorted(paths):
        if path in claims or path in manual:
            continue
        for configured_root in runs_roots:
            root_path = Path(configured_root).resolve()
            try:
                relative = path.relative_to(root_path)
            except ValueError:
                continue
            parts = relative.parts
            version = None
            if len(parts) >= 3 and parts[-2].startswith("seed_"):
                version = parts[-3]
            elif len(parts) == 2 and parts[0].startswith("seed_"):
                version = root_path.name
            if version:
                named_comparisons = WMR_LITE_COMPARISON_NAMES | LITE_FAST_COMPARISON_NAMES
                experiment = version if version in named_comparisons else "gui_results"
                try:
                    comparison = _comparison_metadata(path)
                    identity = comparison["id"]
                    label = comparison["name"]
                except _READ_ERRORS:
                    comparison = None
                    identity = _default_id(version)
                    label = version
                manual[path].append({
                    "experiment": experiment, "treatment": identity,
                    "label": label, "indexed": False,
                    "source": str(root_path), "replicate_index": None,
                    "benchmarks": [],
                })
                treatment(experiment, identity, label, comparison=comparison)
                break
    rows = []
    for path in sorted(paths):
        try:
            row = _run_metadata(path)
        except _READ_ERRORS as exc:
            for claim in claims.get(path, ()):
                issue(f"{claim['source']}[{claim['replicate_index']}] {path}", exc)
            if len(manual.get(path, ())) == 1 and path in external:
                row = external[path]
                issue(path, f"Canonical run artifacts unavailable: {exc}")
            else:
                if path not in claims:
                    issue(path, exc)
                continue
        assignments = manual.get(path) or claims.get(path) or []
        groups = {(item["experiment"], item["treatment"]) for item in assignments}
        if not groups:
            issue(path, f"Unassigned run {row['run_id']} (seed {row['seed']}); register it in {SETTINGS_PATH}.")
            continue
        if len(groups) != 1 or len(manual.get(path, ())) > 1:
            issue(path, f"Ambiguous run {row['run_id']}; assign it once in {SETTINGS_PATH}.")
            continue
        assignment = dict(assignments[0])
        matching = [claim for claim in claims.get(path, ()) if
                    (claim["experiment"], claim["treatment"]) in groups]
        if matching:
            assignment["indexed"] = True
            assignment["replicate_index"] = matching[0]["replicate_index"]
            assignment["source"] = matching[0]["source"]
        row.update(assignment)
        comparison = None
        if path not in external:
            try:
                resolved = _yaml(path / "config.yaml")
                if row["experiment"] == "gui_results" or resolved.get("java_materialization_mode") or (
                    _mapping(resolved.get("framework") or {})
                ).get("evolution_mode"):
                    comparison = _comparison_metadata(path)
            except _READ_ERRORS as exc:
                issue(path, f"Unable to read comparison metadata: {exc}")
        if comparison:
            row["comparison"] = comparison
            if row["experiment"] == "gui_results":
                row["treatment"] = comparison["id"]
                row["label"] = comparison["short_name"]
        row["availability"] = _availability(row)
        rows.append(row)
        treatment(row["experiment"], row["treatment"], row["label"], [row["seed"]], comparison)

    # Identical copies share their portable run ID. Require a single canonical
    # location when registered copies with the same ID have conflicting paths.
    duplicates = defaultdict(list)
    for row in rows:
        duplicates[row["run_id"]].append(row)
    unique = []
    for identity, copies in duplicates.items():
        if len(copies) == 1:
            unique.append(copies[0])
            continue
        indexed = [row for row in copies if row["indexed"]]
        if len(indexed) == 1:
            unique.append(indexed[0])
        issue(identity, "Duplicate run ID found at " + ", ".join(row["path"] for row in copies))

    for item in treatments.values():
        item["expected_seeds"] = sorted(item["expected_seeds"])
    return {
        "schema_version": CATALOG_SCHEMA,
        "runs": unique,
        "treatments": [treatments[key] for key in sorted(treatments)],
        "issues": issues,
    }
