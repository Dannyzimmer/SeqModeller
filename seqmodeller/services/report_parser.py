"""Parsers for fastamodeller text reports."""

from __future__ import annotations

from pathlib import Path

from ..domain.results import (
    AlignmentGroupStats,
    AlignmentReport,
    AlignmentSequenceStats,
    RandomBatchStats,
    RandomReport,
)


def _rows(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    index = start
    while index < len(lines):
        line = lines[index]
        if line and not line.startswith("\t"):
            break
        if not line:
            index += 1
            continue
        rows.append(line[1:].split("\t"))
        index += 1
    return rows, index


def parse_random_report(path: str | Path) -> RandomReport:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    report = RandomReport()
    current: RandomBatchStats | None = None
    section = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        if line == "SEED":
            if index + 1 < len(lines):
                try:
                    report.seed = int(lines[index + 1].strip().lstrip("\t"))
                except ValueError:
                    report.seed = 0
            index += 2
            continue
        if line == "BATCH":
            rows, index = _rows(lines, index + 1)
            if len(rows) >= 2:
                data = rows[1]
                current = RandomBatchStats(
                    base_id=data[1],
                    sequence_num=int(data[0]),
                    ave_len=float(data[2]),
                    sd_len=float(data[3]),
                    ambiguous_fraction=float(data[4]),
                    gc=float(data[5]) if len(data) > 5 else None,
                )
                report.batches.append(current)
            continue
        if line in {"COMPOSITION", "INSERTS", "REPEATS"}:
            section = line
            rows, index = _rows(lines, index + 1)
            if current is None:
                continue
            for row in rows[1:]:
                if section == "COMPOSITION" and len(row) >= 2:
                    current.composition[row[0]] = float(row[1])
                elif section == "INSERTS" and len(row) >= 5:
                    current.inserts.append(
                        (row[4], int(row[0]), int(row[1]), int(row[2]), int(row[3]))
                    )
                elif section == "REPEATS" and len(row) >= 4:
                    current.repeats.append(
                        (row[3], int(row[0]), int(row[1]), int(row[2]))
                    )
            continue
        index += 1
    return report


def parse_alignment_report(path: str | Path) -> AlignmentReport:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    report = AlignmentReport()
    groups: dict[str, AlignmentGroupStats] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        if line == "SEED":
            if index + 1 < len(lines):
                try:
                    report.seed = int(lines[index + 1].strip().lstrip("\t"))
                except ValueError:
                    report.seed = 0
            index += 2
            continue
        if line == "GROUP":
            rows, index = _rows(lines, index + 1)
            for row in rows[1:]:
                if len(row) < 17:
                    continue
                group = AlignmentGroupStats(
                    group_id=row[0],
                    locus=row[1],
                    sequence_count=int(row[2]),
                    region_length=int(row[3]),
                    alignment_length=int(row[4]),
                    identity_target=float(row[5]),
                    identity_observed=float(row[6]),
                    gap_rate_target=float(row[7]),
                    gap_rate_observed=float(row[8]),
                    variable_positions_target=float(row[9]),
                    variable_positions_observed=float(row[10]),
                    gap_runs=int(row[11]),
                    deletions=int(row[12]),
                    insertions=int(row[13]),
                    gap_min=int(row[14]),
                    gap_mean=float(row[15]),
                    gap_max=int(row[16]),
                )
                groups[group.group_id] = group
                report.groups.append(group)
            continue
        if line == "SEQUENCES":
            rows, index = _rows(lines, index + 1)
            for row in rows[1:]:
                if len(row) < 13:
                    continue
                group_stats = groups.get(row[1])
                if group_stats is None:
                    continue
                group_stats.sequences.append(
                    AlignmentSequenceStats(
                        identifier=row[0],
                        group=row[1],
                        locus=row[2],
                        length=int(row[3]),
                        aligned_length=int(row[4]),
                        identity=float(row[5]),
                        gap_rate=float(row[6]),
                        deletions=int(row[7]),
                        insertions=int(row[8]),
                        gap_runs=int(row[9]),
                        gap_min=int(row[10]),
                        gap_mean=float(row[11]),
                        gap_max=int(row[12]),
                    )
                )
            continue
        index += 1
    return report


def parse_report(path: str | Path) -> RandomReport | AlignmentReport:
    text = Path(path).read_text(encoding="utf-8")
    if "\nGROUP\n" in text or text.startswith("GROUP\n"):
        return parse_alignment_report(path)
    return parse_random_report(path)
