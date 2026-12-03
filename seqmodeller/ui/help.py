"""English help texts for generation parameters."""

from __future__ import annotations

GLOBAL_HELP = {
    "experiment_name": "Name of the experiment. It is used in the window title and as the default export prefix.",
    "experiment_type": (
        "Choose between random sequence batches and synthetic alignments against a "
        "reference genome/proteome. Creating a different experiment type replaces "
        "the current design after confirmation."
    ),
    "molecule": (
        "Selects the sequence alphabet used by the generator: DNA uses A/C/G/T, RNA "
        "uses A/C/G/U, and Protein uses the 20 standard amino acids. Changing the "
        "molecule resets every composition to a uniform distribution over the new "
        "alphabet."
    ),
    "id_padding": (
        "Number of digits used for the numeric suffix in FASTA identifiers. For "
        "example, padding 4 produces identifiers such as SEQ0001."
    ),
    "seq_wrap": (
        "Maximum number of residues per FASTA line. Set it to 0 to write each "
        "sequence on a single line."
    ),
    "auto_preview": (
        "Automatically regenerates a small sampled preview after parameter changes. "
        "The preview is marked as Preview and cannot be exported; use Generate for "
        "the final dataset."
    ),
    "seed": (
        "When Random is checked, each full run gets a new seed. Uncheck it and enter "
        "an integer to make runs reproducible. The resolved seed is shown after "
        "generation and can be pinned for subsequent runs."
    ),
}

BATCH_HELP = {
    "base_id": "Prefix used for FASTA identifiers in this batch. It must be unique within the experiment.",
    "generate": "Number of sequences generated in this batch.",
    "min_len": "Minimum final sequence length, including repeats and inserts added by the engine.",
    "max_len": (
        "Maximum final sequence length, including repeats and inserts added by the "
        "engine. Generation fails if repeats and inserts exceed this value."
    ),
}

COMPOSITION_HELP = (
    "Composition controls the probability of each residue in random filler, gap "
    "fill and substitutions. Weights are relative; the engine normalizes them. "
    "At least one symbol is required, and every symbol must belong to the active "
    "molecule alphabet."
)

REPEAT_HELP = {
    "pattern": "DNA, RNA or protein motif that can be repeated in tandem within a sequence.",
    "likelihood": (
        "Probability that this repeat is included in a given generated sequence. "
        "0 means never and 1 means always."
    ),
    "min_reps": "Minimum number of tandem copies sampled when the repeat occurs.",
    "max_reps": "Maximum number of tandem copies sampled when the repeat occurs.",
}

INSERT_HELP = {
    "sequence": "Residue sequence inserted into generated sequences.",
    "total": "Total number of copies of this insert distributed across the batch.",
    "min_split": "Minimum number of fragments the insert is split into before gaps are added.",
    "max_split": "Maximum number of fragments the insert is split into before gaps are added.",
    "ave_gap": "Mean number of random residues inserted between insert fragments.",
    "sd_gap": "Standard deviation of the gap length inserted between insert fragments.",
    "mutation_rate": (
        "Per-residue probability of substitution in the insert after assembly. "
        "Must be greater than or equal to 0 and lower than 1."
    ),
}

REFERENCE_HELP = {
    "source": "Generate a reference from random batches or use an existing FASTA genome or proteome.",
    "path": "Path to an existing reference FASTA. Use Inspect to list its contigs and lengths.",
    "batch": "Random sequence batch used to build the synthetic reference genome or proteome.",
    "catalog": "Contig names and lengths discovered in the selected reference FASTA.",
}

ALIGNMENT_HELP = {
    "group_id": "Unique identifier for this alignment group. It is used as the query FASTA prefix.",
    "count": "Number of query sequences generated for this alignment group.",
    "use_locus": (
        "When enabled, every query in the group is generated from the same explicit "
        "reference interval instead of a randomly selected region."
    ),
    "region_min": "Minimum length of the random reference region selected for this group.",
    "region_max": "Maximum length of the random reference region selected for this group.",
    "contig": "Reference contig name used for the explicit locus.",
    "locus_start": "1-based inclusive start coordinate of the reference interval.",
    "locus_end": "1-based inclusive end coordinate of the reference interval.",
    "identity": (
        "Target fraction of non-gap reference positions that match the reference. "
        "For example, 0.95 means 95% identity."
    ),
    "gap_rate": "Target fraction of alignment columns occupied by gaps (deletions and insertions).",
    "deletion_fraction": (
        "Share of gap bases implemented as deletions; the rest are insertions. "
        "0.5 means a 50/50 split."
    ),
    "variable_positions": (
        "Fraction of reference columns that are polymorphic within the group. "
        "Gaps are excluded."
    ),
    "gap_min": "Minimum length of each gap run.",
    "gap_max": "Maximum length of each gap run.",
    "gap_mean": "Mean length of each gap run. It must be between the minimum and maximum.",
}

VIEWER_HELP = {
    "group": "Select the alignment group to display. Each group is an independent gapped FASTA file.",
    "column_width": (
        "Width in pixels of each alignment column. Increase it to read bases "
        "comfortably. At the smallest widths the viewer switches to color-only "
        "blocks without letters, so you can inspect the whole alignment from a "
        "distance. Use Ctrl+mouse wheel or the zoom buttons to change it."
    ),
    "go_to": "Scrolls the alignment to a 1-based column position.",
    "find": "Searches the reference row for a motif and scrolls to the first match.",
    "copy": "Copies the current group's aligned FASTA to the clipboard.",
}

EXPORT_HELP = {
    "folder": "Folder where the selected files will be written. It is created if it does not exist.",
    "prefix": "Prefix used for the exported file names.",
    "sequences": "Write the generated query or random sequence FASTA.",
    "report": "Write the tabular generation or alignment report.",
    "config": "Write the JSON configuration, including the resolved seed.",
    "aligned": "Write one gapped FASTA per alignment group.",
    "reference": "Copy the reference genome or proteome FASTA next to the exported files.",
    "stats": "Write a CSV with one row per generated sequence.",
}
