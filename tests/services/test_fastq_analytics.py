from __future__ import annotations

import gzip
from pathlib import Path

from seqmodeller.services.fastq_analytics import analyze_fastq, iter_fastq


def _record(
    identifier: str,
    sequence: str,
    scores: list[int],
    *,
    description: str = "",
    offset: int = 33,
) -> str:
    quality = "".join(chr(score + offset) for score in scores)
    header = f"@{identifier}"
    if description:
        header += f" {description}"
    return f"{header}\n{sequence}\n+\n{quality}\n"


def test_single_end_statistics(tmp_path: Path):
    path = tmp_path / "reads.fastq"
    path.write_text(
        _record("READ1", "ACGT", [30, 30, 30, 30])
        + _record("READ2", "ACGTA", [20, 20, 20, 20, 20]),
        encoding="utf-8",
    )
    stats = analyze_fastq(path)
    assert stats.read_count == 2
    assert stats.read_count_r1 == 2
    assert stats.read_count_r2 == 0
    assert stats.length_counts == {4: 1, 5: 1}
    assert stats.mean_quality == 220 / 9
    assert stats.quality_by_position == [25.0, 25.0, 25.0, 25.0, 20.0]
    assert not stats.truncated


def test_paired_and_gzip_statistics(tmp_path: Path):
    r1 = tmp_path / "reads_R1.fastq.gz"
    r2 = tmp_path / "reads_R2.fastq.gz"
    with gzip.open(r1, "wt", encoding="utf-8") as handle:
        handle.write(
            _record(
                "R1/1",
                "AAAA",
                [35, 35, 35, 35],
                description="[pair=1] [fragment_start=10] [fragment_end=30] [read=1]",
            )
        )
    with gzip.open(r2, "wt", encoding="utf-8") as handle:
        handle.write(
            _record(
                "R1/2",
                "TTTT",
                [35, 35, 35, 35],
                description="[pair=1] [fragment_start=10] [fragment_end=30] [read=2]",
            )
        )
    stats = analyze_fastq(r1, r2)
    assert stats.paired
    assert stats.read_count == 2
    assert stats.read_count_r1 == 1
    assert stats.read_count_r2 == 1
    assert stats.insert_sizes == [20]
    assert stats.mean_insert_size == 20.0
    assert {read.read_number for read in stats.reads} == {1, 2}


def test_simulated_errors_and_custom_encoding(tmp_path: Path):
    path = tmp_path / "reads.fastq"
    path.write_text(
        _record(
            "ERR",
            "AAAA",
            [40, 40, 40, 40],
            description="[simulated_errors=true] [group=G1]",
            offset=64,
        ),
        encoding="utf-8",
    )
    stats = analyze_fastq(path, encoding="phred+64")
    assert stats.quality_offset == 64
    assert stats.simulated_error_reads == 1
    assert stats.reads[0].group == "G1"
    assert stats.reads[0].simulated_errors is True
    assert stats.mean_quality == 40.0


def test_incomplete_record_is_ignored(tmp_path: Path):
    path = tmp_path / "reads.fastq"
    path.write_text("@ONLY_HEADER\n", encoding="utf-8")
    assert list(iter_fastq(path)) == []
    stats = analyze_fastq(path)
    assert stats.read_count == 0


def test_adapter_readthrough_statistics(tmp_path: Path):
    path = tmp_path / "reads.fastq"
    path.write_text(
        _record(
            "READ1",
            "ACGTACAGAT",
            [30] * 10,
            description="[cycles=10] [adapter_readthrough=true]",
        ),
        encoding="utf-8",
    )
    stats = analyze_fastq(
        path, cycles=10, adapter_3prime="AGATCGGAAG"
    )
    assert stats.cycles == 10
    assert stats.adapter_3prime == "AGATCGGAAG"
    assert stats.adapter_readthrough_reads == 1
    read = stats.reads[0]
    assert read.adapter_readthrough is True
    assert read.cycles == 10
