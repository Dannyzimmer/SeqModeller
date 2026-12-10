from __future__ import annotations

from seqmodeller.domain.models import (
    MODE_ALIGNMENT,
    SAMPLE_SEED_INDEPENDENT,
    AnnotationSpec,
    AppState,
)
from seqmodeller.domain.serialization import (
    config_to_state,
    state_from_document,
    state_to_document,
    state_to_saved_config,
)
from seqmodeller.domain.validation import has_errors, validate_experiment


def make_state() -> AppState:
    state = AppState(mode=MODE_ALIGNMENT)
    batch = state.new_batch("chr1")
    batch.min_len = 1000
    batch.max_len = 1000
    state.reference.batches["chr1"] = batch
    group = state.new_group("G1")
    group.region_min = 100
    group.region_max = 120
    state.add_group(group)
    state.annotations = AnnotationSpec(gff3=True, gtf=True)
    return state


def test_document_roundtrip_preserves_annotations():
    state = make_state()
    restored, issues = state_from_document(state_to_document(state))
    assert not issues
    assert restored.annotations.gff3 is True
    assert restored.annotations.gtf is True


def test_saved_engine_config_keeps_annotation_preferences():
    state = make_state()
    saved = state_to_saved_config(state)
    assert saved["seqmodeller"]["annotations"] == {"gff3": True, "gtf": True}
    restored, issues = config_to_state(saved)
    assert not issues
    assert restored.annotations.gff3 is True
    assert restored.annotations.gtf is True


def test_annotations_require_alignment_groups():
    state = make_state()
    state.groups = []
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("at least one alignment group" in issue.message for issue in issues)


def test_annotations_are_unavailable_in_random_mode():
    state = AppState()
    state.add_batch(state.new_batch("R"))
    state.annotations = AnnotationSpec(gff3=True)
    issues = validate_experiment(state)
    assert has_errors(issues)
    assert any("only available for alignment" in issue.message for issue in issues)


def test_independent_seeds_with_random_regions_warn():
    state = make_state()
    state.sample_seed_mode = SAMPLE_SEED_INDEPENDENT
    issues = validate_experiment(state)
    assert not has_errors(issues)
    assert any(
        issue.severity == "warning"
        and "independent sample seeds" in issue.message
        for issue in issues
    )
