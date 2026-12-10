# SeqModeller

![Version](https://img.shields.io/github/v/tag/Dannyzimmer/SeqModeller)

SeqModeller is a desktop workbench for generating, exploring and exporting
synthetic DNA, RNA and protein sequences. It is a PyQt6 frontend for the
[fastaModeller](https://pypi.org/project/fastamodeller/) command line tool.

<img src="seqmodeller/resources/images/screenshot.png" alt="SeqModeller alignment workbench" width="900"/>

## What it does

- Generate random sequence batches with configurable composition, repeats,
  inserts and mutations.
- Generate synthetic alignments against a generated or existing
  genome/proteome, with groups, loci, identity, gaps and variable positions.
- Define **cohort samples** that share one reference and vary their per-group
  counts, then generate one dataset per sample in a single action.
- Export **reference GFF3/GTF annotations** for the alignment group loci.
- Inspect results immediately: the app generates into an internal cache, not
  into a user-selected output folder.
- Explore compact, always-visible charts and a detailed **Analysis** view with distributions, target/observed comparisons and per-sequence diagnostics.
- Inspect real gapped alignments, including the reference row, mismatches and
  gaps, in the **Alignments** tab.
- Export only when the experiment is ready: FASTA, report, aligned FASTA per
  group, reference, configuration JSON and optional statistics CSV.
- Reopen recent configurations and continue from an autosaved draft.

## Requirements

- Python 3.10 or newer.
- PyQt6.
- `fastamodeller>=1.7.0` with FASTQ support for FASTQ output.

### `which fastamodeller` shows a different version

SeqModeller always runs the `fastamodeller` CLI from the Python environment that
runs the app, which is not necessarily the first `fastamodeller` on your shell
`PATH` (pipx, conda base, another venv, a desktop launcher). Check the version
inside the app environment with:

```bash
python -c "import fastamodeller; print(fastamodeller.__version__, fastamodeller.__file__)"
```

If it is older than 1.7.0, upgrade that interpreter:

```bash
python -m pip install --upgrade 'fastamodeller>=1.7.0'
```

For a local checkout that already includes FASTQ, install it in editable mode:

```bash
python -m pip install --upgrade --no-deps -e /path/to/fastaModeller
```

As a last resort, point the app at a compatible executable:

```bash
export FASTAMODELLER_BIN=/path/to/fastamodeller
```

The app also probes the available installations and selects the newest one,
preferring a build that supports `--fastq-out` when versions tie.

## Installation

### Conda environment (recommended)

```bash
conda env create -f environment.yml
conda activate seqmodeller
python main.py
```

### pip / virtualenv

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python main.py
```

`fastamodeller` is installed as a Python dependency. SeqModeller looks for the
`fastamodeller` (or legacy `fastaModeller`) executable in `PATH`, then falls
back to `python -m fastamodeller`. You can override the command with
`FASTAMODELLER_BIN`.

### Install as a command

```bash
python -m pip install .
seqmodeller
```

## Workflow

1. Choose **Random sequences** or **Synthetic alignments** in the **Experiment type** selector.
2. Edit parameters in the left editor. For synthetic alignments, use the
   **Samples** editor to define a cohort and its per-group counts.
3. The app runs a **sampled live preview** automatically. The preview is marked
   with a `Preview` badge and is not exportable.
4. Press **Generate** (`Ctrl/Cmd+Enter`) for a full run.
5. Explore **Overview**, **Analysis**, **Sequences**, **Reads** (when FASTQ is
   enabled) and, for alignments, **Alignments**.
6. Edit again. Results are marked **out of date** until the next generation.
7. Press **Export…** to write the final artifacts.

Changing the molecule resets every composition to a uniform distribution over
the new alphabet, so RNA and protein experiments start with the correct symbols.
FASTQ output is only available for DNA and RNA; switching to protein disables it.
Every generation parameter has an English tooltip and an information button.
Hovering either one for half a second shows a wrapped hint with a title and the
full description, without opening a dialog. Native tooltips are suppressed while
the custom hint is visible. Related values such as minimum and maximum lengths or
locus bounds share a row to keep the form compact.

While a generation is running, a floating progress card shows the current phase,
the completed/total sequence count, elapsed time and a prominent **Cancel
generation** button. Closing the application while a run is active asks whether
to cancel it and exit. The seed can stay random or be fixed; after a run, the
resolved seed is shown in the toolbar and status bar and can be pinned for
reproducible follow-up runs.

## Random sequence configuration

```json
{
    "molecule": "dna",
    "id_padding": 4,
    "seq_wrap": 70,
    "seed": false,
    "sequences": [
        {
            "base_id": "TEST",
            "generate": 10,
            "min_len": 500,
            "max_len": 1000,
            "proportion": {"A": 0.20, "T": 0.25, "C": 0.20, "G": 0.35},
            "repeats": [
                {
                    "likelihood": 0.5,
                    "pattern": "ATCATT",
                    "pattern_min_reps": 10,
                    "pattern_max_reps": 50
                }
            ],
            "inserts": [
                {
                    "total": 4,
                    "min_split": 0,
                    "max_split": 5,
                    "ave_gap": 5,
                    "sd_gap": 2,
                    "mutation_rate": 0.05,
                    "sequence": "CCCCCCTTAAACACTTATACGGTAG"
                }
            ]
        }
    ]
}
```

## Synthetic alignment configuration

```json
{
    "molecule": "dna",
    "seed": 42,
    "id_padding": 4,
    "seq_wrap": 70,
    "genome": {
        "source": "generate",
        "sequences": [
            {
                "base_id": "chr1",
                "generate": 1,
                "min_len": 100000,
                "max_len": 100000,
                "proportion": {"A": 0.25, "T": 0.25, "C": 0.25, "G": 0.25}
            }
        ]
    },
    "groups": [
        {
            "id": "G1",
            "count": 5,
            "region_len": {"min": 1000, "max": 2000},
            "identity": 0.95,
            "gap_rate": 0.02,
            "indel_deletion_fraction": 0.5,
            "gap_length": {"min": 1, "max": 10, "mean": 3},
            "variable_positions": 0.01,
            "proportion": {"A": 0.25, "T": 0.25, "C": 0.25, "G": 0.25}
        }
    ]
}
```

For an existing genome/proteome, use:

```json
"genome": {"source": "fasta", "path": "genome.fa"}
```

A group can use a specific locus instead of a random region:

```json
"locus": {"contig": "chr1", "start": 1001, "end": 2000}
```

For a generated reference, the contig is the batch `base_id` followed by the
zero-padded sequence index. For example, with `id_padding: 4`, a batch with
`base_id: "synthetic_genome"` and `generate: 1` produces the contig
`synthetic_genome0001`, which is the name to use in the locus. The GUI lists
these generated identifiers in the **Contig** field.

The app can inspect an existing FASTA and list its contigs through
`fastamodeller catalog`.

## FASTQ sequencing

FASTQ is an optional sequencing layer that works with both experiment types. It
does not replace the sequence model: the generated sequences, or the alignment
query sequences, are converted into reads. FASTQ is available for DNA and RNA
only.

Select the **FASTQ** entry in the sidebar to configure it:

- **Single-end** or **paired-end** layout.
- **Cycles** per read; in single-end mode, disable the split option to write
  each whole sequence as one read.
- Optional **3′ adapter** for Illumina-style read-through when an insert or the
  final single-end segment is shorter than the cycles. R2 uses the
  reverse-complement adapter.
- **Pairs per sequence** and **insert size** range for paired-end data.
- Quality model: `constant`, `profile`, `uniform` or `normal`.
- `phred+33` or `phred+64` encoding; the quality ranges follow the encoding.
- Optional quality-driven **simulated errors**, which affect only the biological
  insert; the adapter is not mutated.
- Optional gzip compression (`.gz`).

The exported configuration uses the fastamodeller `fastq` block:

```json
"fastq": {
    "quality": {"mode": "normal", "mean": 35, "sd": 3, "min": 20, "max": 40},
    "cycles": 150,
    "adapter_3prime": "AGATCGGAAGAGCACACGTCTGAACTCCAGTCA",
    "paired_end": true,
    "insert_size": {"min": 120, "max": 400, "mean": 300},
    "pairs_per_sequence": 1,
    "simulate_errors": false,
    "encoding": "phred+33"
}
```

`cycles` is the canonical key in fastamodeller 1.5.0; `read_length` is still
accepted as a compatibility alias. In paired-end mode, `insert_size.min` may be
lower than `cycles` only when a 3′ adapter is configured, and the adapter must
cover the shortest insert. In single-end mode, a short final segment uses the
adapter when present; the GUI warns if the adapter may not cover the worst case.

Reads are generated inside the same run as the sequences, so the progress card
and cancellation keep working. A run with FASTQ enabled adds a **Reads** tab with
a filterable read table (including cycles and adapter read-through), the
sequence, ASCII quality string and Phred scores of the selected read, plus
quality, read-length and insert-size charts. Existing FASTA files can be
converted independently with **File → Convert FASTA to FASTQ…**.

## Cohort samples

Synthetic alignment experiments can define a **cohort**: several samples that
share the same reference genome, group structure and FASTQ settings, but have
their own count per alignment group. This is useful for generating expression
profiles, replicate datasets or any design where one reference is reused.

Select **Samples** in the sidebar:

- Each row is one sample; each alignment group is a count column.
- A count of `0` omits that group from the generated sample while keeping it in
  the sample sheet and manifest.
- **Sample**, **Condition**, **Timepoint** and **Replica** are optional metadata
  columns; additional key/value metadata can be attached to each sample.
- **Add**, **Duplicate**, **Remove**, **Import CSV** and **Export CSV** manage the
  cohort.
- **Sample seeds** can be **Shared** (same base seed for every sample; only
  counts differ) or **Independent** (a stable seed derived per sample). A seed
  entered in a sample row always overrides this setting.

The reference is generated once with the base seed and reused for every sample;
sample seeds control the queries and FASTQ noise. With samples defined, the
**Generate cohort** action produces one dataset per enabled sample, and the
**Cohort** results tab lists every sample. Selecting a sample loads its FASTA,
FASTQ, report and alignments in the other tabs.

Cohort exports use one folder per sample plus:

```text
<prefix>/
  cohort_config.json
  samples.csv
  manifest.json
  reference.fasta
  samples/<sample_id>/...
```

The manifest records the app and engine versions, reference seed, effective
sample seeds, complete counts (including zeros), metadata, file paths and
optional SHA-256 checksums.

## Reference annotations (GFF3/GTF)

Alignment experiments can write **one reference-level annotation** for the
alignment group loci. Each group becomes a gene, a transcript/mRNA and an exon
at its reference locus. Select **Annotations** in the alignment sidebar and
enable GFF3, GTF or both.

- The annotation is generated once per experiment/cohort, not once per sample.
- It contains only `group` and `locus` attributes, so it is sample-independent.
- Random-region groups are resolved with the base/reference seed. If sample
  seeds are independent, the GUI warns that their actual loci may differ; use
  fixed loci or shared sample seeds for a single reference annotation.
- The **Annotations** results tab shows the gene models and group-level metrics.
- Exports write `<prefix>.gff3`/`<prefix>.gtf` for a single run, or
  `reference.gff3`/`reference.gtf` at the cohort root.
- The manifest records the annotation seed, files and optional checksums.

The GUI uses `fastamodeller annotate` and does not generate queries or FASTQ for
the annotation.

## Alignments tab

For alignment experiments, the app writes one gapped FASTA per group and shows
it in a real alignment viewer:

- Reference row included by default.
- Insertions appear as extra columns; deletions appear as `-`.
- Mismatches are marked with a red underline in addition to color.
- Compressed conservation overview with a draggable viewport.
- Adjustable column width, “Go to position” and motif search.
- Zoom controls and `Ctrl` + mouse wheel. At the smallest widths the viewer
  switches to color-only blocks so the whole alignment can be inspected from a
  distance; **Fit** fits all columns to the available width.
- Copy the current aligned FASTA to the clipboard.
- The sampled alignment preview uses up to 10 queries per group.
- The FASTA selector is shown only when the reference source is an existing
  file; it is hidden while generating a reference.
- The **Alignments** tab is shown only for synthetic-alignment experiments; in
  random mode it is hidden instead of appearing disabled.

### Colors and zoom

- DNA/RNA bases and all amino acids have their own colors. Protein alignments
  never fall back to grey for A/C/G/T or the other residues.
- Colors adapt to light and dark appearance; selected cells and mismatches remain
  distinguishable without relying on color alone.
- Zoom buttons, `Fit`, `Ctrl` + mouse wheel and `Ctrl+-`/`Ctrl+=` change the
  column width. The smallest zoom shows solid color blocks without letters.

## Analysis

The **Analysis** tab adds diagnostics that are not visible in the live insight
strip:

- Random experiments: GC distribution, length vs GC, per-batch GC and a
  batch-level statistics table.
- Alignment experiments: identity distribution, length vs identity, target vs
  observed identity per group and a group-level statistics table.
- Protein experiments: the same length and batch diagnostics, with every
  amino acid using its own color.
- FASTQ runs: an additional **FASTQ reads** block with read-quality, read-length
  and insert-size distributions.

Charts are aggregate views; the per-sequence table, the **Sequences** tab and
the **Reads** tab remain available for inspection.

## Export

The export sheet writes only what you select:

- Random: sequence FASTA, report, configuration JSON and FASTQ reads.
- Alignment: query FASTA, reference FASTA, report, aligned FASTA per group,
  configuration JSON, FASTQ reads, optional stats CSV and optional
  reference-level GFF3/GTF annotations.
- FASTQ exports use `<prefix>_R1.fastq[.gz]` and, for paired-end runs,
  `<prefix>_R2.fastq[.gz]`. An optional `<prefix>_fastq_stats.csv` lists the
  sampled reads and their quality summary.
- Annotation exports use `<prefix>.gff3`/`<prefix>.gtf` for a single run and
  `reference.gff3`/`reference.gtf` once at the cohort root.
- Cohort: one folder per sample with the selected artifacts, a shared
  `reference.fasta`, `samples.csv`, `cohort_config.json` and `manifest.json`.
  Each sample folder keeps the exact configuration used for that sample and its
  own FASTQ.

The configuration always includes the resolved seed. Cohort configurations pin
the resolved reference seed so reopening and regenerating reproduces the same
reference and sample seeds. Files are written with atomic writes where
applicable.

## Keyboard shortcuts

| Action | Shortcut |
|---|---|
| New experiment | `Ctrl/Cmd+N` |
| Open config | `Ctrl/Cmd+O` |
| Save config | `Ctrl/Cmd+S` |
| Save config as | `Ctrl/Cmd+Shift+S` |
| Export | `Ctrl/Cmd+Shift+E` |
| Generate | `Ctrl/Cmd+Enter` |
| Validate | `Ctrl/Cmd+Shift+V` |
| Toggle sidebar | `Ctrl/Cmd+0` |

## Architecture

```text
main.py                       # entry point
seqmodeller/
  app.py                      # QApplication and internal CLI launcher
  domain/
    models.py                 # AppState, batches, references, groups, samples, annotations
    fastq.py                  # optional FASTQ sequencing settings
    molecules.py              # DNA/RNA/protein alphabets
    serialization.py          # random/alignment schemas and drafts
    validation.py             # pure validation rules
    results.py                # run results and report models
  services/
    fastamodeller_cli.py      # subprocess adapter for fastamodeller 1.4+
    run_service.py            # run orchestration
    cohort.py                 # sample sheets and reproducibility manifests
    workspace.py              # temporary runs and reference cache
    report_parser.py          # random and alignment report parsers
    fastq_analytics.py        # streaming FASTQ indexing and read statistics
    annotation_reader.py      # GFF3/GTF parsing for the annotation view
    analytics.py              # streaming FASTA indexing and summaries
    exporter.py               # export artifacts
    session.py                # recent configs and last directory
  ui/
    main_window.py            # new experiment-oriented shell
    editors.py                # batch, reference, group, sample and FASTQ editors
    results.py                # overview, charts, sequences, alignment and cohort views
    charts.py                 # insight strip and QPainter charts
    dialogs.py                # about, insert, export and conversion sheets
```

The UI depends on the `RunService`, which uses the CLI as the only generation
boundary. The domain layer is independent of Qt and can be tested without a
display.

## Development

```bash
python -m pytest
python -m ruff check seqmodeller tests main.py dev/update_version.py
python -m mypy seqmodeller
```

Version information is stored in `seqmodeller/resources/version.json`.

## License

MIT. See `LICENSE.txt`.
