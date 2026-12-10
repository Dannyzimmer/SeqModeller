from __future__ import annotations

import gzip
from pathlib import Path

from seqmodeller.services.annotation_reader import (
    read_annotations,
    read_gff3,
    read_gtf,
)


def test_read_gff3(tmp_path: Path):
    path = tmp_path / "reference.gff3"
    path.write_text(
        "##gff-version 3\n"
        "##sequence-region chr1 1 100\n"
        "chr1\tfastaModeller\tgene\t10\t30\t.\t+\t.\t"
        "ID=gene:G1;Name=G1;group=G1;locus=chr1:10-30\n",
        encoding="utf-8",
    )
    features = read_gff3(path)
    assert len(features) == 1
    feature = features[0]
    assert feature.seqid == "chr1"
    assert feature.feature_type == "gene"
    assert feature.start == 10
    assert feature.end == 30
    assert feature.group == "G1"
    assert feature.locus == "chr1:10-30"


def test_read_gtf_and_gzip(tmp_path: Path):
    path = tmp_path / "reference.gtf.gz"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(
            'chr1\tfastaModeller\tgene\t10\t30\t.\t+\t.\t'
            'gene_id "G1"; gene_name "G1"; group "G1"; locus "chr1:10-30";\n'
        )
    features = read_gtf(path)
    assert len(features) == 1
    assert features[0].group == "G1"
    assert features[0].locus == "chr1:10-30"


def test_read_annotations_prefers_gff3(tmp_path: Path):
    gff = tmp_path / "reference.gff3"
    gff.write_text(
        "##gff-version 3\n"
        "chr1\tfastaModeller\texon\t1\t10\t.\t+\t.\t"
        "ID=exon:G1;group=G1;locus=chr1:1-10\n",
        encoding="utf-8",
    )
    gtf = tmp_path / "reference.gtf"
    gtf.write_text(
        'chr1\tfastaModeller\tgene\t1\t20\t.\t+\t.\tgene_id "G2"; group "G2";\n',
        encoding="utf-8",
    )
    features = read_annotations(gff, gtf)
    assert len(features) == 1
    assert features[0].group == "G1"
    assert read_annotations(None, None) == []
