"""High-level run orchestration used by the GUI worker."""

from __future__ import annotations

import copy
import secrets
import threading
from pathlib import Path

from ..domain.models import MODE_ALIGNMENT, AppState, SampleSpec
from ..domain.results import CohortRunResult, RunResult
from ..domain.serialization import (
    sample_to_alignment_config,
    state_to_alignment_config,
    state_to_config,
)
from ..domain.validation import format_issues, has_errors, validate_experiment
from ..errors import GenerationCancelled, ValidationError
from .analytics import index_fasta
from .cohort import (
    build_manifest,
    cohort_document,
    safe_sample_name,
    write_samples_csv,
)
from .fastamodeller_cli import FastamodellerCli, ProgressCallback
from .fastq_analytics import analyze_fastq
from .files import atomic_write_json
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
            if state.samples:
                messages: list[str] = []
                seed = state.settings.seed or 0
                for sample in state.samples:
                    if not sample.enabled:
                        continue
                    config = sample_to_alignment_config(state, sample, seed)
                    messages.append(
                        f"{sample.sample_id}: "
                        + self.cli.validate_alignments(config)
                    )
                if not messages:
                    raise ValidationError(
                        "Add at least one enabled sample before validating"
                    )
                return "\n".join(messages)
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
                cycles=state.fastq.cycles,
                adapter_3prime=state.fastq.adapter_3prime,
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
        config["seed"] = seed
        if sampled:
            config = _sampled_alignment_config(config)

        genome_input, genome_output = self._reference_paths(state, seed)
        config_path = run_dir / "config.json"
        atomic_write_json(config_path, config)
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
        reference_path = outcome.genome_path or genome_input or genome_output
        annotation = None
        if reference_path is not None:
            annotation = self._annotate_reference(
                state,
                reference_path,
                seed,
                run_dir,
                cancel_event,
                progress_callback,
            )
        return self._alignment_result(
            state,
            outcome,
            run_dir,
            sampled,
            config_path=config_path,
            genome_path=reference_path,
            gff_path=annotation.gff_path if annotation is not None else None,
            gtf_path=annotation.gtf_path if annotation is not None else None,
        )

    def run_cohort(
        self,
        state: AppState,
        *,
        sampled: bool = False,
        preview_seed: int | None = None,
        sample_ids: list[str] | None = None,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> CohortRunResult:
        validation_state = state
        if sample_ids:
            validation_state = copy.deepcopy(state)
            validation_state.samples = [
                sample for sample in state.samples if sample.sample_id in sample_ids
            ]
        issues = validate_experiment(validation_state)
        if has_errors(issues):
            raise ValidationError(format_issues(issues))
        seed = state.settings.seed
        if seed is None:
            seed = preview_seed if preview_seed is not None else secrets.randbits(31)
        selected = [
            sample
            for sample in state.samples
            if sample.enabled
            and (not sample_ids or sample.sample_id in sample_ids)
        ]
        if not selected:
            raise ValidationError("Add at least one enabled sample before generating")

        run_dir = self.workspace.new_run()
        reference_path = self._prepare_reference(
            state, seed, cancel_event, progress_callback
        )
        annotation = self._annotate_reference(
            state,
            reference_path,
            seed,
            run_dir,
            cancel_event,
            progress_callback,
        )
        results: list[RunResult] = []
        total = len(selected)
        for index, sample in enumerate(selected, start=1):
            if cancel_event is not None and cancel_event.is_set():
                raise GenerationCancelled("Generation cancelled")
            sample_seed = state.effective_sample_seed(sample, seed)
            config = sample_to_alignment_config(state, sample, sample_seed)
            if sampled:
                config = _sampled_alignment_config(config)
            sample_dir = run_dir / "samples" / safe_sample_name(sample.sample_id)
            sample_dir.mkdir(parents=True, exist_ok=True)
            config_path = sample_dir / "config.json"
            atomic_write_json(config_path, config)
            sample_progress = _sample_progress(
                index, total, sample, progress_callback
            )
            fastq_r1_path, fastq_r2_path = _fastq_paths(
                state, sample_dir, "queries"
            )
            outcome = self.cli.generate_alignments(
                config,
                workspace=sample_dir,
                genome_input=reference_path,
                fastq_r1_path=fastq_r1_path,
                fastq_r2_path=fastq_r2_path,
                seed=sample_seed,
                cancel_event=cancel_event,
                progress_callback=sample_progress,
            )
            results.append(
                self._alignment_result(
                    state,
                    outcome,
                    sample_dir,
                    sampled,
                    sample=sample,
                    config_path=config_path,
                    genome_path=reference_path,
                )
            )
            if progress_callback is not None:
                progress_callback(
                    index,
                    total,
                    f"sample {index}/{total} · {sample.label} · complete",
                )

        cohort_config_path = run_dir / "cohort_config.json"
        atomic_write_json(cohort_config_path, cohort_document(state, seed))
        cohort = CohortRunResult(
            reference_seed=seed,
            reference_path=reference_path,
            workspace=run_dir,
            samples=results,
            config_path=cohort_config_path,
            sampled=sampled,
            sample_seed_mode=state.sample_seed_mode,
            gff_path=annotation.gff_path if annotation is not None else None,
            gtf_path=annotation.gtf_path if annotation is not None else None,
        )
        manifest_path = run_dir / "manifest.json"
        atomic_write_json(
            manifest_path,
            build_manifest(
                cohort,
                state,
                base_dir=run_dir,
                engine_version=self.cli.version(),
            ),
        )
        cohort.manifest_path = manifest_path
        write_samples_csv(state, run_dir / "samples.csv", samples=selected)
        return cohort

    def _reference_paths(
        self, state: AppState, seed: int
    ) -> tuple[Path | None, Path | None]:
        if state.reference.source == "fasta":
            path = Path(state.reference.path).expanduser()
            if not path.exists():
                raise ValidationError(f"Reference FASTA not found: {path}")
            return path, None
        cache_path = self.workspace.reference_cache_path(state, seed)
        if cache_path.exists():
            return cache_path, None
        return None, cache_path

    def _prepare_reference(
        self,
        state: AppState,
        seed: int,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None,
    ) -> Path:
        if state.reference.source == "fasta":
            path = Path(state.reference.path).expanduser()
            if not path.exists():
                raise ValidationError(f"Reference FASTA not found: {path}")
            return path
        cache_path = self.workspace.reference_cache_path(state, seed)
        if cache_path.exists():
            return cache_path
        if progress_callback is not None:
            progress_callback(0, 0, "preparing_reference")
        reference_state = AppState(
            settings=state.settings, batches=state.reference.batches
        )
        config = state_to_config(reference_state)
        config["seed"] = seed
        self.cli.generate(
            GenerationRequest(
                config=config,
                fasta_path=cache_path,
                seed=seed,
            ),
            cancel_event=cancel_event,
        )
        return cache_path

    def _annotate_reference(
        self,
        state: AppState,
        reference_path: Path,
        seed: int,
        run_dir: Path,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None,
    ):
        if not state.annotations.enabled:
            return None
        if progress_callback is not None:
            progress_callback(0, 0, "generating_annotations")
        gff_path = run_dir / "reference.gff3" if state.annotations.gff3 else None
        gtf_path = run_dir / "reference.gtf" if state.annotations.gtf else None
        if gff_path is None and gtf_path is None:
            return None
        config = state_to_alignment_config(state)
        config["seed"] = seed
        return self.cli.annotate(
            config,
            genome_path=reference_path,
            gff_path=gff_path,
            gtf_path=gtf_path,
            seed=seed,
            cancel_event=cancel_event,
        )

    def _alignment_result(
        self,
        state: AppState,
        outcome,
        run_dir: Path,
        sampled: bool,
        *,
        sample: SampleSpec | None = None,
        config_path: Path | None = None,
        genome_path: Path | None = None,
        gff_path: Path | None = None,
        gtf_path: Path | None = None,
    ) -> RunResult:
        sequences, summary = index_fasta(
            outcome.queries_path, state.settings.molecule
        )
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
                cycles=state.fastq.cycles,
                adapter_3prime=state.fastq.adapter_3prime,
            )
        return RunResult(
            seed=outcome.seed or 0,
            mode=state.mode,
            molecule=state.settings.molecule,
            sampled=sampled,
            workspace=run_dir,
            queries_path=outcome.queries_path,
            report_path=outcome.report_path,
            genome_path=outcome.genome_path or genome_path,
            aligned_dir=outcome.aligned_dir,
            config_path=config_path,
            gff_path=gff_path,
            gtf_path=gtf_path,
            aligned_files=aligned_files,
            alignment_report=parse_alignment_report(outcome.report_path),
            sequences=sequences,
            summary=summary,
            fastq_r1_path=outcome.fastq_r1_path,
            fastq_r2_path=outcome.fastq_r2_path,
            fastq=state.fastq.copy() if state.fastq.enabled else None,
            fastq_stats=fastq_stats,
            sample_id=sample.sample_id if sample is not None else "",
            sample_name=sample.label if sample is not None else "",
            sample_metadata=dict(sample.metadata) if sample is not None else {},
            sample_group_counts=(
                dict(sample.group_counts) if sample is not None else {}
            ),
        )


def _sample_progress(
    index: int,
    total: int,
    sample: SampleSpec,
    callback: ProgressCallback | None,
) -> ProgressCallback | None:
    if callback is None:
        return None
    label = f"sample {index}/{total} · {sample.label}"

    def report(done: int, total_steps: int, phase: str) -> None:
        text = label
        if phase:
            text = f"{text} · {phase}"
        callback(done, total_steps, text)

    return report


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
