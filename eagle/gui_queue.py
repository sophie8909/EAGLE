"""Persistent, sequential experiment dispatch for the local GUI."""

from __future__ import annotations

import json
import re
import sys
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from eagle.experiment_index import is_experiment_run_index
from eagle.gui_data import write_atomic_text
from eagle.runtime.processes import process_alive

if TYPE_CHECKING:
    from eagle.cli.gui import Job


@dataclass(frozen=True)
class QueueEntry:
    id: str
    label: str
    flags: list[str]
    target: str | None = None
    runs_root: str | None = None
    source: str | None = None
    checkpoint_mode: str | None = None
    status: str = "pending"
    attempt: int = 0
    pid: int | None = None
    error: str | None = None
    verification_ticket: str | None = None


class ExperimentQueue:
    """Save launch intent before spawning and advance only after a child exits."""

    def __init__(self, jobs_root: Path, state_path: Path, job: Job):
        self.jobs_root, self.state_path, self.job = jobs_root, state_path, job
        self.enabled = False
        self.process_entry: str | None = None
        try:
            payload = json.loads(state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.entries: list[QueueEntry] = []
        else:
            if payload["schema_version"] != "eagle-gui-queue-v1":
                raise ValueError(f"Unsupported GUI queue schema: {state_path}")
            self.entries = [
                replace(entry, status="paused") if entry.status == "running" else entry
                for entry in (QueueEntry(**item) for item in payload["entries"])
            ]

    def _save(self, entries: list[QueueEntry]) -> None:
        payload = {"schema_version": "eagle-gui-queue-v1", "entries": [asdict(entry) for entry in entries]}
        write_atomic_text(self.state_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        self.entries = entries

    def _replace(self, entry: QueueEntry) -> None:
        self._save([entry if item.id == entry.id else item for item in self.entries])

    def _next(self) -> QueueEntry | None:
        return next((entry for entry in self.entries if entry.status != "complete"), None)

    def _log_folder(self, entry: QueueEntry) -> Path:
        folder = self.jobs_root / entry.id
        return folder / f"attempt-{entry.attempt}" if entry.attempt > 1 else folder

    def status(self) -> dict:
        with self.job.lock:
            return {
                "enabled": self.enabled,
                "items": [{
                    "id": entry.id, "label": entry.label, "status": entry.status,
                    "target": entry.target, "error": entry.error,
                    "source": entry.source, "checkpoint_mode": entry.checkpoint_mode,
                    "log": str(self._log_folder(entry) / "experiment.log") if entry.attempt else None,
                } for entry in self.entries],
            }

    def add(self, label: str, flags: list[str], *, text: str | None = None,
            target: Path | None = None, runs_root: Path | None = None,
            source: str | None = None, checkpoint_mode: str | None = None, start: bool = False) -> None:
        with self.job.lock:
            if start and (self._next() is not None or self.job.is_running()):
                raise ValueError("An experiment is already running or queued. Use the experiment queue.")
            entry = QueueEntry(
                uuid.uuid4().hex, label, flags,
                target=None if target is None else str(target),
                runs_root=None if runs_root is None else str(runs_root),
                source=source, checkpoint_mode=checkpoint_mode,
            )
            if text is not None:
                write_atomic_text(self.jobs_root / entry.id / "config.yaml", text)
            self._save([*self.entries, entry])
            if start:
                self.resume()

    def edit(self, entry_id: str, operation: str) -> None:
        with self.job.lock:
            pending = [index for index, entry in enumerate(self.entries) if entry.status == "pending"]
            position = next((position for position, index in enumerate(pending)
                             if self.entries[index].id == entry_id), None)
            if position is None:
                raise ValueError("Only experiments that have yet to start can be reordered or removed.")
            index = pending[position]
            entries = self.entries.copy()
            if operation == "remove":
                entries.pop(index)
            else:
                offset = {"up": -1, "down": 1}[operation]
                if not 0 <= position + offset < len(pending):
                    return
                neighbor = pending[position + offset]
                entries[index], entries[neighbor] = entries[neighbor], entries[index]
            self._save(entries)

    def resume(self) -> None:
        with self.job.lock:
            self.tick()
            if self.job.is_running():
                raise ValueError("Wait for the current experiment to finish stopping.")
            entry = self._next()
            if entry is None:
                return
            if entry.pid is not None and process_alive(entry.pid):
                raise ValueError(f"The previous GUI's experiment (PID {entry.pid}) is still running.")
            self.enabled = True
            self.tick()

    def pause(self) -> dict:
        with self.job.lock:
            self.enabled = False
            return self.job.stop()

    def tick(self) -> None:
        with self.job.lock:
            entry = self._next()
            if self.process_entry is not None:
                if self.job.is_running():
                    return
                code = self.job.process.poll()
                if self.job.stopping:
                    status, error = "paused", None
                elif code == 0:
                    status, error = "complete", None
                else:
                    status, error = "failed", f"Experiment exited with code {code}."
                    self.enabled = False
                self._replace(replace(entry, status=status, pid=None, error=error))
                self.process_entry = None
                entry = self._next()
            if not self.enabled or self.job.is_running():
                return
            if entry is None:
                self.enabled = False
                return
            self._launch(entry)

    def _launch(self, entry: QueueEntry) -> None:
        folder = self.jobs_root / entry.id
        target = Path(entry.target) if entry.target is not None else folder
        try:
            option = "--resume"
            if entry.target is None:
                index = folder / "experiment.yaml"
                if not index.exists():
                    option = "--config-dir"
                elif not is_experiment_run_index(index):
                    raise ValueError(f"Invalid batch index: {index}")
            entry = replace(entry, status="running", attempt=entry.attempt + 1, pid=None, error=None)
            self._replace(entry)
            if entry.verification_ticket is None:
                self.job.start_experiment(option, target, entry.flags, self._log_folder(entry))
            else:
                self._launch_verification(entry)
        except (OSError, ValueError) as exc:
            self.enabled = False
            self._replace(replace(entry, status="failed", error=str(exc)))
            return
        self.process_entry = entry.id
        self._replace(replace(entry, pid=self.job.process.pid))

    def _launch_verification(self, entry: QueueEntry) -> None:
        ticket = entry.verification_ticket
        if (sys.platform != "linux" or not re.fullmatch(r"(?:original|diversity)-(?:8|9|10|11|12)", ticket or "")
                or entry.flags or entry.target is not None):
            raise ValueError("Invalid G50 verification queue entry.")
        runtime = self.job.root / "runtime"
        runner = runtime / "clean-g50-rerun.py"
        if runner.resolve() != runner or not runner.is_file():
            raise ValueError("The local G50 verification runner is unavailable.")
        self.job.start([sys.executable, "-u", str(runner), "--ticket", ticket], self._log_folder(entry))
