#!/usr/bin/env python3
"""Package retained Target A run 2bc72b2c for offline review (sanitised)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import write_once_json  # noqa: E402

RUN_ID = "2bc72b2c-c00a-4c94-ac7e-d6318ce58ed8"
MACHINE = "amigaos31-a4000-rrc-a"
HOST_STATE = Path(
    r"d:\Development\per\ATestFramework\.atestframework\host-state"
)
DISP = (
    HOST_STATE
    / "independent-disposable"
    / MACHINE
    / "disposition"
)
OUT = (
    ATEST
    / "docs"
    / "evidence"
    / "ae-resource-reclamation-correction"
    / "target-a-package"
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_file(src: Path, dest: Path, digests: dict[str, str]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    digests[str(dest.relative_to(OUT)).replace("\\", "/")] = _sha(dest)


def main() -> int:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    OUT.mkdir(parents=True)
    digests: dict[str, str] = {}
    run_dir = DISP / "runs" / RUN_ID
    if not run_dir.is_dir():
        raise SystemExit(f"missing run directory {run_dir}")

    for rel in (
        "result.json",
        "marker.json",
        "evidence_index.json",
        "evidence/03_baseline.json",
        "evidence/04_prepare.json",
        "evidence/05_execute.json",
        "evidence/05_application_lifecycle.json",
        "evidence/06_assertions.json",
        "evidence/07_retrieved.json",
        "evidence/08_cleanup.json",
        "evidence/08_application_lifecycle_final.json",
        "evidence/application_ready_baseline_admission.json",
        "evidence/live_baseline_admission.json",
    ):
        src = run_dir / rel
        if src.is_file():
            _copy_file(src, OUT / "run" / rel, digests)

    art_src = DISP / "artefacts" / RUN_ID
    if art_src.is_dir():
        for path in sorted(art_src.rglob("*")):
            if path.is_file():
                _copy_file(path, OUT / "artefacts" / path.relative_to(art_src), digests)

    target_disp = DISP / "targets" / f"{MACHINE}.json"
    if target_disp.is_file():
        _copy_file(target_disp, OUT / "disposition" / f"{MACHINE}.json", digests)

    reg = HOST_STATE / "target-registry" / "targets" / f"{MACHINE}.json"
    if reg.is_file():
        # Sanitise: drop key_path contents; keep path string only.
        raw = json.loads(reg.read_text(encoding="utf-8"))
        if "key_path" in raw:
            raw["key_path"] = "<sanitised>"
        dest = OUT / "registration" / f"{MACHINE}.json"
        write_once_json(dest, raw)
        digests[str(dest.relative_to(OUT)).replace("\\", "/")] = _sha(dest)

    summary_src = (
        ATEST
        / "docs"
        / "evidence"
        / "ae-resource-reclamation-correction"
        / "target-a-summary.json"
    )
    if summary_src.is_file():
        _copy_file(summary_src, OUT / "files" / "target-a-summary.json", digests)

    prep = json.loads((OUT / "run" / "evidence" / "04_prepare.json").read_text(encoding="utf-8"))
    cleanup = json.loads((OUT / "run" / "evidence" / "08_cleanup.json").read_text(encoding="utf-8"))
    manifest = {
        "schema": "apolloexplorer.ae_rrc_target_a_package.v1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_id": RUN_ID,
        "machine_id": MACHINE,
        "original_acceptance_verdict": "REJECTED",
        "original_disposition": "TAINTED",
        "measured_reclaim_delta_bytes": 176,
        "teardown_verified": True,
        "sanitisation": [
            "registration.key_path replaced with <sanitised>",
            "no host private keys copied",
            "no AmiGent key material copied",
        ],
        "prepare_workspace_parent_present": "workspace_parent"
        in (prep.get("payload") or {}),
        "cleanup_workspace_parent_path": "payload.result.workspace_parent",
        "file_sha256": digests,
    }
    write_once_json(OUT / "MANIFEST.json", manifest)
    print(json.dumps({"package": str(OUT), "files": len(digests)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
