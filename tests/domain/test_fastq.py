from __future__ import annotations

from seqmodeller.domain.fastq import FastqSpec
from seqmodeller.domain.models import MODE_ALIGNMENT, AppState
from seqmodeller.domain.serialization import (
    alignment_config_to_state,
    config_to_state,
    state_from_document,
    state_to_alignment_config,
    state_to_config,
    state_to_document,
)
from seqmodeller.domain.validation import has_errors, validate_experiment


def test_absent_fastq_block_is_disabled():
    state, issues = config_to_state(
        {
            "sequences": [
                {"base_id": "OLD", "generate": 1, "min_len": 5, "max_len": 10}
            ]
        }
    )
    assert not issues
    assert not state.fastq.enabled
    assert "fastq" not in state_to_config(state)


def test_random_fastq_roundtrip():
    state = AppState()
    batch = state.new_batch("READS")
    state.add_batch(batch)
    state.fastq = FastqSpec(
        enabled=True,
        paired_end=True,
        cycles=150,
        pairs_per_sequence=2,
        insert_min=200,
        insert_max=400,
        insert_mean=300.0,
        quality_mode="normal",
        quality_mean=35.0,
        quality_sd=2.5,
        quality_min=20,
        quality_max=40,
        simulate_errors=True,
        encoding="phred+64",
        compressed=True,
    )
    config = state_to_config(state)
    assert config["fastq"]["paired_end"] is True
    assert config["fastq"]["insert_size"] == {"min": 200, "max": 400, "mean": 300.0}
    assert config["fastq"]["quality"]["mode"] == "normal"

    restored, issues = config_to_state(config)
    assert not issues
    spec = restored.fastq
    assert spec.enabled and spec.paired_end
    assert spec.read_length == 150
    assert spec.quality_mode == "normal"
    assert spec.quality_max == 40
    assert spec.encoding == "phred+64"
    document = state_to_document(state)
    restored_doc, doc_issues = state_from_document(document)
    assert not doc_issues
    assert restored_doc.fastq.compressed is True


def test_alignment_fastq_roundtrip():
    state = AppState(mode=MODE_ALIGNMENT)
    batch = state.new_batch("chr1")
    batch.min_len = 1000
    batch.max_len = 1000
    state.reference.batches["chr1"] = batch
    group = state.new_group("G1")
    state.add_group(group)
    state.fastq = FastqSpec(enabled=True, cycles=100, quality_mode="uniform")
    config = state_to_alignment_config(state)
    assert config["fastq"]["cycles"] == 100
    restored, issues = alignment_config_to_state(config)
    assert not issues
    assert restored.fastq.enabled
    assert restored.fastq.quality_mode == "uniform"


def test_paired_end_requires_read_length():
    state = AppState()
    state.add_batch(state.new_batch("R"))
    state.fastq = FastqSpec(enabled=True, paired_end=True, cycles=None)
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("cycles is required" in issue.message for issue in issues)


def test_fastq_is_unavailable_for_protein():
    state = AppState()
    state.settings.molecule = "protein"
    batch = state.new_batch("P")
    state.add_batch(batch)
    state.fastq = FastqSpec(enabled=True)
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("only available for DNA or RNA" in issue.message for issue in issues)


def test_quality_values_respect_encoding_limit():
    state = AppState()
    state.add_batch(state.new_batch("R"))
    state.fastq = FastqSpec(
        enabled=True, encoding="phred+64", quality_mode="constant", quality_value=80
    )
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("between 0 and 62" in issue.message for issue in issues)


def _dna_state() -> AppState:
    state = AppState()
    state.add_batch(state.new_batch("R"))
    return state


def test_cycles_are_canonical_and_read_length_is_an_alias():
    state = _dna_state()
    state.fastq = FastqSpec(enabled=True, cycles=5, adapter_3prime="AGAT")
    config = state_to_config(state)
    assert config["fastq"]["cycles"] == 5
    assert config["fastq"]["adapter_3prime"] == "AGAT"
    assert "read_length" not in config["fastq"]

    alias = config_to_state(
        {
            "sequences": [
                {"base_id": "R", "generate": 1, "min_len": 5, "max_len": 5}
            ],
            "fastq": {"read_length": 5},
        }
    )
    assert alias[0].fastq.cycles == 5
    assert state_to_config(alias[0])["fastq"]["cycles"] == 5


def test_cycles_and_read_length_conflict_is_reported():
    state, issues = config_to_state(
        {
            "sequences": [
                {"base_id": "R", "generate": 1, "min_len": 5, "max_len": 5}
            ],
            "fastq": {"cycles": 5, "read_length": 6},
        }
    )
    assert state.fastq.cycles == 5
    assert any("must match" in issue.message for issue in issues)


def test_adapter_requires_cycles():
    state = _dna_state()
    state.fastq = FastqSpec(enabled=True, cycles=None, adapter_3prime="AGAT")
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("cycles is required" in issue.message for issue in issues)


def test_adapter_alphabet_must_match_molecule():
    state = _dna_state()
    state.fastq = FastqSpec(enabled=True, cycles=10, adapter_3prime="AGAZ")
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("outside the DNA alphabet" in issue.message for issue in issues)

    rna_state = AppState()
    rna_state.settings.molecule = "rna"
    rna_state.add_batch(rna_state.new_batch("R"))
    rna_state.fastq = FastqSpec(enabled=True, cycles=10, adapter_3prime="AGAT")
    issues = validate_experiment(rna_state)
    assert has_errors(issues)
    assert any("outside the RNA alphabet" in issue.message for issue in issues)


def test_paired_insert_below_cycles_requires_covering_adapter():
    state = _dna_state()
    state.fastq = FastqSpec(
        enabled=True,
        paired_end=True,
        cycles=150,
        insert_min=100,
        insert_max=120,
        insert_mean=110,
    )
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("cannot be lower than cycles" in issue.message for issue in issues)

    state.fastq.adapter_3prime = "A" * 50
    assert not has_errors(validate_experiment(state))

    state.fastq.adapter_3prime = "A" * 49
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("must be at least 50 bases" in issue.message for issue in issues)


def test_single_end_short_adapter_is_a_warning():
    state = _dna_state()
    state.fastq = FastqSpec(
        enabled=True, cycles=10, adapter_3prime="AGAT"
    )
    issues = validate_experiment(state)
    assert not has_errors(issues)
    assert any(
        issue.severity == "warning" and "final split read" in issue.message
        for issue in issues
    )
