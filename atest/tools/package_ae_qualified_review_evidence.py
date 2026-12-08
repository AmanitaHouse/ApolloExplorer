#!/usr/bin/env python3
"""Package host-side AE qualified lifecycle review evidence (no target contact)."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
ATF_HOST = Path(r"D:\Development\per\ATestFramework\.atestframework\host-state")
DISP = (
    ATF_HOST
    / "independent-disposable"
    / "amigaos31-a4000-ae-1"
    / "disposition"
)
OUT = ATEST / "docs" / "evidence" / "ae-qualified-lifecycle-acceptance"
APP_RUN = "235c6bf4-6662-4051-9fd9-16d0c09b36a2"
QUAL_RUN = "053ba244-fbf4-4d33-8442-f1af7444f3f2"
SESSION = "disposable-amigaos31-a4000-ae-1-58d2e14aa478"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _copy_file(src: Path, dest: Path) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src.is_file():
        return {"path": str(src), "present": False}
    shutil.copy2(src, dest)
    return {
        "path": str(src),
        "present": True,
        "sha256": _sha(dest),
        "size": dest.stat().st_size,
    }


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    manifest: dict = {
        "schema": "apolloexplorer.ae_qualified_lifecycle_review_evidence.v1",
        "packaged_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_contact": False,
        "objective_id": "APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE",
        "registered_target": "amigaos31-a4000-ae-1",
        "application_run_id": APP_RUN,
        "qualification_run_id": QUAL_RUN,
        "session_id": SESSION,
        "framework_commit_at_execution": "e05575f25bdce78c28340e94e3c2e1079c0192de",
        "framework_commit_current_pin": "42fdcdf52993885b1658d06f528a4951c5e5b0c7",
        "product_source_commit": "d6b85835022412310aa33d293f4f7ea6f3f0e0c8",
        "server_build_sha256": "a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f",
        "historical_artifact_sha256": "12b837d0d83ad696153d9714e86e862e0ddc4be9676b305d966bcc26509d929d",
        "sanitisation": [
            "Copied host disposition/session/preflight JSON without alteration of measured fields.",
            "No reconstructed observations; missing sources recorded as present=false.",
            "Write-once live summary and reassessment retained as separate files.",
        ],
        "items": {},
        "limitations": [],
        "preservation": {},
    }

    items = {
        "live_summary_write_once": ATEST
        / "evidence"
        / "adoption"
        / "runs"
        / "ae-qualified-lifecycle-ae-1-summary.json",
        "acceptance_reassessment": ATEST
        / "docs"
        / "evidence"
        / "ae-1-acceptance-reassessed.json",
        "sanitised_summary": ATEST
        / "docs"
        / "evidence"
        / "ae-1-live-summary-sanitised.json",
        "preflight_ae_1": ATEST
        / "evidence"
        / "adoption"
        / "runs"
        / "preflight-ae-1.json",
        "application_result": DISP / "runs" / APP_RUN / "result.json",
        "application_ready_admission": DISP
        / "runs"
        / APP_RUN
        / "evidence"
        / "application_ready_baseline_admission.json",
        "live_baseline_admission": DISP
        / "runs"
        / APP_RUN
        / "evidence"
        / "live_baseline_admission.json",
        "prepare_evidence": DISP / "runs" / APP_RUN / "evidence" / "04_prepare.json",
        "cleanup_evidence": DISP / "runs" / APP_RUN / "evidence" / "08_cleanup.json",
        "lifecycle_execute": DISP
        / "runs"
        / APP_RUN
        / "evidence"
        / "05_application_lifecycle.json",
        "lifecycle_final": DISP
        / "runs"
        / APP_RUN
        / "evidence"
        / "08_application_lifecycle_final.json",
        "qualification_result": DISP / "runs" / QUAL_RUN / "result.json",
        "qualification_live_baseline": DISP
        / "runs"
        / QUAL_RUN
        / "evidence"
        / "live_baseline_admission.json",
        "disposition_target": DISP / "targets" / "amigaos31-a4000-ae-1.json",
        "session_record": ATF_HOST / "sessions" / f"{SESSION}.json",
        "registration": ATF_HOST
        / "target-registry"
        / "targets"
        / "amigaos31-a4000-ae-1.json",
        "build_identity": ATEST
        / "docs"
        / "build-identity"
        / "ApolloExplorerSrv-d6b8583.json",
    }
    for name, src in items.items():
        dest = OUT / "files" / f"{name}{src.suffix if src.suffix else '.json'}"
        row = _copy_file(src, dest)
        manifest["items"][name] = row
        if not row["present"]:
            manifest["limitations"].append(f"missing source for {name}: {src}")

    # Durable artefact index (digests only; binaries optional)
    art_root = DISP / "artefacts" / APP_RUN
    art_index = []
    if art_root.is_dir():
        for meta in sorted(art_root.glob("*.json")):
            art_index.append(
                {
                    "name": meta.name,
                    "sha256": _sha(meta),
                    "size": meta.stat().st_size,
                }
            )
            _copy_file(meta, OUT / "artefacts" / APP_RUN / meta.name)
    else:
        manifest["limitations"].append(f"artefact store missing: {art_root}")
    manifest["items"]["application_artefact_index"] = art_index

    # Preservation: full registry + disposition digests, tags, tolerance, anchor
    registry = ATF_HOST / "target-registry" / "targets"
    reg_digests = {
        p.stem: _sha(p) for p in sorted(registry.glob("*.json"))
    } if registry.is_dir() else {}
    disp_roots = ATF_HOST / "independent-disposable"
    disp_digests = {}
    if disp_roots.is_dir():
        for target_dir in sorted(disp_roots.glob("amigaos31-a4000-*/disposition/targets/*.json")):
            disp_digests[target_dir.stem] = _sha(target_dir)
    tags_dir = Path(r"D:\Development\per\ATestFramework")
    # Annotated tags via git
    import subprocess

    try:
        tags = subprocess.check_output(
            ["git", "-C", str(tags_dir), "tag", "-l", "v*"],
            text=True,
        ).split()
    except Exception as exc:  # noqa: BLE001
        tags = []
        manifest["limitations"].append(f"tag listing failed: {exc}")
    anchor = ATF_HOST / "host-authority" / "anchor.json"
    if not anchor.is_file():
        # common alternate locations
        candidates = list(ATF_HOST.rglob("anchor.json"))
        anchor = candidates[0] if candidates else anchor
    manifest["preservation"] = {
        "registry_target_sha256": reg_digests,
        "disposition_target_sha256": disp_digests,
        "qualified_3_registry_sha256": reg_digests.get("amigaos31-a4000-qualified-3"),
        "ae_1_disposition_sha256": disp_digests.get("amigaos31-a4000-ae-1"),
        "release_tags": tags,
        "reclaim_tolerance_bytes": 64,
        "host_authority_anchor": {
            "path": str(anchor),
            "present": anchor.is_file(),
            "sha256": _sha(anchor) if anchor.is_file() else "",
        },
        "historical_289d6efd_reclassified": False,
        "ae_1_remains_tainted": True,
        "qualified_3_preserved_as_control": True,
    }

    # Network isolation note from preflight if present
    pre = items["preflight_ae_1"]
    if pre.is_file():
        data = json.loads(pre.read_text(encoding="utf-8"))
        manifest["network_isolation_from_preflight"] = [
            c for c in data.get("checks") or [] if "network" in c.get("check", "") or "isolation" in c.get("check", "") or "port" in c.get("check", "")
        ]
    else:
        manifest["limitations"].append(
            "preflight record missing; discovery-port isolation not packaged from live host file"
        )

    (OUT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"out": str(OUT), "limitations": manifest["limitations"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
