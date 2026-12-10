"""GFF3 and GTF parsing for the annotation results view."""

from __future__ import annotations

import gzip
import re
from pathlib import Path

from ..domain.results import AnnotationFeatureInfo

_GTF_ATTRIBUTE = re.compile(r'([A-Za-z0-9_]+)\s+"([^"]*)"')


def _open_text(path: Path):
    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def read_gff3(path: str | Path) -> list[AnnotationFeatureInfo]:
    from urllib.parse import unquote

    features: list[AnnotationFeatureInfo] = []
    with _open_text(Path(path)) as handle:
        for line in handle:
            line = line.rstrip("\n\r")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 9:
                continue
            seqid, source, feature_type, start, end, score, strand, phase, raw = parts
            attributes: dict[str, str] = {}
            for chunk in raw.split(";"):
                if not chunk:
                    continue
                key, separator, value = chunk.partition("=")
                if separator:
                    attributes[key] = unquote(value)
            try:
                start_value = int(start)
                end_value = int(end)
            except ValueError:
                continue
            features.append(
                AnnotationFeatureInfo(
                    seqid=seqid,
                    feature_type=feature_type,
                    start=start_value,
                    end=end_value,
                    strand=strand,
                    group=attributes.get("group", ""),
                    locus=attributes.get("locus", ""),
                    source=source,
                    score=score,
                    phase=phase,
                    attributes=attributes,
                )
            )
    return features


def read_gtf(path: str | Path) -> list[AnnotationFeatureInfo]:
    features: list[AnnotationFeatureInfo] = []
    with _open_text(Path(path)) as handle:
        for line in handle:
            line = line.rstrip("\n\r")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 9:
                continue
            seqid, source, feature_type, start, end, score, strand, phase, raw = parts
            attributes = dict(_GTF_ATTRIBUTE.findall(raw))
            try:
                start_value = int(start)
                end_value = int(end)
            except ValueError:
                continue
            features.append(
                AnnotationFeatureInfo(
                    seqid=seqid,
                    feature_type=feature_type,
                    start=start_value,
                    end=end_value,
                    strand=strand,
                    group=attributes.get("group", "")
                    or attributes.get("gene_id", ""),
                    locus=attributes.get("locus", ""),
                    source=source,
                    score=score,
                    phase=phase,
                    attributes=attributes,
                )
            )
    return features


def read_annotations(
    gff_path: str | Path | None, gtf_path: str | Path | None
) -> list[AnnotationFeatureInfo]:
    if gff_path is not None and Path(gff_path).exists():
        return read_gff3(gff_path)
    if gtf_path is not None and Path(gtf_path).exists():
        return read_gtf(gtf_path)
    return []
