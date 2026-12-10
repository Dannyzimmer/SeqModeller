"""Adapter around the external ``fastamodeller`` command line application."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path

from ..errors import (
    GenerationCancelled,
    GenerationError,
    GeneratorUnavailable,
    ValidationError,
)
from ..paths import is_frozen
from .files import atomic_write_json, atomic_write_text
from .generator import GenerationOutcome, GenerationRequest

_SEED_PATTERN = re.compile(r"^Seed:\s*(\d+)\s*$", re.MULTILINE)
ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True)
class AlignmentRunOutcome:
    seed: int | None
    queries_path: Path
    report_path: Path
    aligned_dir: Path
    genome_path: Path | None
    fastq_r1_path: Path | None = None
    fastq_r2_path: Path | None = None
    stderr: str = ""


@dataclass(frozen=True)
class AnnotationRunOutcome:
    seed: int | None
    gff_path: Path | None
    gtf_path: Path | None
    stderr: str = ""


class FastamodellerCli:
    """Run fastamodeller as a child process.

    The GUI never imports the internal generation modules; it only relies on
    the documented CLI contract.  This keeps the engine replaceable and makes
    the boundary testable.
    """

    def __init__(
        self,
        command: list[str] | None = None,
        timeout: float | None = None,
    ) -> None:
        self._command = command
        self._timeout = timeout
        self._cached_version: str | None = None

    def ensure_available(self) -> None:
        self._resolve_command()
        version = self.version()
        if version == "unknown":
            raise GeneratorUnavailable(
                "The fastamodeller command line tool could not be executed.\n"
                "Install it with: pip install 'fastamodeller>=1.7.0'"
            )
        try:
            parts = tuple(int(part) for part in version.split(".")[:2])
        except ValueError:
            parts = (0, 0)
        if parts < (1, 7):
            if is_frozen():
                hint = (
                    "This SeqModeller build bundles fastamodeller. Reinstall "
                    "SeqModeller with a build that includes fastamodeller 1.7.0 "
                    "or newer."
                )
            else:
                hint = (
                    "The app is running with this interpreter:\n"
                    f"  {sys.executable}\n"
                    "Install a compatible version into that environment with:\n"
                    f"  {sys.executable} -m pip install --upgrade 'fastamodeller>=1.7.0'"
                )
            raise GeneratorUnavailable(
                f"SeqModeller requires fastamodeller 1.7.0 or newer (found {version}).\n"
                f"{hint}\n"
                "If you use pipx, conda or a launcher with a different PATH, "
                "point FASTAMODELLER_BIN to a compatible fastamodeller executable."
            )

    def version(self) -> str:
        if self._cached_version is not None:
            return self._cached_version
        try:
            command: list[str] | None = self._resolve_command()
        except GeneratorUnavailable:
            command = None
        if self._cached_version is not None:
            return self._cached_version
        if command is not None:
            try:
                result = subprocess.run(
                    [*command, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                output = (result.stdout or result.stderr).strip()
                if result.returncode == 0 and output:
                    self._cached_version = output.rsplit(" ", 1)[-1].lstrip("v")
                    return self._cached_version
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            self._cached_version = metadata.version("fastamodeller")
        except metadata.PackageNotFoundError:
            self._cached_version = "unknown"
        return self._cached_version

    def validate(self, config: dict) -> str:
        try:
            result = subprocess.run(
                [*self._resolve_command(), "validate", "-"],
                input=json.dumps(config),
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except OSError as exc:
            raise GeneratorUnavailable(f"Could not run fastamodeller: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("fastamodeller validation timed out") from exc

        if result.returncode != 0:
            message = self._error_text(result)
            raise ValidationError(message)
        return (result.stdout or "").strip()

    def generate(
        self,
        request: GenerationRequest,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> GenerationOutcome:
        config = json.loads(json.dumps(request.config))
        seed = request.seed
        configured_seed = config.get("seed")
        if seed is None and isinstance(configured_seed, int) and not isinstance(
            configured_seed, bool
        ):
            seed = configured_seed

        if (
            request.config_path is not None
            and request.fasta_path is None
            and request.report_path is None
            and request.fastq_path is None
        ):
            if seed is not None:
                config["seed"] = seed
            atomic_write_json(request.config_path, config)
            return GenerationOutcome(seed=seed)

        if not any(
            (
                request.fasta_path,
                request.report_path,
                request.config_path,
                request.fastq_path,
            )
        ):
            raise ValueError("At least one output path is required")

        command = [*self._resolve_command(), "generate", "-"]
        if request.fasta_path is not None:
            command.extend(["-o", str(request.fasta_path)])
        if request.report_path is not None and (
            request.fasta_path is not None or request.fastq_path is not None
        ):
            command.extend(["-r", str(request.report_path)])
        elif request.report_path is not None:
            command.append("--only-report")
        if request.fastq_path is not None:
            command.extend(["--fastq-out", str(request.fastq_path)])
        if request.fastq_r2_path is not None:
            command.extend(["--fastq-r2-out", str(request.fastq_r2_path)])
        if progress_callback is not None:
            command.append("--progress")
        if seed is not None:
            command.extend(["-s", str(seed)])

        outcome = self._run_generation(
            command, config, cancel_event, progress_callback
        )
        resolved_seed = self._extract_seed(outcome.stderr, seed)
        if request.report_path is not None and request.fasta_path is None:
            atomic_write_text(request.report_path, outcome.details["stdout"])
        if request.config_path is not None:
            config["seed"] = resolved_seed if resolved_seed is not None else False
            atomic_write_json(request.config_path, config)
        return GenerationOutcome(seed=resolved_seed, stderr=outcome.stderr)

    def validate_alignments(self, config: dict) -> str:
        try:
            result = subprocess.run(
                [*self._resolve_command(), "validate-alignments", "-"],
                input=json.dumps(config),
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except OSError as exc:
            raise GeneratorUnavailable(f"Could not run fastamodeller: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("fastamodeller validation timed out") from exc
        if result.returncode != 0:
            raise ValidationError(self._error_text(result))
        return (result.stdout or "").strip()

    def catalog(self, genome_path: str | Path) -> dict:
        try:
            result = subprocess.run(
                [*self._resolve_command(), "catalog", str(genome_path), "--json"],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except OSError as exc:
            raise GeneratorUnavailable(f"Could not run fastamodeller: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("fastamodeller catalog timed out") from exc
        if result.returncode != 0:
            raise ValidationError(self._error_text(result))
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Invalid catalog output: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValidationError("Invalid catalog output")
        return payload

    def generate_alignments(
        self,
        config: dict,
        *,
        workspace: Path,
        genome_input: Path | None = None,
        genome_output: Path | None = None,
        fastq_r1_path: Path | None = None,
        fastq_r2_path: Path | None = None,
        seed: int | None = None,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> AlignmentRunOutcome:
        workspace = Path(workspace)
        queries_path = workspace / "queries.fasta"
        report_path = workspace / "alignment_report.txt"
        aligned_dir = workspace / "aligned"
        workspace.mkdir(parents=True, exist_ok=True)
        aligned_dir.mkdir(parents=True, exist_ok=True)

        configured_seed = config.get("seed")
        if seed is None and isinstance(configured_seed, int) and not isinstance(
            configured_seed, bool
        ):
            seed = configured_seed

        command = [*self._resolve_command(), "alignments", "-"]
        command.extend(["--sequences-out", str(queries_path)])
        command.extend(["--report", str(report_path)])
        command.extend(["--aligned-dir", str(aligned_dir)])
        if genome_input is not None:
            command.extend(["--genome-input", str(genome_input)])
        elif genome_output is not None:
            command.extend(["--genome-out", str(genome_output)])
        if fastq_r1_path is not None:
            command.extend(["--fastq-out", str(fastq_r1_path)])
        if fastq_r2_path is not None:
            command.extend(["--fastq-r2-out", str(fastq_r2_path)])
        if progress_callback is not None:
            command.append("--progress")
        if seed is not None:
            command.extend(["-s", str(seed)])

        outcome = self._run_generation(
            command, config, cancel_event, progress_callback
        )
        resolved_seed = self._extract_seed(outcome.stderr, seed)
        return AlignmentRunOutcome(
            seed=resolved_seed,
            queries_path=queries_path,
            report_path=report_path,
            aligned_dir=aligned_dir,
            genome_path=genome_output if genome_output is not None else None,
            fastq_r1_path=fastq_r1_path,
            fastq_r2_path=fastq_r2_path,
            stderr=outcome.stderr,
        )

    def annotate(
        self,
        config: dict,
        *,
        genome_path: Path,
        gff_path: Path | None = None,
        gtf_path: Path | None = None,
        seed: int | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AnnotationRunOutcome:
        """Write reference-only GFF3/GTF annotations for an alignment config."""
        if gff_path is None and gtf_path is None:
            raise ValueError("At least one annotation output path is required")
        configured_seed = config.get("seed")
        if seed is None and isinstance(configured_seed, int) and not isinstance(
            configured_seed, bool
        ):
            seed = configured_seed
        command = [
            *self._resolve_command(),
            "annotate",
            "-",
            "--genome-input",
            str(genome_path),
        ]
        if gff_path is not None:
            command.extend(["--gff-out", str(gff_path)])
        if gtf_path is not None:
            command.extend(["--gtf-out", str(gtf_path)])
        if seed is not None:
            command.extend(["-s", str(seed)])
        outcome = self._run_generation(command, config, cancel_event, None)
        resolved_seed = self._extract_seed(outcome.stderr, seed)
        return AnnotationRunOutcome(
            seed=resolved_seed,
            gff_path=gff_path,
            gtf_path=gtf_path,
            stderr=outcome.stderr,
        )

    def convert_fastq(
        self,
        input_path: Path,
        output_path: Path,
        settings: dict,
        *,
        molecule: str = "dna",
        r2_path: Path | None = None,
        seed: int | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Convert an existing FASTA to FASTQ using the ``fastq`` command."""
        import tempfile

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="seqmodeller-fastq-") as directory:
            config_path = Path(directory) / "fastq.json"
            atomic_write_json(config_path, {"fastq": settings})
            command = [
                *self._resolve_command(),
                "fastq",
                str(input_path),
                "-o",
                str(output_path),
                "--fastq-config",
                str(config_path),
                "--molecule",
                molecule,
            ]
            if r2_path is not None:
                command.extend(["--r2-out", str(r2_path)])
            if seed is not None:
                command.extend(["-s", str(seed)])
            self._run_generation(command, None, cancel_event, None)
        return output_path

    def _run_generation(
        self,
        command: list[str],
        config: dict | None,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None = None,
    ) -> GenerationOutcome:
        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelled("Generation cancelled")

        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise GeneratorUnavailable(f"Could not run fastamodeller: {exc}") from exc

        watcher_stop: threading.Event | None = None
        watcher: threading.Thread | None = None
        if cancel_event is not None:
            watcher_stop = threading.Event()

            def watch() -> None:
                while not watcher_stop.wait(0.1):
                    if cancel_event.is_set():
                        process.kill()
                        return

            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()

        stdout_chunks: list[str] = []

        def read_stdout() -> None:
            if process.stdout is not None:
                stdout_chunks.append(process.stdout.read())

        stdout_thread = threading.Thread(target=read_stdout, daemon=True)
        stdout_thread.start()
        stderr_lines: list[str] = []
        phase = ""
        try:
            if process.stdin is not None:
                if config is not None:
                    process.stdin.write(json.dumps(config))
                process.stdin.close()
            if process.stderr is not None:
                for line in process.stderr:
                    stderr_lines.append(line)
                    stripped = line.rstrip("\n")
                    if stripped.startswith("PHASE\t"):
                        phase = stripped.split("\t", 1)[1]
                        if progress_callback is not None:
                            progress_callback(0, 0, phase)
                    elif stripped.startswith("PROGRESS\t"):
                        parts = stripped.split("\t")
                        if len(parts) >= 3:
                            try:
                                done = int(parts[1])
                                total = int(parts[2])
                            except ValueError:
                                continue
                            if progress_callback is not None:
                                progress_callback(done, total, phase)
            process.wait()
        except OSError as exc:
            raise GeneratorUnavailable(
                f"Could not communicate with fastamodeller: {exc}"
            ) from exc
        finally:
            if watcher_stop is not None:
                watcher_stop.set()
            if watcher is not None:
                watcher.join(timeout=1)
            stdout_thread.join(timeout=2)

        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelled("Generation cancelled")
        stderr = "".join(stderr_lines)
        stdout = "".join(stdout_chunks)
        if process.returncode != 0:
            message = self._clean_error(stderr)
            if not message:
                message = f"fastamodeller exited with code {process.returncode}"
            lowered = message.lower()
            if "fastq" in lowered and (
                "no such option" in lowered or "no such command" in lowered
            ):
                raise GeneratorUnavailable(
                    "The selected fastamodeller build does not support FASTQ. "
                    "Install a build with FASTQ support or point FASTAMODELLER_BIN "
                    "to one.\n" + message
                )
            raise GenerationError(message)

        return GenerationOutcome(
            seed=None,
            stderr=stderr,
            details={"stdout": stdout},
        )

    def _resolve_command(self) -> list[str]:
        if self._command:
            return list(self._command)

        configured = os.environ.get("FASTAMODELLER_BIN", "").strip()
        if configured:
            self._command = shlex.split(configured)
            return self._command

        candidates = self._candidate_commands()
        if not candidates:
            raise GeneratorUnavailable(
                "The fastamodeller command line tool was not found.\n"
                "Install it with: pip install 'fastamodeller>=1.7.0'"
            )
        self._command = self._select_candidate(candidates)
        return self._command

    def _candidate_commands(self) -> list[list[str]]:
        """Return every plausible fastamodeller invocation, best first."""
        candidates: list[list[str]] = []

        # The package installed in the running environment.  This is the most
        # common case for a venv/conda install or a frozen bundle.
        try:
            has_package = util.find_spec("fastamodeller") is not None
        except (ImportError, ValueError):
            has_package = False
        if has_package:
            if is_frozen():
                candidates.append([sys.executable, "--fastamodeller"])
            else:
                candidates.append([sys.executable, "-m", "fastamodeller"])

        # Console scripts visible on PATH (pipx shims, conda, user installs).
        for executable in ("fastamodeller", "fastaModeller"):
            found = shutil.which(executable)
            if found:
                command = [found]
                if command not in candidates:
                    candidates.append(command)
        return candidates

    def _select_candidate(self, candidates: list[list[str]]) -> list[str]:
        """Pick the newest executable, preferring FASTQ support on ties."""
        probed: list[tuple[list[str], tuple[int, int, int]]] = []
        for command in candidates:
            parsed = self._probe_version(command)
            if parsed is not None:
                probed.append((command, parsed))
        if not probed:
            return candidates[0]
        newest = max(parsed for _command, parsed in probed)
        top = [command for command, parsed in probed if parsed == newest]
        chosen = top[0]
        if len(top) > 1:
            for command in top:
                if self._probe_fastq(command):
                    chosen = command
                    break
        self._cached_version = ".".join(str(part) for part in newest)
        return chosen

    def _probe_version(self, command: list[str]) -> tuple[int, int, int] | None:
        try:
            result = subprocess.run(
                [*command, "--version"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        match = re.search(
            r"(\d+)\.(\d+)(?:\.(\d+))?", (result.stdout or result.stderr)
        )
        if match is None:
            return None
        return (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3) or 0),
        )

    def _probe_fastq(self, command: list[str]) -> bool:
        try:
            result = subprocess.run(
                [*command, "generate", "--help"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return "--fastq-out" in (result.stdout or "") + (result.stderr or "")

    @staticmethod
    def _clean_error(stderr: str) -> str:
        lines = [
            line
            for line in stderr.splitlines()
            if not line.startswith(("PHASE\t", "PROGRESS\t"))
        ]
        return "\n".join(lines).strip()

    @staticmethod
    def _extract_seed(stderr: str, fallback: int | None) -> int | None:
        match = _SEED_PATTERN.search(stderr or "")
        if match:
            return int(match.group(1))
        return fallback

    @staticmethod
    def _error_text(result: subprocess.CompletedProcess[str]) -> str:
        message = (result.stderr or result.stdout or "").strip()
        if not message:
            message = f"fastamodeller exited with code {result.returncode}"
        return message
