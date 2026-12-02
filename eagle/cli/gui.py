"""Loopback-only experiment editor, launcher, and candidate viewer."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

from eagle.analysis import experiment_dashboard
from eagle.cli.gui_launcher import INSTANCE_PATH, SHUTDOWN_PATH, supervise_gui
from eagle.config import (
    CANDIDATE_JAVA_MODES, EVALUATION_MODES, INITIAL_POPULATION_MODES,
    PARENT_EVALUATION_MODES, ExperimentConfig, normalize_llm_server_url, validate_llm_server_port,
)
from eagle.execution import MATCH_WORKERS
from eagle.experiment_index import is_experiment_run_index
from eagle.gui_data import (
    config_choices, inspect_run, list_runs, read_config, save_config, validate_config, write_atomic_text,
)
from eagle.gui_progress import ExperimentProgress
from eagle.gui_queue import ExperimentQueue
from eagle.interrupts import install_interrupt_handlers
from eagle.operators.adaptive import ReflectionOperatorMode
from eagle.opponents import EVALUATION_ROSTER, GUI_ONLY_OPPONENTS, rooted_jar_path


ROOT = Path(__file__).resolve().parents[2]
HTML = Path(__file__).with_name("gui.html")
IS_WINDOWS = sys.platform == "win32"
JOB_START_ROUTES = {"/api/start", "/api/start-server", "/api/resume", "/api/watch", "/api/queue/continue"}


def validate_llm_server_address(address: str | int) -> None:
    if isinstance(address, str):
        normalize_llm_server_url(address)
    else:
        validate_llm_server_port(address)


def experiment_flags(body: dict) -> list[str]:
    flags = []
    connect_only = body.get("connect_only") is True
    if connect_only:
        flags.append("--connect-only")
    address = body.get("llm_server_address", body.get("llm_server_port"))
    if address is not None:
        if not connect_only:
            raise ValueError("An LLM server address override requires connect-only mode.")
        validate_llm_server_address(address)
        option = "--llm-server-url" if isinstance(address, str) else "--llm-server-port"
        flags.extend([option, str(address)])
    if body.get("mock") is True:
        flags.append("--mock")
    if body.get("skip_final_test") is True:
        flags.append("--skip-final-test")
    return flags


def form_payload(payload: dict, root: Path) -> dict:
    """Expose legacy reflection probabilities with their effective meanings."""
    if "prompt_reflection_probability" not in payload and any(
        key in payload for key in ("code_reflection_probability", "prompt_compliance_reflection_probability", "balance_reflection_probability")
    ):
        try:
            config = ExperimentConfig.from_mapping(payload, base_dir=root)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            return payload
        payload = dict(payload)
        payload["prompt_reflection_probability"] = config.prompt_reflection_probability
        payload["code_reflection_probability"] = config.code_reflection_probability
        payload.pop("prompt_compliance_reflection_probability", None)
        payload.pop("balance_reflection_probability", None)
    return payload


def form_options() -> dict:
    """Use canonical enum values and defaults for the common optional controls."""
    choices = {
        "java_materialization_mode": ["llm", "deterministic_dsl", "framework_slots"],
        "candidate_java_mode": list(CANDIDATE_JAVA_MODES),
        "initial_population_mode": list(INITIAL_POPULATION_MODES),
        "parent_evaluation_mode": list(PARENT_EVALUATION_MODES),
        "reflection_operator_mode": [item.value for item in ReflectionOperatorMode],
        "evaluation.mode": list(EVALUATION_MODES),
        "evaluation.match_execution": ["parallel", "serial"],
        "framework.evolution_mode": [
            "local", "llm_coach", "option_reflection", "reflection",
        ],
        "execution_mode": ["openai", "mock"],
        "resume_checkpoint_mode": ["auto", "candidate", "generation"],
        "algorithm": ["lexicase", "game_performance_semantic_tiebreak"],
        "survivor_selection": ["mu_plus_lambda"],
        "application": ["microrts"],
        "schema_version": ["experiment-v1", "experiment-v2"],
    }
    common = [
        "experiment_name", "generations", "population_size", "runs", "random_seed",
        "random_seeds", "use_remote_llm",
        "crossover_rate", "mutation_rate", "stagnation_generations",
        "java_materialization_mode", "candidate_java_mode", "initial_population_mode",
        "parent_evaluation_mode", "reflection_operator_mode", "execution_mode", "resume_checkpoint_mode",
        "strategy_reflection_probability", "prompt_reflection_probability",
        "code_reflection_probability", "aos_minimum_probability", "tick_limit",
        "match_timeout_seconds", "runs_dir", "microrts_dir",
    ]
    defaults = {key: ExperimentConfig.__dataclass_fields__[key].default for key in common}
    defaults.update({
        "evaluation.mode": "fixed_roster", "evaluation.rounds_per_map": 3,
        "evaluation.match_execution": ExperimentConfig.match_execution,
        "evaluation.parallel_match_workers": MATCH_WORKERS,
        "evaluation.swap_player_sides": True, "llm.temperature": 0.2,
        "llm.match_commentator.enabled": True,
    })
    return {"choices": choices, "defaults": {key: str(value) if isinstance(value, Path) else value for key, value in defaults.items()}}


def config_text(body: dict) -> str:
    text = body.get("text")
    if text is not None:
        return text
    if not isinstance(body.get("payload"), dict):
        raise ValueError("Config must be a mapping.")
    return yaml.safe_dump(body["payload"], sort_keys=False, allow_unicode=True)


class Job:
    """One owned CLI child; output lives on disk rather than in a pipe buffer."""

    def __init__(self, root: Path, kind: str):
        self.root, self.kind = root, kind
        self.process: subprocess.Popen | None = None
        self.log: Path | None = None
        self.progress: ExperimentProgress | None = None
        self.stopping = False
        self.lock = threading.RLock()

    def is_running(self) -> bool:
        with self.lock:
            return self.process is not None and self.process.poll() is None

    def start_experiment(self, option: str, target: Path, flags: list[str], folder: Path) -> None:
        command = [sys.executable, "-u", "-m", "eagle", "experiment", option, str(target), *flags]
        self.start(command, folder, progress_target=None if option == "--config-dir" else target)

    def start(self, command: list[str], folder: Path, *, progress_target: Path | None = None) -> dict:
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                raise ValueError(f"{self.kind} is already running; wait or stop it first.")
            folder.mkdir(parents=True, exist_ok=True)
            log = folder / f"{self.kind}.log"
            process_options = (
                {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                if IS_WINDOWS else {"start_new_session": True}
            )
            environment = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
            with log.open("wb") as stream:
                process = subprocess.Popen(
                    command, cwd=self.root, stdout=stream, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, env=environment, **process_options,
                )
            self.process, self.log, self.stopping = process, log, False
            self.progress = ExperimentProgress(progress_target or folder) if self.kind == "experiment" else None
            return self.status()

    def stop(self) -> dict:
        with self.lock:
            if self.process is not None and self.process.poll() is None and not self.stopping:
                try:
                    if IS_WINDOWS:
                        # Each child owns a console group; Ctrl+Break reaches its cleanup handlers.
                        self.process.send_signal(signal.CTRL_BREAK_EVENT)
                    elif self.kind in {"experiment", "server"}:
                        # CLI handlers interrupt work and run their own cleanup.
                        self.process.send_signal(signal.SIGTERM)
                    else:
                        os.killpg(self.process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                self.stopping = True
            return self.status()

    def status(self) -> dict:
        with self.lock:
            code = None if self.process is None else self.process.poll()
            running = self.process is not None and code is None
            output = ""
            if self.log is not None and self.log.exists():
                with self.log.open("rb") as stream:
                    stream.seek(0, 2)
                    stream.seek(max(0, stream.tell() - 32000))
                    output = stream.read().decode("utf-8", errors="replace")
            progress = self.progress.read(self.log) if self.progress is not None and self.log is not None else None
            return {
                "running": running, "stopping": running and self.stopping,
                "returncode": code, "pid": None if self.process is None else self.process.pid,
                "output": output, "log": None if self.log is None else str(self.log),
                "progress": progress,
            }


class GuiApp:
    def __init__(self, root: Path, runs_root: Path, *, queue_port: int | None = None):
        self.root = root.resolve()
        self.runs_roots = {runs_root.resolve()}
        self.token = secrets.token_urlsafe(32)
        self.experiment = Job(self.root, "experiment")
        job_root = self.root / "logs/gui"
        queue_name = "experiment-queue.json" if queue_port is None else f"experiment-queue-{queue_port}.json"
        self.queue = ExperimentQueue(job_root, job_root / queue_name, self.experiment)
        self.runs_roots.update(Path(entry.runs_root) for entry in self.queue.entries if entry.runs_root is not None)
        self.server = Job(self.root, "server")
        self.match = Job(self.root, "match")
        self.analysis_export_lock = threading.Lock()
        self.llm_address_path = self.root / "logs/gui/llm-server-address.json"
        self.llm_address_lock = threading.Lock()

    def saved_llm_address(self) -> str | int | None:
        with self.llm_address_lock:
            try:
                try:
                    text = self.llm_address_path.read_text(encoding="utf-8")
                except FileNotFoundError:
                    text = self.llm_address_path.with_name("llm-server-port.json").read_text(encoding="utf-8")
                address = json.loads(text)
                if address is not None:
                    validate_llm_server_address(address)
                return address
            except (OSError, ValueError):
                return None

    def run_path(self, value: str) -> Path:
        path = Path(value).expanduser().resolve()
        if not any(path.is_relative_to(root) for root in self.runs_roots):
            raise ValueError("Select a run folder from one of the configured result folders.")
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != "eagle-run-v2":
            raise ValueError("Only canonical eagle-run-v2 runs are supported.")
        return path

    def batch_path(self, value: str) -> Path:
        folder = (self.root / value).resolve()
        configs = self.root / "configs"
        gui_jobs = self.root / "logs/gui"
        index = folder / "experiment.yaml"
        if not (folder.is_relative_to(configs) or folder.parent == gui_jobs):
            raise ValueError("Choose a batch from configs or the GUI experiment snapshots.")
        if index.resolve().parent != folder:
            raise ValueError("The run index must belong to the selected batch folder.")
        if not is_experiment_run_index(index):
            raise ValueError("The batch requires a generated experiment.yaml run index.")
        return folder

    def batch_choices(self) -> list[str]:
        batches = set()
        config_indices = (self.root / "configs").rglob("experiment.yaml")
        gui_indices = (self.root / "logs/gui").glob("*/experiment.yaml")
        for index in (*config_indices, *gui_indices):
            try:
                folder = self.batch_path(str(index.parent))
            except (ValueError, UnicodeError):
                continue
            batches.add(folder.relative_to(self.root).as_posix())
        return sorted(batches, reverse=True)

    def metadata(self) -> dict:
        opponents = []
        for spec in (*EVALUATION_ROSTER, *GUI_ONLY_OPPONENTS):
            jar = rooted_jar_path(self.root, spec)
            opponents.append({"id": spec.opponent_id, "name": spec.display_name,
                              "available": jar is None or jar.is_file()})
        maps_root = self.root / "third_party/microrts"
        return {
            "configs": config_choices(self.root), "batches": self.batch_choices(), "forms": form_options(),
            "llm_server_address": self.saved_llm_address(),
            "opponents": opponents,
            "maps": sorted(path.relative_to(maps_root).as_posix() for path in (maps_root / "maps").rglob("*.xml")),
        }

    def get(self, path: str, query: dict) -> dict:
        if path == INSTANCE_PATH:
            return {"root": str(self.root), "token": self.token, "runs_roots": list(map(str, self.runs_roots.copy()))}
        if path == "/api/analysis":
            return experiment_dashboard.catalog(
                self.root, self.runs_roots, published_only=query.get("published") == ["1"],
            )
        if path == "/api/meta":
            return self.metadata()
        if path == "/api/config":
            result = read_config(self.root, query["path"][0])
            result["payload"] = form_payload(result["payload"], self.root)
            # Reading a config also discovers a custom runs_dir, without modifying it.
            runs = Path(result["payload"].get("runs_dir", "runs"))
            self.runs_roots.add((self.root / runs).resolve())
            return result
        if path in {"/api/jobs", "/api/status"}:
            with self.experiment.lock:
                jobs = {"server": self.server.status(), "experiment": self.experiment.status(),
                        "match": self.match.status(), "queue": self.queue.status()}
            if path == "/api/status":
                jobs["runs"] = [run for root in sorted(self.runs_roots.copy()) for run in list_runs(root)]
            return jobs
        if path == "/api/run":
            return inspect_run(self.run_path(query["path"][0]))
        raise ValueError("Unknown API route.")

    def post(self, path: str, body: dict) -> dict:
        if path == "/api/llm-server-address":
            address = body["address"]
            if address is not None:
                validate_llm_server_address(address)
            with self.llm_address_lock:
                write_atomic_text(self.llm_address_path, json.dumps(address) + "\n")
            return {"address": address}
        if path == "/api/analysis/view":
            return experiment_dashboard.view(self.root, self.runs_roots, body)
        if path == "/api/analysis/export":
            with self.analysis_export_lock:
                return experiment_dashboard.export(self.root, self.runs_roots, body)
        if path == "/api/parse":
            payload = yaml.safe_load(body["text"])
            if not isinstance(payload, dict):
                raise ValueError("Config must be a YAML mapping.")
            return {"payload": form_payload(payload, self.root)}
        if path == "/api/render":
            if not isinstance(body["payload"], dict):
                raise ValueError("Config must be a mapping.")
            return {"text": yaml.safe_dump(body["payload"], sort_keys=False, allow_unicode=True)}
        if path in {"/api/save", "/api/validate", "/api/start", "/api/start-server", "/api/queue/add"}:
            text = config_text(body)
            config = validate_config(self.root, text)
            if path == "/api/validate":
                return {"message": "Config 驗證通過。模型檔案由 LLM server 啟動檢查，對手依賴由實驗啟動檢查。"}
            if path == "/api/save":
                result = save_config(self.root, body["path"], text)
                result["payload"] = form_payload(result["payload"], self.root)
                return result
            if path == "/api/start-server":
                if not config.active_primary_model.manages_runtime:
                    raise ValueError("此設定使用外部 LLM endpoint，請在該服務所在主機啟動 server。")
                with self.experiment.lock:
                    if self.experiment.is_running() or self.queue.enabled:
                        raise ValueError("請先暫停實驗佇列，再變更或啟動 LLM server。")
                    folder = self.root / "logs/gui" / uuid.uuid4().hex
                    snapshot = folder / "config.yaml"
                    write_atomic_text(snapshot, text)
                    command = [sys.executable, "-u", "-m", "eagle", "server", "--config", str(snapshot)]
                    return self.server.start(command, folder)
            flags = experiment_flags(body)
            runs_root = (self.root / config.runs_dir).resolve()
            source = body.get("path")
            self.queue.add(
                config.experiment_name, flags, text=text, runs_root=runs_root,
                source=source if isinstance(source, str) else None,
                checkpoint_mode=config.resume_checkpoint_mode, start=path == "/api/start",
            )
            self.runs_roots.add(runs_root)
            return self.experiment.status() if path == "/api/start" else self.queue.status()
        if path in {"/api/resume", "/api/queue/import"}:
            target = self.batch_path(body["batch"]) if "batch" in body else self.run_path(body["run"])
            with self.experiment.lock:
                if any(
                    item.status != "complete" and (
                        item.target == str(target) or self.queue.jobs_root / item.id == target
                    ) for item in self.queue.entries
                ):
                    raise ValueError("此實驗已在佇列中，請使用「繼續」。")
                self.queue.add(target.name, experiment_flags(body), target=target, start=path == "/api/resume")
            return self.experiment.status() if path == "/api/resume" else self.queue.status()
        if path == "/api/queue/edit":
            self.queue.edit(body["id"], body["operation"])
            return self.queue.status()
        if path == "/api/queue/continue":
            self.queue.resume()
            return self.experiment_state()
        if path == "/api/watch":
            from scripts.run_gui_match import load_candidate_source, resolve_opponent

            run = self.run_path(body["run"])
            candidate = body["candidate"]
            if not isinstance(candidate, str) or Path(candidate).name != candidate or candidate in {".", ".."}:
                raise ValueError("Select a candidate ID from this run.")
            candidate_dir = (run / "candidates" / candidate).resolve()
            if candidate_dir.parent != (run / "candidates").resolve():
                raise ValueError("Candidate is outside the run.")
            load_candidate_source(run, candidate)
            known = {spec.opponent_id for spec in (*EVALUATION_ROSTER, *GUI_ONLY_OPPONENTS)}
            opponent = body["opponent"]
            if opponent not in known:
                raise ValueError("Select a registered opponent.")
            resolve_opponent(opponent)
            # Observation also supports old runs whose config cannot resume today.
            config = yaml.safe_load((run / "config.yaml").read_text(encoding="utf-8"))
            if not isinstance(config, dict) or not isinstance(config.get("microrts_dir", "third_party/microrts"), str):
                raise ValueError("Run config must specify a valid MicroRTS directory.")
            microrts = (self.root / config.get("microrts_dir", "third_party/microrts")).resolve()
            map_path = (microrts / body["map"]).resolve()
            if not map_path.is_relative_to(microrts / "maps") or map_path.suffix != ".xml" or not map_path.is_file():
                raise ValueError("Select an existing MicroRTS map.")
            cycles, interval, side = (int(body[key]) for key in ("cycles", "interval_ms", "side"))
            if cycles < 1 or interval < 0 or side not in {0, 1}:
                raise ValueError("Cycles must be positive, interval nonnegative, and side 0 or 1.")
            command = [
                sys.executable, "-u", str(self.root / "scripts/run_gui_match.py"),
                "--run-dir", str(run), "--candidate-id", candidate, "--opponent", opponent,
                "--microrts-dir", str(microrts), "--map-path", str(map_path),
                "--cycles", str(cycles), "--interval-ms", str(interval), "--candidate-player", str(side),
            ]
            return self.match.start(command, self.root / "logs/gui" / uuid.uuid4().hex)
        if path == "/api/stop-experiment":
            return self.queue.pause()
        if path == "/api/queue/pause":
            self.queue.pause()
            return self.experiment_state()
        if path == "/api/stop-server":
            with self.experiment.lock:
                if self.experiment.is_running() or self.queue.enabled:
                    raise ValueError("請先暫停實驗佇列，再停止 LLM server。")
                return self.server.stop()
        if path == "/api/stop-match":
            return self.match.stop()
        raise ValueError("Unknown API route.")

    def experiment_state(self) -> dict:
        with self.experiment.lock:
            return {"experiment": self.experiment.status(), "queue": self.queue.status()}


class GuiServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], app: GuiApp):
        self.app = app
        self.job_start_lock = threading.Lock()
        self.stopping = False
        super().__init__(address, GuiHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def service_actions(self) -> None:
        with self.job_start_lock:
            if not self.stopping:
                try:
                    self.app.queue.tick()
                except OSError as exc:
                    self.app.queue.enabled = False
                    print(f"GUI queue could not save its state: {exc}", file=sys.stderr, flush=True)


class GuiHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *args):
        pass

    def reply(self, code: int, payload, content_type="application/json; charset=utf-8"):
        data = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def trusted_host(self) -> bool:
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.trusted_host():
            return self.reply(403, {"error": "Open the printed 127.0.0.1 URL."})
        url = urlsplit(self.path)
        if url.path == "/":
            fragment = HTML.with_name("experiment_analysis.html").read_text(encoding="utf-8-sig")
            page = HTML.read_text(encoding="utf-8").replace("__EXPERIMENT_ANALYSIS__", fragment)
            return self.reply(200, page.replace("__CSRF_TOKEN__", self.server.app.token), "text/html; charset=utf-8")
        try:
            self.reply(200, self.server.app.get(url.path, parse_qs(url.query)))
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
            self.reply(400, {"error": str(exc)})

    def do_POST(self):
        if not self.trusted_host() or self.headers.get("Origin") != self.server.origin or not secrets.compare_digest(
            self.headers.get("X-Eagle-Token", ""), self.server.app.token,
        ):
            return self.reply(403, {"error": "Request must originate from the local GUI."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2_000_000:
                raise ValueError("Request body must be between 1 byte and 2 MB.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Request must contain a JSON object.")
            path = urlsplit(self.path).path
            if path == SHUTDOWN_PATH:
                with self.server.job_start_lock:
                    self.server.stopping = True
                try:
                    self.reply(200, {"status": "stopping"})
                finally:
                    self.server.shutdown()
                return
            if path in JOB_START_ROUTES:
                with self.server.job_start_lock:
                    if self.server.stopping:
                        raise ValueError("The GUI is stopping.")
                    result = self.server.app.post(path, body)
            else:
                result = self.server.app.post(path, body)
            self.reply(200, result)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError) as exc:
            self.reply(400, {"error": str(exc)})


def open_browser(url: str) -> None:
    if shutil.which("wslview"):
        subprocess.Popen(["wslview", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os.environ.get("WSL_DISTRO_NAME") and shutil.which("cmd.exe"):
        subprocess.Popen(["cmd.exe", "/c", "start", "", url], cwd="/mnt/c", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, prog="python -m eagle gui")
    parser.add_argument("--port", type=int, default=8877)
    parser.add_argument("--runs-root", type=Path, action="append", default=None,
                        help="Result folder; repeat this option to compare multiple folders.")
    parser.add_argument("--open", action="store_true", help="Open the local GUI in a browser.")
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535.")
    if not args.serve and args.port:
        return supervise_gui(ROOT, args.port, args.runs_root or [], open_browser if args.open else None)
    try:
        app = GuiApp(ROOT, (args.runs_root or [ROOT / "runs"])[0], queue_port=args.port)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cannot load GUI queue: {exc}", file=sys.stderr)
        return 2
    for runs_root in (args.runs_root or [])[1:]:
        app.runs_roots.add(runs_root.expanduser().resolve())
    try:
        server = GuiServer(("127.0.0.1", args.port), app)
    except OSError as exc:
        print(f"Cannot start GUI: {exc}", file=sys.stderr)
        return 2
    print(f"EAGLE GUI: {server.origin}\nCtrl+C stops the server and requests cleanup of its owned jobs.", flush=True)
    if args.open:
        open_browser(server.origin)
    restore_interrupts = install_interrupt_handlers()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        restore_interrupts()
        with server.job_start_lock:
            server.stopping = True
        app.queue.pause()
        app.match.stop()
        server.server_close()
        if app.experiment.process is not None:
            try:
                app.experiment.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                print("Experiment is still cleaning up; see its GUI log before restarting.", file=sys.stderr)
            else:
                try:
                    app.queue.tick()
                except OSError as exc:
                    print(f"GUI queue could not save its stopped state: {exc}", file=sys.stderr)
        app.server.stop()
        if app.server.process is not None:
            try:
                app.server.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                print("LLM server is still cleaning up; see its GUI log.", file=sys.stderr)
    return 0
