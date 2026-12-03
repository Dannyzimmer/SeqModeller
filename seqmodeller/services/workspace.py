"""Temporary run workspaces and reference genome cache."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path

from ..domain.models import AppState
from ..domain.serialization import state_to_config
from ..paths import app_data_dir


class WorkspaceManager:
    def __init__(self, root: str | Path | None = None, max_runs: int = 8) -> None:
        self.root = Path(root) if root is not None else app_data_dir() / "cache"
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_runs = max_runs

    def new_run(self) -> Path:
        runs_dir = self.root / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        run_dir = runs_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
        run_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_runs(runs_dir)
        return run_dir

    def reference_cache_path(self, state: AppState, seed: int | None = None) -> Path:
        reference_state = AppState(settings=state.settings, batches=state.reference.batches)
        payload = {
            "molecule": state.settings.molecule,
            "seed": seed if seed is not None else state.settings.seed,
            "config": state_to_config(reference_state),
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        cache_dir = self.root / "reference"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / f"reference-{digest}.fasta"

    def _cleanup_runs(self, runs_dir: Path) -> None:
        runs = sorted(
            (path for path in runs_dir.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        for old in runs[self.max_runs :]:
            shutil.rmtree(old, ignore_errors=True)
