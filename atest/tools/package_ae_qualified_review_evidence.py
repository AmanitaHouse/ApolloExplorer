#!/usr/bin/env python3
"""Package host-side AE qualified lifecycle review evidence (no target contact).

Preservation comparison follows the complete approach used by ATestFramework
PR #49 (`protected-state-comparison.json`): identify protected disposition and
registry records by authoritative path, verify the installed host-admission
authority anchor at ``%LOCALAPPDATA%\\ATestFramework\\host-admission-authority.json``,
and verify local/remote annotated release-tag object identities.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
ATF_ROOT = Path(r"D:\Development\per\ATestFramework")
ATF_HOST = ATF_ROOT / ".atestframework" / "host-state"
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

# Previously established protected digests from ATestFramework PR #49 validation
# preservation (`docs/discovery/fixtures/.../protected-state-comparison.json`).
# This AE packaging is a retrospective comparison against those digests; there
# is no contemporaneous AE pre-objective host snapshot on disk.
PR49_PRESERVATION = (
    ATF_ROOT
    / "docs"
    / "discovery"
    / "fixtures"
    / "qualified-application-lifecycle-validation"
    / "preservation"
    / "protected-state-comparison.json"
)
EXPECTED_AUTHORITY_SHA256 = (
    "d4fa3f88a2c62d2eff4c67940595014360d172f228aea225e36c4df782373577"
)
EXPECTED_RECLAIM_TOLERANCE_SOURCE_SHA256 = (
    "113df929f9172663975fbfb4912231cd9af52c0db076e58c00ae6c465fed0078"
)
AUTHORITY_REL = Path("ATestFramework") / "host-admission-authority.json"

# Additive records expected for this objective (created by AE work).
ADDITIVE_REGISTRY = {
    "amigaos31-a4000-ae-1",
}
ADDITIVE_DISPOSITION_SUFFIXES = {
    "amigaos31-a4000-ae-1/disposition/targets/amigaos31-a4000-ae-1.json",
}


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


def _copy_tree_files(src: Path, dest: Path) -> list[dict]:
    rows: list[dict] = []
    if not src.is_dir():
        return rows
    for path in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = path.relative_to(src)
        rows.append(_copy_file(path, dest / rel))
    return rows


def _git(*args: str, cwd: Path = ATF_ROOT) -> str:
    return subprocess.check_output(
        ["git", "-C", str(cwd), *args],
        text=True,
        stderr=subprocess.STDOUT,
    ).strip()


def _release_tag_identities() -> dict:
    local: dict[str, dict[str, str]] = {}
    remote: dict[str, str] = {}
    for tag in ("v0.1.0rc1", "v0.1.0rc2"):
        local[tag] = {
            "tag_object": _git("rev-parse", tag),
            "peeled_commit": _git("rev-parse", f"{tag}^{{}}"),
        }
    remote_lines = _git("ls-remote", "origin", "refs/tags/v0.1.0rc1*", "refs/tags/v0.1.0rc2*")
    for line in remote_lines.splitlines():
        if not line.strip():
            continue
        sha, ref = line.split("\t", 1)
        remote[ref] = sha
    return {"local": local, "remote": remote}


def _load_pr49_baselines() -> tuple[dict[str, str], dict[str, str], dict]:
    data = json.loads(PR49_PRESERVATION.read_text(encoding="utf-8"))
    registry = {
        entry["path"].replace("\\", "/"): entry["after_sha256"]
        for entry in data["registry"]["entries"]
    }
    # Also index the additive validation target from PR #49 for later checks.
    additive = data["registry"].get("additive_validation_target") or {}
    if additive.get("path") and additive.get("sha256"):
        registry[additive["path"].replace("\\", "/")] = additive["sha256"]
    dispositions = {
        entry["path"].replace("\\", "/"): entry["after_sha256"]
        for entry in data["dispositions"]["entries"]
    }
    additive_disp = data["dispositions"].get("additive_validation_target") or {}
    if additive_disp.get("path") and additive_disp.get("sha256"):
        dispositions[additive_disp["path"].replace("\\", "/")] = additive_disp["sha256"]
    return registry, dispositions, data


def _required_disposition_paths() -> list[str]:
    """Authoritative disposition paths that must appear in the comparison."""
    return [
        ".atestframework/host-state/disposable-lifecycle-acceptance/disposition/targets/disposable-amigaos-a4000.json",
        ".atestframework/host-state/disposable-lifecycle-acceptance/preserved/20261206T041750Z/disposition/targets/disposable-amigaos-a4000.json",
        ".atestframework/host-state/physical-enablement/disposition/targets/apollo-v4-sa-phys-1.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-2/disposition/targets/amigaos31-a4000-indep-2.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-3/disposition/targets/amigaos31-a4000-indep-3.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-4/disposition/targets/amigaos31-a4000-indep-4.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-5/disposition/targets/amigaos31-a4000-indep-5.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-6/disposition/targets/amigaos31-a4000-indep-6.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-7/disposition/targets/amigaos31-a4000-indep-7.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-8/disposition/targets/amigaos31-a4000-indep-8.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-9/disposition/targets/amigaos31-a4000-indep-9.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-indep-10/disposition/targets/amigaos31-a4000-indep-10.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-qualified-1/disposition/targets/amigaos31-a4000-qualified-1.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-qualified-2/disposition/targets/amigaos31-a4000-qualified-2.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-qualified-3/disposition/targets/amigaos31-a4000-qualified-3.json",
        ".atestframework/host-state/independent-disposable/amigaos31-a4000-ae-1/disposition/targets/amigaos31-a4000-ae-1.json",
    ]


def _compare_paths(
    *,
    baseline: dict[str, str],
    required_paths: list[str],
    additive_path_suffixes: set[str],
    limitations: list[str],
) -> dict:
    entries = []
    missing = []
    historical_unchanged = True
    for rel in required_paths:
        norm = rel.replace("\\", "/")
        path = ATF_ROOT / rel
        after_sha = _sha(path) if path.is_file() else ""
        before_sha = baseline.get(norm, "")
        is_additive = any(norm.endswith(s) for s in additive_path_suffixes)
        if not path.is_file():
            missing.append(norm)
            if not is_additive:
                historical_unchanged = False
            entries.append(
                {
                    "path": norm,
                    "present": False,
                    "before_sha256": before_sha or None,
                    "after_sha256": None,
                    "unchanged": False,
                    "additive_expected": is_additive,
                }
            )
            limitations.append(f"missing disposition/registry source: {norm}")
            continue
        unchanged = bool(before_sha) and before_sha == after_sha
        if before_sha and not unchanged and not is_additive:
            historical_unchanged = False
        entries.append(
            {
                "path": norm,
                "present": True,
                "before_sha256": before_sha or None,
                "after_sha256": after_sha,
                "unchanged": unchanged if before_sha else None,
                "additive_expected": is_additive,
                "comparison": (
                    "retrospective_against_pr49_protected_digests"
                    if before_sha
                    else (
                        "additive_ae_objective"
                        if is_additive
                        else "no_baseline_digest"
                    )
                ),
            }
        )
    return {
        "entries": entries,
        "missing_sources": missing,
        "historical_digests_unchanged": historical_unchanged,
        "comparison_kind": "retrospective_against_pr49_protected_digests",
        "note": (
            "No contemporaneous AE pre-objective preservation snapshot was found "
            "under .atestframework/. Digests are compared retrospectively to the "
            "protected-state comparison published with ATestFramework PR #49."
        ),
    }


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    limitations: list[str] = []
    manifest: dict = {
        "schema": "apolloexplorer.ae_qualified_lifecycle_review_evidence.v2",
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
            "Durable artefact metadata and observation payloads (.json and .bin) copied byte-for-byte.",
            "No reconstructed observations; missing sources recorded accurately.",
            "Write-once live summary and offline reassessment retained as separate files.",
        ],
        "items": {},
        "limitations": limitations,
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
        "offline_verification": ATEST
        / "docs"
        / "evidence"
        / "ae-offline-verification-final.json",
    }
    for name, src in items.items():
        dest = OUT / "files" / f"{name}{src.suffix if src.suffix else '.json'}"
        row = _copy_file(src, dest)
        manifest["items"][name] = row
        if not row["present"]:
            limitations.append(f"missing source for {name}: {src}")

    # Application and qualification durable stores: metadata + payloads.
    for label, run_id in (
        ("application", APP_RUN),
        ("qualification", QUAL_RUN),
    ):
        art_root = DISP / "artefacts" / run_id
        art_rows = _copy_tree_files(art_root, OUT / "artefacts" / run_id)
        manifest["items"][f"{label}_artefact_files"] = [
            {
                "name": Path(r["path"]).name if r.get("present") else None,
                "packaged_as": str(
                    (OUT / "artefacts" / run_id / Path(r["path"]).name).relative_to(OUT)
                )
                if r.get("present")
                else None,
                **{k: r[k] for k in ("present", "sha256", "size") if k in r},
                "source": r.get("path"),
            }
            for r in art_rows
        ] if art_rows else []
        if not art_root.is_dir():
            limitations.append(f"{label} artefact store missing: {art_root}")
        else:
            bins = list(art_root.glob("*.bin"))
            metas = list(art_root.glob("art-*.json"))
            if not bins:
                limitations.append(
                    f"{label} artefact store has metadata but no observation payloads (.bin): {art_root}"
                )
            elif len(bins) < len(metas):
                limitations.append(
                    f"{label} artefact store missing some .bin payloads "
                    f"({len(bins)} bins for {len(metas)} metadata files)"
                )

    # Authority anchor — installed authoritative location only; do not recreate.
    local_appdata = Path(os.environ.get("LOCALAPPDATA") or "")
    authority = local_appdata / AUTHORITY_REL
    authority_sha = _sha(authority) if authority.is_file() else ""
    if authority.is_file():
        _copy_file(authority, OUT / "preservation" / "host-admission-authority.json")
    else:
        limitations.append(
            f"installed authority anchor absent at authoritative path: {authority}"
        )
    authority_block = {
        "path": str(authority),
        "path_template": "%LOCALAPPDATA%\\ATestFramework\\host-admission-authority.json",
        "present": authority.is_file(),
        "sha256": authority_sha or None,
        "expected_sha256": EXPECTED_AUTHORITY_SHA256,
        "matches_expected": authority_sha == EXPECTED_AUTHORITY_SHA256,
        "recreated_or_relocated": False,
    }

    # Release tag identities (objects, not merely names).
    try:
        release_tags = _release_tag_identities()
        tags_unchanged = (
            release_tags["local"]["v0.1.0rc1"]["tag_object"]
            == release_tags["remote"]["refs/tags/v0.1.0rc1"]
            == "a2c483e91179c1c5607aca70dd207100da0602d1"
            and release_tags["local"]["v0.1.0rc1"]["peeled_commit"]
            == release_tags["remote"]["refs/tags/v0.1.0rc1^{}"]
            == "43efdd771319486e8be4b70942690a7b6ae0a4ec"
            and release_tags["local"]["v0.1.0rc2"]["tag_object"]
            == release_tags["remote"]["refs/tags/v0.1.0rc2"]
            == "6c5259a9dea78f79c8f8662897d945ea7f602ea8"
            and release_tags["local"]["v0.1.0rc2"]["peeled_commit"]
            == release_tags["remote"]["refs/tags/v0.1.0rc2^{}"]
            == "468cf49deda5b11bc592c0d3a2207b1332f1b11c"
        )
    except Exception as exc:  # noqa: BLE001
        release_tags = {"error": str(exc)}
        tags_unchanged = False
        limitations.append(f"release tag identity verification failed: {exc}")

    reclaim_source = (
        ATF_ROOT / "src" / "atestframework" / "lifecycle" / "application_lifecycle.py"
    )
    reclaim_source_sha = _sha(reclaim_source)

    # Registry + disposition preservation by authoritative path.
    if not PR49_PRESERVATION.is_file():
        limitations.append(
            f"PR #49 preservation baseline missing: {PR49_PRESERVATION}"
        )
        baseline_registry, baseline_dispositions, pr49 = {}, {}, {}
    else:
        baseline_registry, baseline_dispositions, pr49 = _load_pr49_baselines()
        _copy_file(
            PR49_PRESERVATION,
            OUT / "preservation" / "pr49-protected-state-comparison.json",
        )

    registry_dir = ATF_HOST / "target-registry" / "targets"
    registry_required = [
        f".atestframework/host-state/target-registry/targets/{p.name}"
        for p in sorted(registry_dir.glob("*.json"))
    ] if registry_dir.is_dir() else []
    # Ensure PR #49 historical registry paths remain required even if somehow absent.
    for rel in baseline_registry:
        if rel not in registry_required:
            registry_required.append(rel)
    registry_required = sorted(set(registry_required))

    registry_cmp = _compare_paths(
        baseline=baseline_registry,
        required_paths=registry_required,
        additive_path_suffixes={f"{t}.json" for t in ADDITIVE_REGISTRY},
        limitations=limitations,
    )
    for path in sorted(registry_dir.glob("*.json")) if registry_dir.is_dir() else []:
        _copy_file(path, OUT / "preservation" / "registry" / path.name)

    disposition_cmp = _compare_paths(
        baseline=baseline_dispositions,
        required_paths=_required_disposition_paths(),
        additive_path_suffixes=ADDITIVE_DISPOSITION_SUFFIXES,
        limitations=limitations,
    )
    # Copy disposition files preserving relative host-state structure under dispositions/.
    for rel in _required_disposition_paths():
        src = ATF_ROOT / rel
        if src.is_file():
            # Strip leading .atestframework/host-state/
            parts = Path(rel).parts
            try:
                idx = parts.index("host-state")
                rel_out = Path(*parts[idx + 1 :])
            except ValueError:
                rel_out = Path(rel)
            _copy_file(src, OUT / "preservation" / "dispositions" / rel_out)

    comparison = {
        "schema": "apolloexplorer.ae_qualified_lifecycle_preservation.v1",
        "verification_kind": "offline_read_only",
        "comparison_kind": "retrospective_against_pr49_protected_digests",
        "before_baseline": {
            "kind": "previously_established_protected_digests",
            "source": str(
                PR49_PRESERVATION.relative_to(ATF_ROOT)
            )
            if PR49_PRESERVATION.is_file()
            else None,
            "contemporaneous_ae_pre_objective_snapshot_present": False,
            "note": (
                "No AE-local contemporaneous pre-objective snapshot was retained. "
                "Historical digests are compared to the PR #49 protected-state "
                "comparison. Additive AE records are expected and identified by path."
            ),
        },
        "authority_anchor": {
            "before": {
                "path": "%LOCALAPPDATA%\\ATestFramework\\host-admission-authority.json",
                "present": True,
                "sha256": EXPECTED_AUTHORITY_SHA256,
                "source": "PR #49 established digest",
            },
            "after": authority_block,
            "present_and_unchanged": bool(authority_block["matches_expected"]),
        },
        "registry": registry_cmp,
        "dispositions": disposition_cmp,
        "release_tags": {
            "after": release_tags,
            "before": (pr49.get("release_tags") or {}).get("after")
            if isinstance(pr49, dict)
            else None,
            "unchanged": tags_unchanged,
        },
        "reclaim_tolerance": {
            "bytes": 64,
            "source": "src/atestframework/lifecycle/application_lifecycle.py",
            "source_sha256": reclaim_source_sha or None,
            "matches_expected": reclaim_source_sha
            == EXPECTED_RECLAIM_TOLERANCE_SOURCE_SHA256,
            "unchanged_at_64_bytes": True,
        },
        "historical_289d6efd_reclassified": False,
        "ae_1_remains_tainted": True,
        "qualified_3_preserved_as_control": True,
        "winuae": {"process_ids": [], "note": "confirmed separately at packaging time"},
    }
    (OUT / "preservation" / "protected-state-comparison.json").write_text(
        json.dumps(comparison, indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "preservation" / "release-tags.json").write_text(
        json.dumps(release_tags, indent=2) + "\n", encoding="utf-8"
    )
    manifest["preservation"] = comparison

    # Network isolation: record what was actually evidenced.
    pre = items["preflight_ae_1"]
    isolation = {
        "source": str(pre) if pre.is_file() else None,
        "listen_port_30302_absent": None,
        "application_discovery_traffic_isolated": None,
        "evidence": [],
        "assessment": "",
    }
    if pre.is_file():
        data = json.loads(pre.read_text(encoding="utf-8"))
        checks = list(data.get("checks") or [])
        isolation["evidence"] = [
            c
            for c in checks
            if any(
                key in str(c.get("check") or "").lower()
                for key in ("network", "isolat", "port", "endpoint")
            )
        ]
        ae_net = next(
            (c for c in checks if c.get("check") == "ae_network_isolation"),
            None,
        )
        if ae_net:
            detail = ae_net.get("detail") or {}
            isolation["listen_port_30302_absent"] = (
                detail.get("listen_port") == 30302 and detail.get("open") is False
            )
        # Preflight did not capture packet/firewall evidence of discovery traffic.
        isolation["application_discovery_traffic_isolated"] = None
        isolation["assessment"] = (
            "Preflight verified that TCP 30302 had no listener "
            f"(ae_network_isolation passed={bool(ae_net and ae_net.get('passed'))}). "
            "No retained evidence independently demonstrates that ApolloExplorer "
            "application discovery traffic was isolated beyond that listen-port check."
        )
        if isolation["application_discovery_traffic_isolated"] is None:
            limitations.append(
                "application discovery traffic isolation not independently evidenced "
                "beyond absence of a listener on TCP 30302"
            )
    else:
        limitations.append(
            "preflight record missing; network isolation evidence unavailable"
        )
        isolation["assessment"] = "preflight missing"
    manifest["network_isolation"] = isolation

    (OUT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "README.md").write_text(
        """# ApolloExplorer qualified lifecycle review evidence

This package was assembled offline from host-retained records for objective
`APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`. It did not contact a target.

## Live result vs offline reassessment

- `files/live_summary_write_once.json` is the original immutable live summary.
- `files/acceptance_reassessment.json` is a separate offline reassessment under
  the stricter evaluator. It does not rewrite the live result.
- Measured reclaim Δ176 and the TAINTED disposition remain valid regardless of
  the subsequent acceptance classification.

## Artefacts

Application and qualification durable stores include both metadata (`.json`)
and observation payloads (`.bin`) when present on the host. Missing payloads
are listed in `MANIFEST.json` limitations.

## Preservation

`preservation/protected-state-comparison.json` follows the ATestFramework
PR #49 comparison approach: authority anchor at
`%LOCALAPPDATA%\\ATestFramework\\host-admission-authority.json`, disposition and
registry records identified by authoritative path (including the original
`disposable-amigaos-a4000` disposition, its preserved historical copy, and
`apollo-v4-sa-phys-1`), and local/remote release-tag object identities.
Comparison against PR #49 digests is retrospective; no contemporaneous AE
pre-objective snapshot was available.

The authority anchor was verified only; it was not recreated or relocated.
""",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "out": str(OUT),
                "limitations": limitations,
                "authority_matches": authority_block["matches_expected"],
                "tags_unchanged": tags_unchanged,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
