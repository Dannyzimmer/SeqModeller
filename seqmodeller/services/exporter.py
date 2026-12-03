"""Export generated runs and configurations to user-chosen paths."""

from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..domain.models import MODE_ALIGNMENT, AppState
from ..domain.results import RunResult
from ..domain.serialization import state_to_alignment_config, state_to_config
from ..errors import OutputError
from .files import atomic_write_json


@dataclass
class ExportOptions:
    destination: Path
    prefix: str = "experiment"
    write_sequences: bool = True
    write_report: bool = True
    write_config: bool = True
    write_aligned: bool = True
    write_reference: bool = True
    write_stats: bool = False


def _safe_prefix(value: str) -> str:
    text = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in value.strip()
    )
    return text or "experiment"


class ExportService:
    def export(
        self,
        result: RunResult,
        state: AppState,
        options: ExportOptions,
    ) -> list[Path]:
        if result.sampled:
            raise OutputError("Run a full generation before exporting")
        destination = Path(options.destination).expanduser()
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OutputError(f"Could not create export folder: {exc}") from exc
        prefix = _safe_prefix(options.prefix)
        written: list[Path] = []

        sequences_source = result.sequences_file
        if options.write_sequences and sequences_source is not None:
            target = destination / f"{prefix}.fasta"
            _copy(sequences_source, target)
            written.append(target)

        if options.write_report and result.report_path is not None:
            target = destination / f"{prefix}_report.txt"
            _copy(result.report_path, target)
            written.append(target)

        reference_target: Path | None = None
        if (
            result.is_alignment
            and options.write_reference
            and result.genome_path is not None
        ):
            reference_target = destination / f"{prefix}_reference.fasta"
            _copy(result.genome_path, reference_target)
            written.append(reference_target)

        if (
            result.is_alignment
            and options.write_aligned
            and result.aligned_files
        ):
            aligned_dir = destination / "aligned"
            aligned_dir.mkdir(parents=True, exist_ok=True)
            for group_id, source in result.aligned_files.items():
                target = aligned_dir / f"{_safe_prefix(group_id)}.aligned.fa"
                _copy(source, target)
                written.append(target)

        if options.write_config:
            if state.mode == MODE_ALIGNMENT:
                config = state_to_alignment_config(state)
                if (
                    reference_target is not None
                    and state.reference.source == "fasta"
                ):
                    config["genome"] = {
                        "source": "fasta",
                        "path": reference_target.name,
                    }
            else:
                config = state_to_config(state)
            config["seed"] = result.seed
            target = destination / f"{prefix}_config.json"
            atomic_write_json(target, config)
            written.append(target)

        if options.write_stats:
            target = destination / f"{prefix}_stats.csv"
            _write_stats(result, target)
            written.append(target)

        return written


def _copy(source: Path, target: Path) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    except OSError as exc:
        raise OutputError(f"Could not copy '{source}' to '{target}': {exc}") from exc


def _write_stats(result: RunResult, target: Path) -> None:
    rows: list[dict[str, object]] = []
    for sequence in result.sequences:
        rows.append(
            {
                "id": sequence.identifier,
                "group": sequence.group,
                "locus": sequence.locus,
                "length": sequence.length,
            }
        )
    try:
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["id", "group", "locus", "length"]
            )
            writer.writeheader()
            writer.writerows(rows)
    except OSError as exc:
        raise OutputError(f"Could not write stats file: {exc}") from exc
