"""Cohort sample sheets and reproducibility manifests."""

from __future__ import annotations

import copy
import csv
import hashlib
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain.models import (
    SAMPLE_METADATA_KEYS,
    AppState,
    SampleSpec,
)
from ..domain.results import CohortRunResult
from ..domain.serialization import state_to_alignment_config, state_to_document
from ..paths import app_version

MANIFEST_SCHEMA_VERSION = 1
SAMPLE_SHEET_COLUMNS = ("sample_id", "sample", "condition", "timepoint", "replica", "seed")


def safe_sample_name(value: str) -> str:
    text = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in value.strip()
    )
    return text or "sample"


def cohort_document(state: AppState, reference_seed: int) -> dict[str, Any]:
    """Document wrapper pinned to the resolved reference seed."""
    snapshot = copy.deepcopy(state)
    snapshot.settings.seed = reference_seed
    return state_to_document(snapshot)


def _relative(path: Path | None, base: Path) -> str:
    if path is None:
        return ""
    try:
        return str(path.resolve().relative_to(base.resolve()))
    except (OSError, ValueError):
        return str(path)


def sample_sheet_columns(state: AppState) -> list[str]:
    extra = sorted(
        {
            key
            for sample in state.samples
            for key in sample.metadata
            if key not in SAMPLE_METADATA_KEYS
        }
    )
    return [
        *SAMPLE_SHEET_COLUMNS,
        *[group.group_id for group in state.groups],
        *extra,
    ]


def _sample_row(state: AppState, sample: SampleSpec, columns: list[str]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "sample_id": sample.sample_id,
        "sample": sample.metadata.get("sample", ""),
        "condition": sample.metadata.get("condition", ""),
        "timepoint": sample.metadata.get("timepoint", ""),
        "replica": sample.metadata.get("replica", ""),
        "seed": sample.seed if sample.seed is not None else "",
    }
    for group in state.groups:
        row[group.group_id] = sample.count_for(group.group_id)
    for key in columns:
        if key in row:
            continue
        row[key] = sample.metadata.get(key, "")
    return row


def write_samples_csv(
    state: AppState, path: str | Path, samples: Iterable[SampleSpec] | None = None
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    columns = sample_sheet_columns(state)
    rows = [
        _sample_row(state, sample, columns)
        for sample in (samples if samples is not None else state.samples)
    ]
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return target


def read_samples_csv(
    path: str | Path, group_ids: Iterable[str]
) -> tuple[list[SampleSpec], list[str]]:
    groups = set(group_ids)
    samples: list[SampleSpec] = []
    errors: list[str] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return [], ["The sample sheet is empty"]
        for row_number, row in enumerate(reader, start=2):
            sample_id = str(row.get("sample_id", "")).strip()
            if not sample_id:
                errors.append(f"Row {row_number}: sample_id is required")
                continue
            counts: dict[str, int] = {}
            for group_id in groups:
                raw = str(row.get(group_id, "") or "").strip()
                if not raw:
                    counts[group_id] = 0
                    continue
                try:
                    counts[group_id] = int(raw)
                except ValueError:
                    errors.append(
                        f"Row {row_number}: count '{raw}' for group "
                        f"'{group_id}' is not an integer"
                    )
            seed: int | None = None
            raw_seed = str(row.get("seed", "") or "").strip()
            if raw_seed:
                try:
                    seed = int(raw_seed)
                except ValueError:
                    errors.append(
                        f"Row {row_number}: seed '{raw_seed}' is not an integer"
                    )
            metadata = {
                key: str(row.get(key, "") or "")
                for key in SAMPLE_METADATA_KEYS
                if str(row.get(key, "") or "")
            }
            for key in row:
                if (
                    key
                    and key not in SAMPLE_SHEET_COLUMNS
                    and key not in groups
                    and row.get(key) not in (None, "")
                ):
                    metadata[key] = str(row[key])
            samples.append(
                SampleSpec(
                    sample_id=sample_id,
                    group_counts=counts,
                    seed=seed,
                    metadata=metadata,
                )
            )
    return samples, errors


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(
    cohort: CohortRunResult,
    state: AppState,
    *,
    base_dir: Path,
    engine_version: str = "",
    include_checksums: bool = False,
) -> dict[str, Any]:
    samples: list[dict[str, Any]] = []
    for result in cohort.samples:
        sample = state.sample_by_id(result.sample_id)
        files: dict[str, Any] = {
            "sequences": _relative(result.sequences_file, base_dir),
            "report": _relative(result.report_path, base_dir),
            "config": _relative(result.config_path, base_dir),
            "fastq_r1": _relative(result.fastq_r1_path, base_dir),
            "fastq_r2": _relative(result.fastq_r2_path, base_dir),
            "aligned": {
                group_id: _relative(path, base_dir)
                for group_id, path in sorted(result.aligned_files.items())
            },
        }
        checksums: dict[str, str] = {}
        if include_checksums:
            for key in ("sequences", "report", "fastq_r1", "fastq_r2"):
                relative = files.get(key, "")
                if not relative:
                    continue
                candidate = base_dir / relative
                if candidate.is_file():
                    checksums[key] = _checksum(candidate)
            for group_id, relative in files["aligned"].items():
                candidate = base_dir / relative
                if candidate.is_file():
                    checksums[f"aligned:{group_id}"] = _checksum(candidate)
        samples.append(
            {
                "sample_id": result.sample_id,
                "label": sample.label if sample is not None else result.sample_name,
                "metadata": dict(sample.metadata) if sample is not None else dict(result.sample_metadata),
                "effective_seed": result.seed,
                "counts": state.sample_counts(sample) if sample is not None else {},
                "files": files,
                "checksums": checksums,
            }
        )

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "app": {"name": "SeqModeller", "version": app_version()},
        "engine": {"name": "fastamodeller", "version": engine_version},
        "experiment": {
            "name": state.name,
            "mode": state.mode,
            "molecule": state.settings.molecule,
            "metadata": dict(state.metadata),
        },
        "sample_seed_mode": state.sample_seed_mode,
        "reference_seed": cohort.reference_seed,
        "reference_path": _relative(cohort.reference_path, base_dir),
        "config": {**_alignment_config(state), "seed": cohort.reference_seed},
        "annotations": _annotation_manifest(
            cohort, base_dir, include_checksums=include_checksums
        ),
        "samples": samples,
    }


def _annotation_manifest(
    cohort: CohortRunResult,
    base_dir: Path,
    *,
    include_checksums: bool,
) -> dict[str, Any]:
    gff3 = _relative(cohort.gff_path, base_dir)
    gtf = _relative(cohort.gtf_path, base_dir)
    checksums: dict[str, str] = {}
    if include_checksums:
        for key, path in (("gff3", cohort.gff_path), ("gtf", cohort.gtf_path)):
            if path is not None and path.is_file():
                checksums[key] = _checksum(path)
    return {
        "seed": cohort.reference_seed,
        "gff3": gff3,
        "gtf": gtf,
        "checksums": checksums,
    }


def _alignment_config(state: AppState) -> dict[str, Any]:
    return state_to_alignment_config(state)
