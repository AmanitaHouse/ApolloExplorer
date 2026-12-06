"""Write-once evidence output for consumer tools.

Historical acceptance evidence is never rewritten:

- diagnostic tools write only into a fresh per-invocation directory under
  ``evidence/diagnostics/`` (or the directory an orchestrator shares with its
  child tools through ``ATEST_DIAGNOSTICS_DIR``), and never into
  ``evidence/adoption``, ``evidence/review``, ``evidence/raw`` or the tested
  binaries under ``artifacts/``;
- acceptance runs write a new per-run directory under ``evidence/adoption/runs/``;
- every file is created exclusively, so an existing file is never replaced.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ATEST_ROOT = Path(__file__).resolve().parent
EVIDENCE_ROOT = ATEST_ROOT / "evidence"
DIAGNOSTICS_ROOT = EVIDENCE_ROOT / "diagnostics"
ACCEPTANCE_RUNS_ROOT = EVIDENCE_ROOT / "adoption" / "runs"
PROTECTED_ROOTS = (
    EVIDENCE_ROOT / "adoption",
    EVIDENCE_ROOT / "review",
    EVIDENCE_ROOT / "raw",
    ATEST_ROOT / "artifacts",
)
DIAGNOSTICS_DIR_ENV = "ATEST_DIAGNOSTICS_DIR"


class EvidenceOverwriteRefused(RuntimeError):
    """A tool attempted to replace existing evidence or write outside its own output."""


def _within(path: Path, root: Path) -> bool:
    path, root = path.resolve(), root.resolve()
    return path == root or root in path.parents


def new_output_dir(root: Path, label: str) -> Path:
    """Create a fresh, uniquely named directory under ``root`` (never reused)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path(root) / f"{stamp}-{label}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def diagnostics_dir(tool: str, *, root: Path | None = None) -> Path:
    """Output directory for a diagnostic tool invocation."""
    base = Path(root) if root is not None else DIAGNOSTICS_ROOT
    shared = os.environ.get(DIAGNOSTICS_DIR_ENV)
    if shared:
        path = Path(shared)
        if not _within(path, base) or path.resolve() == base.resolve():
            raise EvidenceOverwriteRefused(
                f"{DIAGNOSTICS_DIR_ENV}={shared} is not a run directory under {base}"
            )
        path.mkdir(parents=True, exist_ok=True)
        return path
    return new_output_dir(base, tool)


def write_once_bytes(path: Path, data: bytes) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(data)
    except FileExistsError as exc:
        raise EvidenceOverwriteRefused(f"refusing to overwrite existing evidence {path}") from exc
    return path


def write_once_text(path: Path, text: str) -> Path:
    return write_once_bytes(path, text.encode("utf-8"))


def write_once_json(path: Path, data: Any) -> Path:
    return write_once_text(path, json.dumps(data, indent=2) + "\n")


def write_diagnostic_json(out_dir: Path, name: str, data: Any) -> Path:
    """Write a diagnostic result; refuses protected evidence locations."""
    out_dir = Path(out_dir)
    if any(_within(out_dir, root) for root in PROTECTED_ROOTS):
        raise EvidenceOverwriteRefused(
            f"diagnostic output {out_dir} is inside protected acceptance evidence"
        )
    return write_once_json(out_dir / name, data)
