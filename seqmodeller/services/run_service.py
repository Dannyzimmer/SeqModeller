"""High-level run orchestration used by the GUI worker."""

from __future__ import annotations

import copy
import secrets
import threading
from pathlib import Path

from ..domain.models import MODE_ALIGNMENT, AppState
from ..domain.results import RunResult
from ..domain.serialization import state_to_alignment_config, state_to_config
from .analytics import index_fasta
from .fastamodeller_cli import FastamodellerCli, ProgressCallback
from .fastq_analytics import analyze_fastq
from .generator import GenerationRequest
from .report_parser import parse_alignment_report, parse_random_report
from .workspace import WorkspaceManager


def _fastq_paths(
    state: AppState, run_dir: Path, stem: str
) -> tuple[Path | None, Path | None]:
    if not state.fastq.enabled:
        return None, None
    suffix = ".fastq.gz" if state.fastq.compressed else ".fastq"
    r1 = run_dir / f"{stem}_R1{suffix}"
    r2 = run_dir / f"{stem}_R2{suffix}" if state.fastq.paired_end else None
    return r1, r2


def _sampled_random_config(config: dict, limit: int = 20) -> dict:
    sampled = copy.deepcopy(config)
    for batch in sampled.get("sequences", []):
        batch["generate"] = min(int(batch.get("generate", 0)), limit)
    return sampled


def _sampled_alignment_config(config: dict, limit: int = 10) -> dict:
    sampled = copy.deepcopy(config)
    for group in sampled.get("groups", []):
        original = int(group.get("count", 1))
        candidate = min(original, limit)
        variable = float(group.get("variable_positions", 0.0))
        divergence = 1.0 - float(group.get("identity", 1.0))
        if candidate > 1 and variable > 0:
            minimum = variable / candidate
            maximum = 1.0 - minimum
            if divergence < minimum - 1e-12 or divergence > maximum + 1e-12:
                candidate = original
        group["count"] = candidate
    return sampled


class RunService:
    def __init__(
        self,
        cli: FastamodellerCli | None = None,
        workspace: WorkspaceManager | None = None,
    ) -> None:
        self.cli = cli or FastamodellerCli()
        self.workspace = workspace or WorkspaceManager()

    def validate(self, state: AppState) -> str:
        if state.mode == MODE_ALIGNMENT:
            return self.cli.validate_alignments(state_to_alignment_config(state))
        return self.cli.validate(state_to_config(state))

    def run(
        self,
        state: AppState,
        *,
        sampled: bool = False,
        preview_seed: int | None = None,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> RunResult:
        seed = state.settings.seed
        if seed is None:
            seed = preview_seed if preview_seed is not None else secrets.randbits(31)
        if state.mode == MODE_ALIGNMENT:
            return self._run_alignment(
                state,
                seed=seed,
                sampled=sampled,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
            )
        return self._run_random(
            state,
            seed=seed,
            sampled=sampled,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )

    def _run_random(
        self,
        state: AppState,
        *,
        seed: int,
        sampled: bool,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None,
    ) -> RunResult:
        run_dir = self.workspace.new_run()
        config = state_to_config(state)
        if sampled:
            config = _sampled_random_config(config)
        fasta_path = run_dir / "sequences.fasta"
        report_path = run_dir / "report.txt"
        config_path = run_dir / "config.json"
        fastq_r1_path, fastq_r2_path = _fastq_paths(state, run_dir, "reads")
        outcome = self.cli.generate(
            GenerationRequest(
                config=config,
                fasta_path=fasta_path,
                report_path=report_path,
                config_path=config_path,
                seed=seed,
                fastq_path=fastq_r1_path,
                fastq_r2_path=fastq_r2_path,
            ),
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
        sequences, summary = index_fasta(fasta_path, state.settings.molecule)
        report = parse_random_report(report_path)
        for sequence in sequences:
            for batch in report.batches:
                if sequence.identifier.startswith(batch.base_id):
                    sequence.group = batch.base_id
                    break
        fastq_stats = None
        if fastq_r1_path is not None and fastq_r1_path.exists():
            fastq_stats = analyze_fastq(
                fastq_r1_path,
                fastq_r2_path,
                encoding=state.fastq.encoding,
            )
        return RunResult(
            seed=outcome.seed or 0,
            mode=state.mode,
            molecule=state.settings.molecule,
            sampled=sampled,
            workspace=run_dir,
            fasta_path=fasta_path,
            report_path=report_path,
            config_path=config_path,
            random_report=report,
            sequences=sequences,
            summary=summary,
            fastq_r1_path=fastq_r1_path,
            fastq_r2_path=fastq_r2_path,
            fastq=state.fastq.copy() if state.fastq.enabled else None,
            fastq_stats=fastq_stats,
        )

    def _run_alignment(
        self,
        state: AppState,
        *,
        seed: int,
        sampled: bool,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None,
    ) -> RunResult:
        run_dir = self.workspace.new_run()
        config = state_to_alignment_config(state)
        if sampled:
            config = _sampled_alignment_config(config)

        genome_input: Path | None = None
        genome_output: Path | None = None
        if state.reference.source == "fasta":
            genome_input = Path(state.reference.path).expanduser()
        else:
            cache_path = self.workspace.reference_cache_path(state, seed)
            if cache_path.exists():
                genome_input = cache_path
            else:
                genome_output = cache_path

        fastq_r1_path, fastq_r2_path = _fastq_paths(state, run_dir, "queries")
        outcome = self.cli.generate_alignments(
            config,
            workspace=run_dir,
            genome_input=genome_input,
            genome_output=genome_output,
            fastq_r1_path=fastq_r1_path,
            fastq_r2_path=fastq_r2_path,
            seed=seed,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
        sequences, summary = index_fasta(outcome.queries_path, state.settings.molecule)
        aligned_files: dict[str, Path] = {}
        if outcome.aligned_dir.exists():
            for path in sorted(outcome.aligned_dir.glob("*.aligned.fa")):
                group_id = _first_group(path)
                if group_id:
                    aligned_files[group_id] = path
        fastq_stats = None
        if outcome.fastq_r1_path is not None and outcome.fastq_r1_path.exists():
            fastq_stats = analyze_fastq(
                outcome.fastq_r1_path,
                outcome.fastq_r2_path,
                encoding=state.fastq.encoding,
            )
        return RunResult(
            seed=outcome.seed or 0,
            mode=state.mode,
            molecule=state.settings.molecule,
            sampled=sampled,
            workspace=run_dir,
            queries_path=outcome.queries_path,
            report_path=outcome.report_path,
            genome_path=outcome.genome_path or genome_input,
            aligned_dir=outcome.aligned_dir,
            aligned_files=aligned_files,
            alignment_report=parse_alignment_report(outcome.report_path),
            sequences=sequences,
            summary=summary,
            fastq_r1_path=outcome.fastq_r1_path,
            fastq_r2_path=outcome.fastq_r2_path,
            fastq=state.fastq.copy() if state.fastq.enabled else None,
            fastq_stats=fastq_stats,
        )


def _first_group(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8") as handle:
            first = handle.readline()
    except OSError:
        return ""
    if not first.startswith(">"):
        return ""
    for part in first.split():
        if part.startswith("[group=") and part.endswith("]"):
            return part[len("[group=") : -1]
    return ""
