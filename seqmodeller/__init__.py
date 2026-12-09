"""SeqModeller desktop application package."""

from __future__ import annotations

import json
from pathlib import Path

from .domain.fastq import FastqSpec
from .domain.models import (
    AlignmentGroup,
    AppState,
    GeneralSettings,
    InsertSpec,
    ReferenceSpec,
    RepeatSpec,
    SampleSpec,
    SequenceBatch,
)


def _read_version() -> str:
    try:
        data = json.loads(
            (Path(__file__).parent / "resources" / "version.json").read_text(
                encoding="utf-8"
            )
        )
        return str(data.get("version", "0.0.0"))
    except (OSError, ValueError, TypeError):
        return "0.0.0"


__version__ = _read_version()

__all__ = [
    "AlignmentGroup",
    "AppState",
    "FastqSpec",
    "GeneralSettings",
    "InsertSpec",
    "ReferenceSpec",
    "RepeatSpec",
    "SampleSpec",
    "SequenceBatch",
    "__version__",
]
