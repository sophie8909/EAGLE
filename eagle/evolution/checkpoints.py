"""Candidate-level recovery within the uncommitted generation."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from pathlib import Path

from eagle.candidate import Candidate
from eagle.config import ExperimentConfig
from eagle.run_artifacts import atomic_json, load_candidate


SCHEMA = "eagle-candidate-checkpoint-v1"


def _input_digest(candidates: Iterable[Candidate]) -> str:
    records = []
    for candidate in candidates:
        genotype = {}
        for key in candidate.active_genotype_components:
            value = getattr(candidate, key)
            genotype[key] = value.replace("\r\n", "\n") if isinstance(value, str) else value
        records.append({
            "id": candidate.id,
            "generation": candidate.generation,
            "operator": candidate.operator,
            "mutation_type": candidate.mutation_type,
            "parent_ids": candidate.parent_ids,
            "bundle": candidate.framework_bundle_sha256,
            "description": candidate.strategy_description,
            "genotype": genotype,
            "phenotype": candidate.generated_java.replace("\r\n", "\n"),
            "status": candidate.status,
        })
    return hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _candidate_from_checkpoint(record: dict) -> Candidate:
    return Candidate(**{
        **record, "parent_ids": tuple(record["parent_ids"]),
        "source_candidate_ids": tuple(record["source_candidate_ids"]),
    })


class CandidateCheckpoints:
    """Atomically publish stage outputs or references to evaluated candidates."""

    def __init__(self, run_dir: Path, generation: int):
        self.run_dir = run_dir
        self.directory = run_dir / "checkpoints" / f"generation_{generation:04d}"

    @classmethod
    def for_generation(
        cls, config: ExperimentConfig, run_dir: Path, generation: int, *, mock: bool,
    ) -> CandidateCheckpoints | None:
        return cls(run_dir, generation) if config.checkpoints_candidates(generation, mock=mock) else None

    def _read(self, path: Path) -> dict:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != SCHEMA:
            raise ValueError(f"Unsupported candidate checkpoint: {path}")
        return payload

    def _load(self, key: str, digest: str) -> dict | None:
        path = self.directory / f"{key}.json"
        if not path.is_file():
            return None
        payload = self._read(path)
        if payload["input_sha256"] != digest:
            raise ValueError(f"Candidate checkpoint input differs from replayed input: {path}")
        return payload

    def _save(self, key: str, digest: str, **values) -> None:
        atomic_json(self.directory / f"{key}.json", {
            "schema_version": SCHEMA, "input_sha256": digest, **values,
        })

    def stage(
        self, key: str, inputs: Iterable[Candidate], compute: Callable[[], list[Candidate]],
        *, keep: Iterable[str] | Callable[[list[Candidate]], Iterable[str]] = (),
        log_candidate: str | None = None, log_stages: Iterable[str] = (),
    ) -> list[Candidate]:
        digest = _input_digest(inputs)
        saved = self._load(key, digest)
        if saved is not None:
            return [_candidate_from_checkpoint(record) for record in saved["outputs"]]
        outputs = compute()
        self._save(key, digest, outputs=[asdict(item) for item in outputs],
                   keep=list(keep(outputs) if callable(keep) else keep),
                   log_candidate=log_candidate, log_stages=list(log_stages))
        return outputs

    def load_evaluation(self, candidate: Candidate) -> Candidate | None:
        saved = self._load(f"evaluated-{candidate.id}", _input_digest([candidate]))
        if saved is None:
            return None
        result = load_candidate(self.run_dir, candidate.id)
        if result.status not in {"evaluated", "failed"}:
            raise ValueError(f"Candidate checkpoint does not reference a terminal result: {candidate.id}")
        metadata = {key: value for key, value in result.metadata.items() if key != "aos"}
        if "operator_selection" in saved:
            metadata["aos"] = saved["operator_selection"]
        return replace(result, metadata=metadata)

    def has_evaluation(self, candidate_id: str) -> bool:
        return (self.directory / f"evaluated-{candidate_id}.json").is_file()

    def save_evaluation(self, candidate: Candidate, evaluated: Candidate) -> None:
        folder = self.run_dir / "candidates" / candidate.id
        artifacts = [path.relative_to(self.run_dir).as_posix() for path in folder.iterdir()]
        artifacts.extend(f"{root}/{candidate.id}" for root in ("generated_agents", "classes", "classes/.generation_attempts"))
        selection = {"operator_selection": evaluated.metadata["aos"]} if "aos" in evaluated.metadata else {}
        self._save(
            f"evaluated-{candidate.id}", _input_digest([candidate]),
            keep=artifacts, log_candidate=candidate.id, log_stages=[], **selection,
        )

    def uncommitted_paths(self, paths: Iterable[Path]) -> list[Path]:
        """Split partial artifacts from the paths needed by committed work."""
        paths = tuple(paths)
        protected = set()
        log_candidates = set()
        log_stages = set()
        for path in self.directory.glob("*.json"):
            payload = self._read(path)
            protected.update(self.run_dir / name for name in payload["keep"])
            log_candidates.add(payload["log_candidate"])
            log_stages.update(payload["log_stages"])
        log_candidates.discard(None)

        def is_protected(path: Path) -> bool:
            return any(path.is_relative_to(item) for item in protected)

        def unprotected(path: Path):
            if is_protected(path):
                return
            if path.is_dir() and any(item.is_relative_to(path) for item in protected):
                for child in sorted(path.iterdir()):
                    yield from unprotected(child)
                return
            if path.parent == self.run_dir / "llm_logs" and path.suffix == ".json":
                payload = json.loads(path.read_text(encoding="utf-8"))
                if payload.get("candidate_id") in log_candidates or payload.get("stage") in log_stages:
                    refs = (payload.get("artifact_refs") or {}).values()
                    if all(is_protected(ref) or not any(ref.is_relative_to(root) for root in paths)
                           for ref in (self.run_dir / ref for ref in refs if isinstance(ref, str))):
                        return
            yield path

        return [item for path in paths for item in unprotected(path)]
