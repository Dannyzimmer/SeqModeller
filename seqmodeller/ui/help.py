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
    "contig": (
        "Reference contig name used for the explicit locus. For a generated "
        "reference, use the FASTA identifier (batch base ID plus zero-padded "
        "index, for example synthetic_genome0001), not just the base ID."
    ),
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

FASTQ_HELP = {
    "enabled": (
        "Enable FASTQ sequencing output. FASTQ is an optional layer that converts "
        "the generated sequences, or the alignment query sequences, into reads. "
        "It is available for DNA and RNA only."
    ),
    "layout": (
        "Single-end writes one read (or several fixed-length reads) per sequence. "
        "Paired-end samples an insert fragment and writes an R1 read plus the "
        "reverse-complement R2 read."
    ),
    "cycles": (
        "Number of sequencing cycles per read. When disabled in single-end mode, "
        "the whole sequence is written as a single read. Paired-end mode requires "
        "cycles. In fastamodeller 1.5+, 'cycles' is the canonical key and "
        "'read_length' remains a compatibility alias."
    ),
    "adapter": (
        "Optional 3-prime adapter. When an insert or the final single-end segment "
        "is shorter than the cycles, it is completed with the adapter up to the "
        "configured cycles. R2 uses the reverse complement of the adapter. "
        "Requires cycles, must belong to the active molecule alphabet and is not "
        "mutated by simulated errors."
    ),
    "split": (
        "Split each source sequence into reads of the configured cycles. Disable "
        "it to write the entire sequence as one read."
    ),
    "pairs": "Number of read pairs generated from each source sequence.",
    "insert_min": (
        "Minimum insert fragment length used for paired-end sampling. It may be "
        "lower than cycles only when a 3-prime adapter is configured."
    ),
    "insert_max": "Maximum insert fragment length used for paired-end sampling.",
    "insert_mean": (
        "Mean insert fragment length. It must be between the minimum and the maximum. "
        "Inserts shorter than cycles are completed with the adapter when configured."
    ),
    "quality": (
        "Quality-score model assigned to every read. Constant uses a fixed score, "
        "profile repeats a per-position profile, uniform samples a range and normal "
        "samples a truncated normal distribution."
    ),
    "quality_mode": "Choose how Phred quality scores are produced for each read.",
    "quality_value": "Fixed Phred score used by the constant model.",
    "quality_scores": (
        "Comma or space separated Phred scores. The profile is repeated and its last "
        "value is extended to the total read length, including adapter read-through."
    ),
    "quality_min": "Lower bound for sampled Phred scores.",
    "quality_max": "Upper bound for sampled Phred scores.",
    "quality_mean": "Mean Phred score for the normal model.",
    "quality_sd": "Standard deviation of the normal quality model.",
    "encoding": (
        "Phred encoding used to convert scores into ASCII quality characters. "
        "phred+33 supports scores up to 93 and phred+64 up to 62."
    ),
    "simulate_errors": (
        "Inject substitutions into FASTQ reads with probability derived from each "
        "base quality. FASTA, genome and aligned outputs remain error-free, and "
        "3-prime adapter bases are not mutated."
    ),
    "compressed": "Write the FASTQ files with gzip compression (.gz).",
}

CONVERT_HELP = {
    "input": "Existing FASTA file whose records will be converted to FASTQ reads.",
    "molecule": "Alphabet of the input FASTA. Only DNA and RNA are supported.",
    "output": "Destination for the single-end reads or the paired-end R1 reads.",
    "output_r2": "Destination for the paired-end R2 reads. Required for paired-end.",
    "seed": "Optional seed for reproducible quality scores and error simulation.",
}

ANNOTATION_HELP = {
    "intro": (
        "Write one reference-level annotation for the alignment group loci. "
        "Each group produces a gene, a transcript/mRNA and an exon at its "
        "reference locus. The annotation is shared by every cohort sample; it "
        "does not generate queries or FASTQ and does not include sample counts."
    ),
    "gff3": (
        "Write a GFF3 file with the gene models and sequence-region headers. "
        "GFF3 is the recommended interchange format."
    ),
    "gtf": (
        "Write a GTF file with gene_id, transcript_id and exon_number attributes."
    ),
}

SAMPLE_HELP = {
    "intro": (
        "Samples share the reference genome and the alignment group structure, "
        "but each sample has its own counts per group. When samples exist, "
        "Generate builds one dataset per enabled sample."
    ),
    "seed_mode": (
        "Shared uses the base seed for every sample, so query variants and FASTQ "
        "noise are identical and only the counts differ. Independent derives a "
        "stable seed per sample. A sample seed always overrides this setting."
    ),
    "table": (
        "One row per sample. Counts are integer sequence counts per alignment "
        "group and represent the sample profile directly."
    ),
    "counts": (
        "Sequence count for this group in this sample. A value of 0 omits the "
        "group from the generated dataset while keeping it in the sample sheet."
    ),
    "metadata": (
        "Optional descriptive metadata: sample label, condition, timepoint, "
        "replica and any additional key/value pairs. It is written to the "
        "manifest for reproducibility."
    ),
    "import": "Replace the current samples with the rows of a CSV sample sheet.",
    "export": "Save the current samples and counts as a CSV sample sheet.",
    "add": "Add an empty sample using the current group default counts.",
    "duplicate": "Duplicate the selected sample and its profile.",
    "remove": "Remove the selected sample from the cohort.",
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
    "fastq": "Export the generated single-end or paired-end FASTQ reads.",
    "gff3": "Export the reference GFF3 gene models for the alignment loci.",
    "gtf": "Export the reference GTF gene models for the alignment loci.",
    "samples_csv": "Write the sample sheet with IDs, metadata and per-group counts.",
    "manifest": "Write the reproducibility manifest with seeds, versions and file paths.",
    "checksums": "Include SHA-256 checksums of the exported files in the manifest.",
}


READS_HELP = {
    "table": (
        "Generated FASTQ reads. For large runs only a sample of the reads is listed, "
        "while the charts summarize every read in the file."
    ),
    "filter": "Restrict the table to R1 or R2 reads and to a specific alignment group.",
    "adapter_filter": "Show only reads that contain 3-prime adapter read-through.",
    "detail": (
        "Full sequence, ASCII quality string and Phred scores of the selected read. "
        "Paired-end records also show the fragment coordinates."
    ),
    "copy": "Copy the selected FASTQ record to the clipboard.",
    "quality_chart": "Distribution of Phred quality scores across all reads.",
    "length_chart": "Distribution of read lengths.",
    "insert_chart": "Distribution of insert fragment lengths for paired-end reads.",
}
