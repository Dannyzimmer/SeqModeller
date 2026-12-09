"""FASTQ sequencing settings for the GUI.

FASTQ is an optional sequencing layer that can be applied to any experiment
(random sequences or synthetic alignments).  This module holds the immutable
settings that mirror the ``fastq`` block of the fastamodeller JSON schema.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_PROFILE = (40, 39, 38, 37, 36, 35, 34, 33, 32, 31, 30)

QUALITY_MODES = ("constant", "profile", "uniform", "normal")
ENCODINGS = {"phred+33": 93, "phred+64": 62}
DEFAULT_ENCODING = "phred+33"


def quality_max(encoding: str) -> int:
    """Maximum Phred score allowed by an encoding."""
    return ENCODINGS.get(encoding, ENCODINGS[DEFAULT_ENCODING])


@dataclass
class FastqSpec:
    """User-facing configuration for FASTQ read generation."""

    enabled: bool = False
    paired_end: bool = False
    cycles: int | None = None
    pairs_per_sequence: int = 1
    insert_min: int = 200
    insert_max: int = 400
    insert_mean: float = 300.0
    quality_mode: str = "constant"
    quality_value: int = 30
    quality_scores: list[int] = field(default_factory=lambda: list(DEFAULT_PROFILE))
    quality_min: int = 0
    quality_max: int = 93
    quality_mean: float = 35.0
    quality_sd: float = 3.0
    simulate_errors: bool = False
    adapter_3prime: str = ""
    encoding: str = DEFAULT_ENCODING
    compressed: bool = False

    @property
    def read_length(self) -> int | None:
        """Compatibility alias for the former ``read_length`` setting."""
        return self.cycles

    @read_length.setter
    def read_length(self, value: int | None) -> None:
        self.cycles = value

    @property
    def encoding_limit(self) -> int:
        return quality_max(self.encoding)

    @property
    def summary(self) -> str:
        if not self.enabled:
            return "off"
        text = "paired-end" if self.paired_end else "single-end"
        if self.cycles is not None:
            text += f" · {self.cycles} cycles"
        if self.adapter_3prime:
            text += " · adapter"
        return text

    def copy(self) -> FastqSpec:
        return FastqSpec(
            enabled=self.enabled,
            paired_end=self.paired_end,
            cycles=self.cycles,
            pairs_per_sequence=self.pairs_per_sequence,
            insert_min=self.insert_min,
            insert_max=self.insert_max,
            insert_mean=self.insert_mean,
            quality_mode=self.quality_mode,
            quality_value=self.quality_value,
            quality_scores=list(self.quality_scores),
            quality_min=self.quality_min,
            quality_max=self.quality_max,
            quality_mean=self.quality_mean,
            quality_sd=self.quality_sd,
            simulate_errors=self.simulate_errors,
            adapter_3prime=self.adapter_3prime,
            encoding=self.encoding,
            compressed=self.compressed,
        )

    def to_config(self) -> dict[str, object]:
        """Return the ``fastq`` mapping expected by fastamodeller."""
        quality: dict[str, object] = {"mode": self.quality_mode}
        if self.quality_mode == "constant":
            quality["value"] = self.quality_value
        elif self.quality_mode == "profile":
            quality["scores"] = [int(score) for score in self.quality_scores]
        elif self.quality_mode == "uniform":
            quality["min"] = self.quality_min
            quality["max"] = self.quality_max
        elif self.quality_mode == "normal":
            quality["mean"] = self.quality_mean
            quality["sd"] = self.quality_sd
            quality["min"] = self.quality_min
            quality["max"] = self.quality_max
        result: dict[str, object] = {
            "quality": quality,
            "cycles": self.cycles,
            "paired_end": self.paired_end,
            "pairs_per_sequence": self.pairs_per_sequence,
            "simulate_errors": self.simulate_errors,
            "encoding": self.encoding,
        }
        adapter = self.adapter_3prime.strip().upper()
        if adapter:
            result["adapter_3prime"] = adapter
        if self.paired_end:
            result["insert_size"] = {
                "min": self.insert_min,
                "max": self.insert_max,
                "mean": self.insert_mean,
            }
        return result
