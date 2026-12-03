"""Shared generation step for fresh and resumed evolutionary searches."""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eagle.candidate import Candidate, has_completed_evaluation
from eagle.config import ExperimentConfig
from eagle.evaluation.pipeline import evaluate_population
from eagle.evaluation.determinism import derive_seed
from eagle.evolution.checkpoints import CandidateCheckpoints
from eagle.evolution.offspring import (
    OffspringPlan,
    apply_offspring_mutation,
    materialize_code_reflection,
    iter_offspring_plans,
)
from eagle.evolution.framework_reflection import reflect_population_framework
from eagle.evolution.parent_refresh import (
    build_parent_evaluation_replicas,
    build_self_play_fitness_refresh_replicas,
    write_parent_evaluation_sidecar,
    write_self_play_parent_refresh_sidecar,
)
from eagle.evolution.weakest_matchup_repair import OPERATION as WMR_OPERATION, propose_matchup_repair
from eagle.framework_versions import config_for_population
from eagle.generation.backend import ExistingJavaPhenotypeBackend
from eagle.operators.adaptive import ReflectionOperatorController
from eagle.operators.selection import (
    best_game_performance, maxsolve_performance_seat, population_signature, select_next_generation,
    self_play_performance_seat_count,
)
from eagle.operators.strategy import cleanup_retired_match_traces
from eagle.run_artifacts import atomic_json, record_error_memory, record_generation
from eagle.opponent_pool import PoolMember, select_pool_opponents, update_pool
from eagle.self_play import (
    assert_shared_self_play_context,
    is_self_play_refresh,
    population_matches_self_play_context,
    write_self_play_snapshot,
)
from eagle.strategy_diversity import (
    archive_niches,
    diversity_console_summary,
    generation_diversity_metrics,
    update_strategy_archive,
)
from eagle.timing import Stopwatch, append_event, build_generation_event


@dataclass(frozen=True)
class GenerationStepResult:
    """Persisted state produced by one shared evolutionary generation step."""

    population: list[Candidate]
    self_play_opponent_snapshot: list[PoolMember] | None
    population_state_signature: Any
    stagnation_count: int
    error_memory: tuple[dict[str, object], ...]
    diversity: dict[str, Any]
    aos_record: dict[str, Any]
    stop_reason: str | None
    config: ExperimentConfig | None = None
    stagnation_best_game_performance: float | None = None


def stagnation_stop_reason(config: ExperimentConfig, stagnation_count: int) -> str | None:
    if 0 < config.stagnation_generations <= stagnation_count:
        return f"stagnation_{config.stagnation_generations}_generations"
    return None


def run_generation_step(
    *,
    generation: int,
    config: ExperimentConfig,
    run_dir: Path,
    candidates_dir: Path,
    generated_agents_dir: Path,
    classes_dir: Path,
    mock: bool,
    run_id: str,
    rng: random.Random,
    population: list[Candidate],
    population_state_signature: Any,
    stagnation_count: int,
    error_memory: tuple[dict[str, object], ...],
    self_play_opponent_snapshot: list[PoolMember] | None,
    generation_backend: Any,
    shared_client: Any,
    generation_client: Any,
    mutations: Any,
    operator_controller: ReflectionOperatorController,
    stagnation_best_game_performance: float | None = None,
) -> GenerationStepResult:
    """Run one generation for both new searches and resumed searches.

    Keeping this boundary shared prevents the two entrypoints from drifting in
    refresh, mutation, evaluation, persistence, or survivor-selection order.
    The caller owns only run initialization/finalization and resume state load.
    """

    generation_span = Stopwatch.start()
    checkpoints = CandidateCheckpoints.for_generation(config, run_dir, generation, mock=mock)
    source_parents = list(population)
    parent_replicas: list[Candidate] = []
    snapshot_refreshed = is_self_play_refresh(config, generation)
    context_migration_required = (
        config.evaluation_mode == "self_play"
        and self_play_opponent_snapshot is not None
        and not population_matches_self_play_context(
            source_parents,
            self_play_opponent_snapshot,
        )
    )
    if snapshot_refreshed:
        self_play_opponent_snapshot = select_pool_opponents(run_dir, generation=generation, config=config)
        write_self_play_snapshot(
            run_dir,
            generation=generation,
            candidates=self_play_opponent_snapshot,
            config=config,
        )
    framework_replicas = None
    if (
        snapshot_refreshed
        and generation > 1
        and config.framework_evolution_mode in {"reflection", "option_reflection"}
    ):
        def reflect() -> list[Candidate]:
            _, replicas = reflect_population_framework(
                population=source_parents, config=config, run_dir=run_dir,
                generation=generation, client=shared_client, mock=mock,
            )
            return replicas or []

        if checkpoints is None:
            config, framework_replicas = reflect_population_framework(
                population=source_parents, config=config, run_dir=run_dir,
                generation=generation, client=shared_client, mock=mock,
            )
        else:
            framework_replicas = checkpoints.stage(
                "framework-reflection", source_parents, reflect,
                log_stages=("framework_reflection", "framework_option_selection",
                            "framework_coach_migration", "framework_strategy_revision",
                            "framework_option_strategy_revision"),
            ) or None
            if framework_replicas is not None:
                config = config_for_population(config, run_dir, framework_replicas)
    if snapshot_refreshed or context_migration_required:
        parent_replicas = framework_replicas or build_self_play_fitness_refresh_replicas(
            source_parents,
            generation=generation,
            random_seed=config.random_seed,
        )
        parent_replicas = evaluate_population(
            parent_replicas,
            generation=generation,
            config=config,
            backend=ExistingJavaPhenotypeBackend(),
            generated_agents_dir=generated_agents_dir,
            classes_dir=classes_dir,
            candidates_dir=candidates_dir,
            mock=mock,
            llm_client=shared_client,
            run_timing_path=run_dir / "timing.jsonl",
            run_id=run_id,
            opponent_candidates=self_play_opponent_snapshot,
            checkpoints=checkpoints,
        )

    parents_for_generation = parent_replicas or population
    plans = iter_offspring_plans(
        parents_for_generation,
        config=config,
        generation=generation,
        rng=rng,
        mutations=mutations,
        operator_controller=operator_controller,
        artifact_root=candidates_dir,
        error_memory=error_memory,
        checkpoints=checkpoints,
    )
    pending_plans: dict[int, OffspringPlan] = {}

    def offspring_candidates() -> Iterator[Candidate]:
        try:
            for index, plan in enumerate(plans):
                pending_plans[index] = plan
                yield plan.candidate
        finally:
            plans.close()

    def prepare_offspring(index: int, _candidate: Candidate) -> Candidate:
        plan = pending_plans.pop(index)
        plan = apply_offspring_mutation(
            plan, artifact_root=candidates_dir, total_count=config.population_size,
        )
        return materialize_code_reflection(
            plan, artifact_root=candidates_dir, total_count=config.population_size,
        ).candidate

    evaluated_offspring = evaluate_population(
        offspring_candidates(),
        population_size=config.population_size,
        candidate_transform=prepare_offspring,
        generation=generation,
        config=config,
        backend=generation_backend,
        generated_agents_dir=generated_agents_dir,
        classes_dir=classes_dir,
        candidates_dir=candidates_dir,
        mock=mock,
        llm_client=generation_client,
        run_timing_path=run_dir / "timing.jsonl",
        run_id=run_id,
        opponent_candidates=self_play_opponent_snapshot,
        checkpoints=checkpoints,
    )
    evaluated_offspring, rewards = operator_controller.collect_rewards(
        parents_for_generation,
        evaluated_offspring,
        config=config,
        candidates_dir=candidates_dir,
        classes_dir=classes_dir,
        mock=mock,
    )
    aos_record = operator_controller.update_generation(rewards)
    evaluated_offspring = operator_controller.persist_reward_outcomes(
        evaluated_offspring,
        rewards,
        record=aos_record,
        candidates_dir=candidates_dir,
    )
    if config.parent_evaluation_mode == "regenerate_same_genotype":
        parent_replicas = build_parent_evaluation_replicas(
            source_parents,
            generation=generation,
            random_seed=config.random_seed,
        )
        parent_replicas = evaluate_population(
            parent_replicas,
            generation=generation,
            config=config,
            backend=generation_backend,
            generated_agents_dir=generated_agents_dir,
            classes_dir=classes_dir,
            candidates_dir=candidates_dir,
            mock=mock,
            llm_client=generation_client,
            run_timing_path=run_dir / "timing.jsonl",
            run_id=run_id,
            opponent_candidates=self_play_opponent_snapshot,
            checkpoints=checkpoints,
        )

    selection_candidates = [*parent_replicas, *evaluated_offspring]
    if config.evaluation_mode == "self_play":
        assert_shared_self_play_context(
            [*(parent_replicas or population), *evaluated_offspring]
        )
    archive_before = archive_niches(run_dir)
    next_population = select_next_generation(
        parent_replicas if parent_replicas else population,
        evaluated_offspring,
        population_size=config.population_size,
        rng=random.Random(derive_seed(config.random_seed, "evolution", generation, "survivors")),
        selection_mode=config.algorithm,
        self_play_survivor_policy=config.self_play_survivor_policy,
    )
    repair = None
    interval = config.framework_weakest_matchup_repair_interval
    if interval and generation > 0 and generation % interval == 0:
        assert self_play_opponent_snapshot is not None
        artifact_dir = run_dir / "generations" / f"generation_{generation:04d}_{WMR_OPERATION}"
        def propose() -> list[Candidate]:
            proposal = propose_matchup_repair(
                population=next_population, snapshot=self_play_opponent_snapshot, config=config,
                generation=generation, run_dir=run_dir, artifact_dir=artifact_dir,
                client=shared_client, mock=mock,
            )
            return [proposal] if proposal is not None else []

        proposals = propose() if checkpoints is None else checkpoints.stage(
            "matchup-repair", next_population, propose, keep=[artifact_dir.relative_to(run_dir).as_posix()],
        )
        seat = (
            maxsolve_performance_seat(next_population)
            if config.self_play_survivor_policy == "maxsolve"
            else self_play_performance_seat_count(len(next_population)) - 1
        )
        incumbent = next_population[seat] if seat is not None else None
        status = "proposal_failed"
        if proposals:
            [repair] = evaluate_population(
                proposals, generation=generation, config=config, backend=generation_backend,
                generated_agents_dir=generated_agents_dir, classes_dir=classes_dir,
                candidates_dir=candidates_dir, mock=mock, llm_client=generation_client,
                run_timing_path=run_dir / "timing.jsonl", run_id=run_id,
                opponent_candidates=self_play_opponent_snapshot,
                checkpoints=checkpoints,
            )
            selection_candidates.append(repair)
            status = "evaluation_failed"
            if has_completed_evaluation(repair):
                assert_shared_self_play_context([*next_population, repair])
                status = "coverage_protected"
                if seat is not None:
                    next_population[seat] = repair
                    status = "replaced"
        atomic_json(artifact_dir / "result.json", {
            "generation": generation, "status": status,
            "candidate_id": repair.id if repair is not None else None,
            "game_performance_seat_index": seat,
            "incumbent_id": incumbent.id if incumbent is not None else None,
            "replaced_candidate_id": incumbent.id if incumbent is not None and status == "replaced" else None,
            "failure_stage": repair.failure_stage if repair is not None else None,
            "failure_reason": repair.failure_reason if repair is not None else None,
        })
        print(f"Generation {generation}: WMR {status}", flush=True)
    update_strategy_archive(run_dir, selection_candidates)
    error_memory = record_error_memory(run_dir, selection_candidates)
    next_signature = population_signature(
        next_population,
        selection_mode=config.algorithm,
    )
    if config.stagnation_mode == "best_game_performance":
        baseline = stagnation_best_game_performance
        if baseline is None or snapshot_refreshed or context_migration_required:
            # Use the reevaluated parents when the opponent snapshot is refreshed.
            baseline = best_game_performance(parents_for_generation)
        current_best = best_game_performance(next_population)
        stagnation = 0 if current_best > baseline else stagnation_count + 1
        stagnation_best_game_performance = max(baseline, current_best)
    else:
        stagnation = stagnation_count + 1 if next_signature == population_state_signature else 0
    diversity = generation_diversity_metrics(
        next_population,
        previous_archive_niches=archive_before,
    )
    if parent_replicas and framework_replicas is None:
        if snapshot_refreshed or context_migration_required:
            write_self_play_parent_refresh_sidecar(
                run_dir,
                generation=generation,
                source_parents=source_parents,
                replicas=parent_replicas,
                selected_ids={candidate.id for candidate in next_population},
            )
        else:
            write_parent_evaluation_sidecar(
                run_dir,
                generation=generation,
                source_parents=source_parents,
                replicas=parent_replicas,
                selected_ids={candidate.id for candidate in next_population},
            )
    if config.evaluation_mode == "self_play":
        births = evaluated_offspring if repair is None else [*evaluated_offspring, repair]
        update_pool(run_dir, births, generation=generation, config=config, mock=mock)
    append_event(
        run_dir / "timing.jsonl",
        build_generation_event(
            run_id=run_id, generation=generation, candidates=selection_candidates,
            span=generation_span.finish(),
        ),
    )
    record_generation(
        run_dir,
        generation,
        next_population,
        diversity=diversity,
        aos=aos_record,
        stagnation_count=stagnation,
        stagnation_best_game_performance=stagnation_best_game_performance,
    )
    cleanup_retired_match_traces(
        candidates_dir,
        [*source_parents, *selection_candidates],
        surviving_candidate_ids={candidate.id for candidate in next_population},
    )
    print(diversity_console_summary(generation, diversity), flush=True)
    stop_reason = stagnation_stop_reason(config, stagnation)
    return GenerationStepResult(
        population=next_population,
        self_play_opponent_snapshot=self_play_opponent_snapshot,
        population_state_signature=next_signature,
        stagnation_count=stagnation,
        error_memory=error_memory,
        diversity=diversity,
        aos_record=aos_record,
        stop_reason=stop_reason,
        config=config,
        stagnation_best_game_performance=stagnation_best_game_performance,
    )
