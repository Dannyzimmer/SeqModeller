from __future__ import annotations

from seqmodeller.domain.models import (
    MODE_ALIGNMENT,
    SAMPLE_SEED_INDEPENDENT,
    SAMPLE_SEED_SHARED,
    AppState,
    SampleSpec,
    derive_sample_seed,
)
from seqmodeller.domain.serialization import (
    sample_to_alignment_config,
    state_from_document,
    state_to_document,
)
from seqmodeller.domain.validation import has_errors, validate_experiment


def make_state() -> AppState:
    state = AppState(mode=MODE_ALIGNMENT)
    state.settings.seed = 42
    batch = state.new_batch("chr1")
    batch.min_len = 1000
    batch.max_len = 1000
    state.reference.batches["chr1"] = batch
    group = state.new_group("G1")
    group.count = 1
    group.region_min = 100
    group.region_max = 120
    group.identity = 0.95
    group.variable_positions = 0.05
    state.add_group(group)
    return state


def test_effective_sample_seed_modes():
    state = make_state()
    sample = SampleSpec("s1")
    assert state.effective_sample_seed(sample, 42) == 42
    state.sample_seed_mode = SAMPLE_SEED_INDEPENDENT
    assert state.effective_sample_seed(sample, 42) == derive_sample_seed(42, "s1")
    sample.seed = 7
    assert state.effective_sample_seed(sample, 42) == 7


def test_sample_config_uses_counts_and_omits_zero_groups():
    state = make_state()
    group = state.new_group("G2")
    group.region_min = 100
    group.region_max = 120
    group.variable_positions = 0.0
    state.add_group(group)
    sample = SampleSpec("s1", {"G1": 3, "G2": 0})
    config = sample_to_alignment_config(state, sample, 123)
    assert config["seed"] == 123
    assert [item["id"] for item in config["groups"]] == ["G1"]
    assert config["groups"][0]["count"] == 3


def test_document_roundtrip_preserves_samples_and_metadata():
    state = make_state()
    state.metadata = {"project": "demo"}
    state.sample_seed_mode = SAMPLE_SEED_INDEPENDENT
    state.samples = [
        SampleSpec(
            "patient_01",
            {"G1": 3},
            seed=9,
            metadata={
                "sample": "Patient A",
                "condition": "tumor",
                "timepoint": "baseline",
                "replica": "1",
                "batch": "B1",
            },
        )
    ]
    document = state_to_document(state)
    restored, issues = state_from_document(document)
    assert not issues
    assert restored.metadata == {"project": "demo"}
    assert restored.sample_seed_mode == SAMPLE_SEED_INDEPENDENT
    assert len(restored.samples) == 1
    sample = restored.samples[0]
    assert sample.sample_id == "patient_01"
    assert sample.seed == 9
    assert sample.metadata["condition"] == "tumor"
    assert sample.group_counts == {"G1": 3}


def test_legacy_document_has_no_samples():
    state = make_state()
    document = state_to_document(state)
    document.pop("samples", None)
    document.pop("metadata", None)
    document.pop("sample_seed_mode", None)
    restored, issues = state_from_document(document)
    assert not issues
    assert restored.samples == []
    assert restored.metadata == {}
    assert restored.sample_seed_mode == SAMPLE_SEED_SHARED


def test_cohort_validation_checks_counts_and_variable_positions():
    state = make_state()
    state.samples = [
        SampleSpec("ok", {"G1": 2}),
        SampleSpec("single", {"G1": 1}),
        SampleSpec("empty", {"G1": 0}),
        SampleSpec("negative", {"G1": -1}),
    ]
    issues = validate_experiment(state)
    assert has_errors(issues)
    messages = "\n".join(issue.message for issue in issues)
    assert "variable_positions must be 0 for a single sequence" in messages
    assert "define at least one group count greater than zero" in messages
    assert "must be zero or greater" in messages
    # The count=2 sample must not be rejected because the base group count is 1.
    ok_issues = [
        issue
        for issue in issues
        if issue.path.startswith("samples[0]")
    ]
    assert not ok_issues


def test_duplicate_sample_ids_are_reported():
    state = make_state()
    state.samples = [
        SampleSpec("dup", {"G1": 2}),
        SampleSpec("dup", {"G1": 2}),
    ]
    issues = validate_experiment(state)
    assert any("duplicate sample id" in issue.message for issue in issues)


def test_saved_engine_config_preserves_samples_in_extension_block():
    from seqmodeller.domain.serialization import (
        config_to_state,
        state_to_saved_config,
    )

    state = make_state()
    state.metadata = {"project": "demo"}
    state.sample_seed_mode = SAMPLE_SEED_INDEPENDENT
    state.samples = [
        SampleSpec(
            "patient_01",
            {"G1": 2},
            metadata={"sample": "Patient A", "condition": "tumor"},
        )
    ]
    saved = state_to_saved_config(state)
    assert saved["seqmodeller"]["samples"][0]["sample_id"] == "patient_01"
    restored, issues = config_to_state(saved)
    assert not issues
    assert restored.metadata == {"project": "demo"}
    assert restored.sample_seed_mode == SAMPLE_SEED_INDEPENDENT
    assert restored.samples[0].metadata["condition"] == "tumor"
    assert restored.samples[0].group_counts == {"G1": 2}


def test_document_wrapper_roundtrip_keeps_cohort():
    from seqmodeller.domain.serialization import state_from_document, state_to_document

    state = make_state()
    state.samples = [SampleSpec("s1", {"G1": 2})]
    restored, issues = state_from_document(state_to_document(state))
    assert not issues
    assert restored.samples[0].sample_id == "s1"
