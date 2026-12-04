import json
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from eagle.candidate import Candidate
from eagle.config import ExperimentConfig
from eagle.evolution.resume import resume_search
from eagle.evolution.search import run_search
from eagle.run_artifacts import initialize_run_manifest, load_aos_state, record_generation


class CheckpointStateTests(unittest.TestCase):
    def test_auto_checkpoint_frequency_follows_llm_phases(self):
        local = replace(ExperimentConfig.from_mapping({}), java_materialization_mode="framework_slots")
        self.assertFalse(local.checkpoints_candidates(0, mock=False))
        self.assertFalse(local.checkpoints_candidates(3, mock=False))
        gpt_seed = replace(local, framework_gpt_initial_candidates=1)
        self.assertTrue(gpt_seed.checkpoints_candidates(0, mock=False))
        self.assertFalse(gpt_seed.checkpoints_candidates(1, mock=False))
        repair = replace(local, framework_weakest_matchup_repair_interval=10)
        self.assertFalse(repair.checkpoints_candidates(9, mock=False))
        self.assertTrue(repair.checkpoints_candidates(10, mock=False))
        self.assertTrue(replace(local, resume_checkpoint_mode="candidate").checkpoints_candidates(1, mock=True))
        self.assertFalse(replace(gpt_seed, resume_checkpoint_mode="generation").checkpoints_candidates(0, mock=False))
        explicit = ExperimentConfig.from_mapping({"resume_checkpoint_mode": "candidate"})
        self.assertEqual(explicit.to_mapping()["resume_checkpoint_mode"], "candidate")

    def test_framework_repair_generation_reuses_candidate_and_proposal_checkpoints(self):
        source = Path(__file__).resolve().parents[1] / "configs/experiments/1104_description_guided/experiment.yaml"
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            config = replace(
                ExperimentConfig.from_file(source), runs_dir=Path(directory), population_size=3,
                generations=1, framework_gpt_initial_candidates=0, framework_qwen_initial_candidates=0,
                framework_weakest_matchup_repair_interval=1, resume_checkpoint_mode="candidate",
            )
            run_dir = config.runs_dir / "repair-checkpoint"
            with (
                patch("eagle.evolution.generation.record_generation", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                run_search(config, mock=True, run_id=run_dir.name)
            result_path = run_dir / "generations/generation_0001_weakest_matchup_repair/result.json"
            interrupted_result = result_path.read_bytes()
            with (
                patch("eagle.evolution.generation.propose_matchup_repair",
                      side_effect=AssertionError("completed repair proposal was requested again")),
                patch("eagle.evaluation.pipeline.evaluate_candidate",
                      side_effect=AssertionError("completed candidate was evaluated again")),
            ):
                resumed = resume_search(run_dir=run_dir, mock=True)
            self.assertEqual(resumed.completed_generation, 1)
            self.assertEqual(result_path.read_bytes(), interrupted_result)

    def test_controller_load_uses_committed_snapshot_despite_newer_sidecars(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_run_manifest(root, config=ExperimentConfig.from_mapping({}))
            record_generation(root, 1, [], aos={"state": {"completed": 1}})
            (root / "generations/generation_0001_parent_rematerialization.json").write_text("{}")
            (root / "generations/generation_0002.json").write_text('{"aos":{"state":{"completed":2}}}')
            self.assertEqual(load_aos_state(root), {"completed": 1})

    def test_snapshot_preserves_stagnation_archives_and_canonical_tie(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_run_manifest(root, config=ExperimentConfig.from_mapping({}))
            (root / "archives/error_memory.jsonl").write_text('{"signature":"known"}\n', encoding="utf-8")
            record_generation(root, 1, [Candidate(id="a"), Candidate(id="z")], stagnation_count=3)
            snapshot = json.loads((root / "generations/generation_0001.json").read_text())
            self.assertEqual(snapshot["stagnation_count"], 3)
            self.assertEqual(snapshot["resume_archives"]["archives/error_memory.jsonl"], '{"signature":"known"}\n')
            self.assertIsNone(snapshot["resume_archives"]["archives/strategy.json"])
            self.assertEqual(snapshot["best_candidate_id"], "z")


if __name__ == "__main__":
    unittest.main()
