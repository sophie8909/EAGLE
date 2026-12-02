from __future__ import annotations

import json
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from eagle.config import ExperimentConfig
from eagle.final_test import (
    FINAL_TEST_OPPONENTS,
    _build_summary,
    _empty_cell,
    _load_config,
    _markdown_table,
    _select_candidate,
)
from eagle.opponents import SAFE_ALLINBOT_CLASS_NAME


class FinalTestTests(unittest.TestCase):
    def test_generations_delegate_fixed_comparison_into_final_test_flow(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            delegated = []
            with patch("eagle.fixed_evaluation.main", side_effect=lambda argv: delegated.append(argv) or 0):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    status = __import__("eagle.final_test", fromlist=["main"]).main([
                        "--run-dir", str(run_dir), "--generations", "0", "5", "10", "--seed", "42",
                        "--config", str(run_dir / "benchmark.yaml"),
                    ])
            self.assertEqual(status, 0)
            self.assertEqual(len(delegated), 1)
            self.assertEqual(
                delegated[0],
                [
                    "--run-dir", str(run_dir.resolve()), "--generations", "0", "5", "10",
                    "--output-dir", str((run_dir / "final_test" / "cross_generation").resolve()),
                    "--config", str((run_dir / "benchmark.yaml").resolve()),
                    "--seed", "42",
                ],
            )

    def test_historical_staged_model_config_remains_loadable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "config.json"
            config_path.write_text(
                json.dumps({
                    "schema_version": "experiment-v2",
                    "model": {
                        "name": "reflection-model",
                        "host": "127.0.0.1",
                        "port": 18080,
                    },
                    "generation_model": {
                        "name": "generation-model",
                        "host": "127.0.0.1",
                        "port": 18080,
                    },
                    "evaluation": {"final_test_games_per_side": 10},
                }),
                encoding="utf-8",
            )

            config = _load_config(config_path, root)

        self.assertEqual(config.model.name, "reflection-model")
        self.assertEqual(config.resolved_generation_model.name, "generation-model")
        self.assertEqual(config.final_test_games_per_side, 10)

    def test_roster_reuses_all_ten_ea_opponents_without_duplicates(self):
        ids = [item.opponent_id for item in FINAL_TEST_OPPONENTS]
        self.assertEqual(
            ids,
            [
                "passive", "random", "randombias", "lightrush", "heavyrush",
                "workerrush", "allinbot", "mayari", "coac", "tma",
            ],
        )
        self.assertEqual(
            next(item.class_name for item in FINAL_TEST_OPPONENTS if item.opponent_id == "allinbot"),
            SAFE_ALLINBOT_CLASS_NAME,
        )

    def test_markdown_table_contains_wins_losses_draws_and_side_breakdown(self):
        cell = _empty_cell()
        cell["wins"] = 11
        cell["losses"] = 7
        cell["draws"] = 2
        cell["p0"] = {"win": 6, "loss": 3, "draw": 1, "error": 0}
        cell["p1"] = {"win": 5, "loss": 4, "draw": 1, "error": 0}
        summary = {
            "candidate": {"candidate_id": "candidate-a"},
            "games_per_side_per_map": 10,
            "maps": [{"id": "map_1"}],
            "opponents": [{"id": "lightrush", "name": "LightRush"}],
            "table": {"lightrush": {"map_1": cell}},
        }
        table = _markdown_table(summary)
        self.assertIn("W/L/D/E", table)
        self.assertIn("11/7/2/0", table)
        self.assertIn("p0 6/3/1", table)
        self.assertIn("p1 5/4/1", table)

    def test_summary_counts_contained_opponent_fault_as_neutral_draw(self):
        with tempfile.TemporaryDirectory() as directory:
            config = ExperimentConfig.from_mapping({
                "evaluation": {
                    "maps": [
                        {"path": "maps/8x8/basesWorkers8x8.xml", "tick_limit": 1500},
                        {"path": "maps/16x16/basesWorkers16x16.xml", "tick_limit": 3000},
                        {"path": "maps/24x24/basesWorkers24x24.xml", "tick_limit": 4000},
                    ]
                }
            })
            summary = _build_summary(
                config=config,
                run_dir=Path(directory),
                output_dir=Path(directory),
                candidate={"candidate_id": "candidate-a"},
                integration=type("Integration", (), {"to_json_dict": lambda self: {}})(),
                results=[
                    {
                        "opponent_id": "allinbot",
                        "map_id": "map_1",
                        "candidate_player": 0,
                        "result": "draw",
                        "opponent_fault_contained": True,
                        "opponent_fault_recovered": True,
                    }
                ],
            )

        cell = summary["table"]["allinbot"]["map_1"]
        self.assertEqual(summary["games_per_side_per_map"], 5)
        self.assertEqual(ExperimentConfig.from_mapping(config.to_mapping()).final_test_games_per_side, 5)
        self.assertEqual(cell["draws"], 1)
        self.assertEqual(
            [item["tick_limit"] for item in summary["maps"]],
            [1500, 3000, 4000],
        )
        self.assertEqual(cell["opponent_fault_contained"], 1)
        self.assertEqual(cell["opponent_fault_recovered"], 1)
        self.assertEqual(summary["opponent_fault_contained_matches"], 1)

    def test_summary_best_candidate_does_not_override_failed_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            (run_dir / "manifest.json").write_text(
                json.dumps({"latest_generation": 2}),
                encoding="utf-8",
            )
            generation_dir = run_dir / "generations"
            generation_dir.mkdir()
            (generation_dir / "generation_0001.json").write_text(
                json.dumps({
                    "population": [
                        {"candidate_id": "fallback-candidate", "status": "evaluated"},
                    ]
                }),
                encoding="utf-8",
            )
            (generation_dir / "generation_0002.json").write_text(
                json.dumps({
                    "population": [
                        {"candidate_id": "failed-candidate", "status": "failed"},
                    ]
                }),
                encoding="utf-8",
            )
            (run_dir / "summary.json").write_text(
                json.dumps({"best_candidate": {"candidate_id": "failed-candidate"}}),
                encoding="utf-8",
            )
            fallback_classes = run_dir / "classes" / "fallback-candidate" / "ai" / "generated"
            fallback_classes.mkdir(parents=True)
            (fallback_classes / "CandidateAgent.class").write_bytes(b"compiled")
            fallback_candidate = run_dir / "candidates" / "fallback-candidate"
            (fallback_candidate / "phenotype").mkdir(parents=True)
            (fallback_candidate / "phenotype" / "CandidateAgent.java").write_text("class CandidateAgent {}", encoding="utf-8")

            selected = _select_candidate(run_dir, None)

            self.assertEqual(selected["candidate_id"], "fallback-candidate")
            self.assertTrue(selected["_selection"]["fallback"])
            self.assertEqual(selected["_selection"]["requested_generation"], 2)
            self.assertEqual(selected["_selection"]["selected_generation"], 1)
