#!/usr/bin/env python3
"""Build ApolloExplorerSrv (when CrossDev is present) and record SHA-256 identity.

Diagnostic only: the report, the staged binary and its SHA-256 are written to a
new directory under ``evidence/diagnostics/``. The tested binaries in
``artifacts/`` and the review evidence are never rewritten; promoting a new
build into ``artifacts/`` is a separate, reviewed change.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
AE_ROOT = ATEST.parent
AMIGA = AE_ROOT / "Amiga"
BINARY_NAME = "ApolloExplorerSrv"
sys.path.insert(0, str(ATEST))

from evidence_output import (  # noqa: E402
    diagnostics_dir,
    write_diagnostic_json,
    write_once_bytes,
    write_once_text,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _candidate_crossdev_prefixes() -> list[Path]:
    env = os.environ.get("APOLLOCROSSDEV_PREFIX")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env))
    # Makefile default: Amiga/../../ApolloCrossDev/Compilers/GCC-6.50-Patched
    candidates.extend(
        [
            AE_ROOT.parent / "ApolloCrossDev" / "Compilers" / "GCC-6.50-Patched",
            AE_ROOT.parent.parent / "ApolloCrossDev" / "Compilers" / "GCC-6.50-Patched",
            Path("/opt/ApolloCrossDev/Compilers/GCC-6.50-Patched"),
            Path.home() / "ApolloCrossDev" / "Compilers" / "GCC-6.50-Patched",
        ]
    )
    return candidates


def find_crossdev() -> Path | None:
    for prefix in _candidate_crossdev_prefixes():
        gcc = prefix / "bin" / "m68k-amigaos-gcc"
        if gcc.is_file():
            return prefix
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    out_dir = diagnostics_dir("build_identity")
    report: dict = {
        "generated_at": _utc_now(),
        "binary_name": BINARY_NAME,
        "amiga_dir": str(AMIGA),
        "status": "incomplete",
    }

    prefix = find_crossdev()
    if prefix is None:
        report.update(
            {
                "status": "limitation",
                "limitation_code": "APOLLOCROSSDEV_NOT_FOUND",
                "detail": (
                    "ApolloCrossDev GCC 6.50 Patched was not found at Makefile-relative "
                    "or common locations. Binary identity cannot be produced in this "
                    "session without installing CrossDev or setting APOLLOCROSSDEV_PREFIX. "
                    "No silent substitute binary was used."
                ),
                "candidates_checked": [str(p) for p in _candidate_crossdev_prefixes()],
            }
        )
        write_diagnostic_json(out_dir, "build_identity.json", report)
        print(json.dumps(report, indent=2))
        return 2

    report["crossdev_prefix"] = str(prefix)
    gcc = prefix / "bin" / "m68k-amigaos-gcc"
    env = os.environ.copy()
    # Honour Makefile PREFIX by running make with absolute compiler via PATH
    env["PATH"] = f"{prefix / 'bin'}:{env.get('PATH', '')}"

    # The Makefile hard-codes PREFIX relative to Amiga/; if that path is wrong,
    # invoke gcc directly with the same flags.
    makefile_prefix = (AMIGA / ".." / ".." / "ApolloCrossDev" / "Compilers" / "GCC-6.50-Patched").resolve()
    if makefile_prefix == prefix.resolve():
        cmd = ["make", "-C", str(AMIGA), BINARY_NAME]
    else:
        report["makefile_prefix_mismatch"] = str(makefile_prefix)
        report["build_mode"] = "direct_gcc"
        srcs = [
            "ApolloExplorerServerAmiga.c",
            "AEClientThread.c",
            "AEDiscoveryThread.c",
            "AEUtil.c",
            "protocol.c",
            "DeletePath.c",
            "DirectoryList.c",
            "SendFile.c",
            "ReceiveFile.c",
            "MakeDir.c",
            "VolumeList.c",
        ]
        target = "m68k-amigaos"
        includes = [
            f"-I{AMIGA}",
            f"-I{AMIGA.parent}",
            f"-I{prefix / target / 'libnix' / 'include'}",
            f"-I{prefix / target / 'sys-include'}",
            f"-I{prefix / target / 'ndk32-include' / 'Include_H'}",
        ]
        cmd = [
            str(gcc),
            "-noixemul",
            "-O2",
            "-m68040",
            "-m68881",
            "-ffast-math",
            "-fomit-frame-pointer",
            *includes,
            *[str(AMIGA / s) for s in srcs],
            "-lamiga",
            "-o",
            str(AMIGA / BINARY_NAME),
        ]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(AMIGA),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        report.update(
            {
                "status": "limitation",
                "limitation_code": "BUILD_TOOL_MISSING",
                "detail": str(exc),
            }
        )
        write_diagnostic_json(out_dir, "build_identity.json", report)
        print(json.dumps(report, indent=2))
        return 2

    report["build_cmd"] = cmd if isinstance(cmd[0], str) else [str(c) for c in cmd]
    report["build_returncode"] = proc.returncode
    report["stdout_tail"] = (proc.stdout or "")[-4000:]
    report["stderr_tail"] = (proc.stderr or "")[-4000:]

    binary = AMIGA / BINARY_NAME
    if proc.returncode != 0 or not binary.is_file():
        report["status"] = "build_failed"
        write_diagnostic_json(out_dir, "build_identity.json", report)
        print(json.dumps(report, indent=2))
        return 1

    digest = sha256_file(binary)
    size = binary.stat().st_size
    staged = write_once_bytes(out_dir / BINARY_NAME, binary.read_bytes())
    report.update(
        {
            "status": "verified",
            "path": str(binary),
            "staged_path": str(staged),
            "sha256": digest,
            "size_bytes": size,
            "workload_id": "apolloexplorer.server",
        }
    )
    write_diagnostic_json(out_dir, "build_identity.json", report)
    write_once_text(out_dir / f"{BINARY_NAME}.sha256", f"{digest}  {BINARY_NAME}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
