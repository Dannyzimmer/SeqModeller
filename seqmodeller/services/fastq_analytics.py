"""Streaming FASTQ analytics used by the read inspector and charts."""

from __future__ import annotations

import gzip
import re
from collections.abc import Iterator
from pathlib import Path

from ..domain.results import FastqReadInfo, FastqStats

_META_RE = re.compile(r"\[([A-Za-z_]+)=([^\]]+)\]")
_ENCODING_OFFSETS = {"phred+33": 33, "phred+64": 64}
_INSERT_SAMPLE_LIMIT = 5000


def _open_text(path: Path):
    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def iter_fastq(path: str | Path) -> Iterator[tuple[str, str, str]]:
    """Yield ``(header, sequence, quality)`` tuples from plain or gzip FASTQ."""
    with _open_text(Path(path)) as handle:
        while True:
            header = handle.readline()
            if not header:
                return
            header = header.rstrip("\n\r")
            if not header:
                continue
            if not header.startswith("@"):
                # Skip malformed leading data instead of aborting the analysis.
                continue
            sequence = handle.readline().rstrip("\n\r")
            plus = handle.readline()
            quality = handle.readline().rstrip("\n\r")
            if not plus:
                return
            yield header, sequence, quality


def _split_header(header: str) -> tuple[str, str, dict[str, str]]:
    text = header[1:].strip()
    if not text:
        return "", "", {}
    identifier, _, description = text.partition(" ")
    metadata = {key: value for key, value in _META_RE.findall(description)}
    return identifier, description, metadata


def _as_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class _Accumulator:
    def __init__(
        self,
        encoding: str,
        paired: bool,
        max_reads: int,
        *,
        cycles: int | None = None,
        adapter_3prime: str = "",
    ) -> None:
        self.stats = FastqStats(
            paired=paired,
            encoding=encoding,
            quality_offset=_ENCODING_OFFSETS.get(encoding, 33),
            cycles=cycles,
            adapter_3prime=adapter_3prime,
        )
        self._quality_sums: list[int] = []
        self._quality_positions: list[int] = []
        self._sample_limit = max_reads // 2 if paired else max_reads
        self._max_reads = max_reads

    def add_file(self, path: Path, read_number: int) -> None:
        if not path.exists():
            return
        for header, sequence, quality in iter_fastq(path):
            self._add(header, sequence, quality, read_number)

    def _add(self, header: str, sequence: str, quality: str, read_number: int) -> None:
        stats = self.stats
        identifier, description, metadata = _split_header(header)
        scores = [
            max(0, min(255, ord(character) - stats.quality_offset))
            for character in quality
        ]
        length = len(sequence)
        stats.read_count += 1
        if read_number == 2:
            stats.read_count_r2 += 1
        else:
            stats.read_count_r1 += 1
        stats.length_counts[length] = stats.length_counts.get(length, 0) + 1
        for score in scores:
            stats.quality_counts[score] = stats.quality_counts.get(score, 0) + 1
        while len(self._quality_sums) < len(scores):
            self._quality_sums.append(0)
            self._quality_positions.append(0)
        for position, score in enumerate(scores):
            self._quality_sums[position] += score
            self._quality_positions[position] += 1

        simulated = metadata.get("simulated_errors", "").lower() == "true"
        if simulated:
            stats.simulated_error_reads += 1
        read_cycles = _as_int(metadata.get("cycles"))
        if read_cycles is not None and stats.cycles is None:
            stats.cycles = read_cycles
        adapter_readthrough = (
            metadata.get("adapter_readthrough", "").lower() == "true"
        )
        if adapter_readthrough:
            stats.adapter_readthrough_reads += 1
        pair_index = _as_int(metadata.get("pair")) or 0
        fragment_start = _as_int(metadata.get("fragment_start"))
        fragment_end = _as_int(metadata.get("fragment_end"))
        if (
            read_number == 1
            and fragment_start is not None
            and fragment_end is not None
            and len(stats.insert_sizes) < _INSERT_SAMPLE_LIMIT
        ):
            stats.insert_sizes.append(fragment_end - fragment_start)

        mean_quality = sum(scores) / len(scores) if scores else 0.0
        if len(stats.reads) < self._sample_limit:
            stats.reads.append(
                FastqReadInfo(
                    identifier=identifier,
                    description=description,
                    sequence=sequence,
                    quality=quality,
                    read_number=read_number,
                    mean_quality=mean_quality,
                    min_quality=min(scores) if scores else 0,
                    simulated_errors=simulated,
                    pair_index=pair_index,
                    fragment_start=fragment_start,
                    fragment_end=fragment_end,
                    group=metadata.get("group", ""),
                    cycles=read_cycles,
                    adapter_readthrough=adapter_readthrough,
                )
            )

    def finish(self) -> FastqStats:
        stats = self.stats
        total_scores = sum(stats.quality_counts.values())
        if total_scores:
            stats.mean_quality = (
                sum(score * count for score, count in stats.quality_counts.items())
                / total_scores
            )
            stats.min_quality = min(stats.quality_counts)
            stats.max_quality = max(stats.quality_counts)
        stats.quality_by_position = [
            total / count if count else 0.0
            for total, count in zip(self._quality_sums, self._quality_positions, strict=False)
        ]
        if stats.read_count > len(stats.reads):
            stats.truncated = True
        return stats


def analyze_fastq(
    r1_path: str | Path,
    r2_path: str | Path | None = None,
    *,
    encoding: str = "phred+33",
    max_reads: int = 5000,
    cycles: int | None = None,
    adapter_3prime: str = "",
) -> FastqStats:
    """Aggregate statistics for a single-end or paired-end FASTQ run."""
    paired = r2_path is not None
    accumulator = _Accumulator(
        encoding,
        paired,
        max(0, max_reads),
        cycles=cycles,
        adapter_3prime=adapter_3prime,
    )
    accumulator.add_file(Path(r1_path), read_number=1)
    if r2_path is not None:
        accumulator.add_file(Path(r2_path), read_number=2)
    return accumulator.finish()
