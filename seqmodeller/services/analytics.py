"""Streaming FASTA indexing and lightweight analytics."""

from __future__ import annotations

import re
from pathlib import Path
from statistics import pstdev

from ..domain.molecules import get_molecule
from ..domain.results import SequenceInfo, SummaryStats

_META_RE = re.compile(r"\[([A-Za-z_]+)=([^\]]+)\]")


def parse_header(header: str) -> tuple[str, str, dict[str, str]]:
    text = header[1:].strip()
    if not text:
        return "", "", {}
    identifier, _, description = text.partition(" ")
    metadata = {key: value for key, value in _META_RE.findall(description)}
    return identifier, description, metadata


def index_fasta(path: str | Path, molecule_key: str = "dna") -> tuple[list[SequenceInfo], SummaryStats]:
    path = Path(path)
    molecule = get_molecule(molecule_key)
    sequences: list[SequenceInfo] = []
    composition: dict[str, int] = {}
    lengths: list[int] = []
    gc = 0
    gc_denominator = 0
    ambiguous = 0
    total_bases = 0

    current: SequenceInfo | None = None
    current_length = 0
    current_gc = 0
    current_gc_denominator = 0
    offset = 0

    with path.open("rb") as handle:
        for raw_line in handle:
            line = raw_line.decode("utf-8", errors="replace").strip()
            line_bytes = len(raw_line)
            if not line:
                offset += line_bytes
                continue
            if line.startswith(">"):
                if current is not None:
                    current.length = current_length
                    current.gc = (
                        current_gc / current_gc_denominator
                        if molecule.nucleic and current_gc_denominator
                        else None
                    )
                    sequences.append(current)
                    lengths.append(current_length)
                identifier, description, metadata = parse_header(line)
                current = SequenceInfo(
                    identifier=identifier,
                    description=description,
                    length=0,
                    group=metadata.get("group", ""),
                    locus=metadata.get("locus", ""),
                    offset=offset + line_bytes,
                    header_offset=offset,
                )
                current_length = 0
                current_gc = 0
                current_gc_denominator = 0
            else:
                sequence = "".join(line.split())
                current_length += len(sequence)
                total_bases += len(sequence)
                for symbol in sequence:
                    composition[symbol] = composition.get(symbol, 0) + 1
                    if symbol in molecule.gc_symbols:
                        gc += 1
                        current_gc += 1
                    if symbol in molecule.gc_denominator:
                        gc_denominator += 1
                        current_gc_denominator += 1
                    if symbol in molecule.ambiguous:
                        ambiguous += 1
            offset += line_bytes

    if current is not None:
        current.length = current_length
        current.gc = (
            current_gc / current_gc_denominator
            if molecule.nucleic and current_gc_denominator
            else None
        )
        sequences.append(current)
        lengths.append(current_length)

    if lengths:
        mean = total_bases / len(lengths)
        sd = pstdev(lengths) if len(lengths) > 1 else 0.0
    else:
        mean = sd = 0.0
    summary = SummaryStats(
        total_sequences=len(sequences),
        total_bases=total_bases,
        mean_length=mean,
        sd_length=sd,
        composition={
            symbol: count / total_bases for symbol, count in composition.items()
        }
        if total_bases
        else {},
        gc=(gc / gc_denominator) if molecule.nucleic and gc_denominator else None,
        ambiguous_fraction=(ambiguous / total_bases) if total_bases else 0.0,
    )
    return sequences, summary


def read_sequence(path: str | Path, info: SequenceInfo) -> str:
    chunks: list[str] = []
    with Path(path).open("rb") as handle:
        handle.seek(info.offset)
        for raw_line in handle:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            if line.startswith(">"):
                break
            chunks.append("".join(line.split()))
    return "".join(chunks)


def load_aligned_fasta(path: str | Path) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    identifier = ""
    description = ""
    chunks: list[str] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if identifier:
                    rows.append((identifier, description, "".join(chunks)))
                identifier, description, _meta = parse_header(line)
                chunks = []
            else:
                chunks.append(line)
    if identifier:
        rows.append((identifier, description, "".join(chunks)))
    return rows
