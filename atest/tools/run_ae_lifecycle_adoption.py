#!/usr/bin/env python3
"""Run ApolloExplorer disposable lifecycle adoption (ATestFramework ADR-0013).

Consumes an **installed** ``atestframework`` package pinned to a specific
reviewed commit SHA (no hardcoded ``ATestFramework/src`` source dependency).

Preconditions are verified, never assumed:
- ``atestframework`` is imported from an installed non-editable site-packages
  distribution matching ``PINNED_FRAMEWORK_COMMIT``;
- the disposable WinUAE session is owned (session ownership tool);
- the authoritative DispositionStore holds ``disposable-amigaos-a4000`` as CLEAN
  and admissible (TAINTED / UNKNOWN / RECOVERY_REQUIRED are refused).

Does not launch or stop WinUAE, never contacts physical ApolloOS, never calls
unrestricted EXEC, and never writes to any sibling disposition store.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ATEST_ROOT = Path(__file__).resolve().parents[1]
ADOPTION_DIR = ATEST_ROOT / "evidence" / "adoption"
ARTEFACT_ROOT = ADOPTION_DIR / "artefacts"
SUMMARY_PATH = ADOPTION_DIR / "AE_LIFECYCLE_ADOPTION_RUN.json"

PINNED_FRAMEWORK_COMMIT = "efae401eadb2113c0fa0c635186d8c4b2c927add"
PINNED_FRAMEWORK_REPO_PREFIX = "https://github.com/AmanitaHouse/ATestFramework"

TEST_ID = "lifecycle.ae.disposable.minimal"
OBJECTIVE_ID = "APOLLOEXPLORER_DISPOSABLE_LIFECYCLE_ADOPTION"
AE_PORT = 30302
RECLAIM_CLAMP_BYTES = 64
REQUIRED_DOMAINS = (
    "target_health",
    "process_termination",
    "filesystem",
    "resources",
)

# Consumer package imports only (never ATestFramework/src).
if str(ATEST_ROOT) not in sys.path:
    sys.path.insert(0, str(ATEST_ROOT))


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clip(text: Any, limit: int = 400) -> str:
    s = str(text)
    return s if len(s) <= limit else s[:limit] + "...[clipped]"


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _write_summary(report: dict[str, Any]) -> None:
    ADOPTION_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def _blocked(report: dict[str, Any], reason: str, **extra: Any) -> int:
    report["status"] = "BLOCKED"
    report["reason"] = reason
    report.update(extra)
    _write_summary(report)
    return 2


def _default_host_state_root() -> Path:
    env = os.environ.get("ATEST_HOST_STATE_ROOT")
    if env:
        return Path(env)
    return Path("D:/Development/per/ATestFramework/.atestframework/host-state")


def _resolve_inputs(args: argparse.Namespace) -> dict[str, Path]:
    host_state = Path(args.host_state_root) if args.host_state_root else _default_host_state_root()
    disposition_root = (
        Path(args.disposition_root)
        if args.disposition_root
        else Path(
            os.environ.get(
                "ATEST_DISPOSITION_ROOT",
                str(host_state / "disposable-lifecycle-acceptance" / "disposition"),
            )
        )
    )
    key_path = (
        Path(args.key_path)
        if args.key_path
        else Path(
            os.environ.get(
                "ATEST_DISPOSABLE_KEY",
                str(
                    host_state
                    / "physical-enablement"
                    / "disposable-r92-a4000"
                    / "evidence"
                    / "shell-route-rehearsal"
                    / "disposable-shell-route.key"
                ),
            )
        )
    )
    session_tool = (
        Path(args.session_tool)
        if args.session_tool
        else Path(
            os.environ.get(
                "ATEST_SESSION_TOOL",
                str(host_state.parents[1] / "tools" / "disposable_winuae_session.py"),
            )
        )
    )
    return {
        "host_state_root": host_state,
        "disposition_root": disposition_root,
        "key_path": key_path,
        "session_tool": session_tool,
    }


def _load_session_tool(session_tool: Path):
    spec = importlib.util.spec_from_file_location(
        "disposable_winuae_session", str(session_tool)
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {session_tool}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _verify_installed_framework(expected_commit: str) -> tuple[bool, str, dict[str, Any]]:
    try:
        import atestframework
        from atestframework.lifecycle.application_lifecycle import LIFECYCLE_CAPABILITY
    except ImportError as exc:
        return False, f"atestframework import failed: {_clip(exc)}", {}

    af_file = Path(atestframework.__file__).resolve()
    parts_lower = [p.lower() for p in af_file.parts]
    if "site-packages" not in parts_lower and "dist-packages" not in parts_lower:
        return (
            False,
            "atestframework must come from an installed package (site-packages), not a source tree",
            {"imported_from": str(af_file)},
        )

    try:
        dist = importlib.metadata.distribution("atestframework")
    except importlib.metadata.PackageNotFoundError as exc:
        return False, f"atestframework distribution metadata missing: {exc}", {
            "imported_from": str(af_file)
        }

    direct_raw = dist.read_text("direct_url.json")
    if not direct_raw:
        return (
            False,
            "atestframework direct_url.json missing; pinned VCS commit cannot be verified",
            {"imported_from": str(af_file), "version": dist.version},
        )
    direct = json.loads(direct_raw)
    dir_info = direct.get("dir_info") or {}
    if dir_info.get("editable") or "vcs_info" not in direct:
        return (
            False,
            "atestframework must be a non-editable pinned VCS installation",
            {"imported_from": str(af_file), "direct_url": direct},
        )
    vcs = direct.get("vcs_info") or {}
    url = str(direct.get("url") or "")
    commit_id = str(vcs.get("commit_id") or "")
    if not url.startswith(PINNED_FRAMEWORK_REPO_PREFIX):
        return (
            False,
            f"atestframework installed from unexpected repo URL: {url!r}",
            {"imported_from": str(af_file), "direct_url": direct},
        )
    if vcs.get("vcs") != "git" or commit_id != expected_commit:
        return (
            False,
            f"atestframework commit mismatch: got {commit_id!r}, expected {expected_commit!r}",
            {"imported_from": str(af_file), "direct_url": direct},
        )
    if LIFECYCLE_CAPABILITY != "lifecycle.application":
        return (
            False,
            "lifecycle.application capability not present",
            {"imported_from": str(af_file), "lifecycle_capability": LIFECYCLE_CAPABILITY},
        )

    return (
        True,
        "ok",
        {
            "imported_from": str(af_file),
            "version": getattr(atestframework, "__version__", dist.version),
            "pinned_commit": expected_commit,
            "installed_commit": commit_id,
            "installed_url": url,
            "requested_revision": vcs.get("requested_revision"),
            "editable": False,
            "lifecycle_capability": LIFECYCLE_CAPABILITY,
        },
    )


def _verify_artefacts(run_dir: Path) -> dict[str, Any]:
    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore

    try:
        store = DurableRetainedArtefactStore.load(run_dir)
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "error": _clip(exc)}
    rows = []
    for aid, record in store._records.items():
        issues = store.verify(
            artefact_id=aid, expected_digest=record.content_digest, domain=record.domain
        )
        rows.append(
            {
                "artefact_id": aid,
                "domain": record.domain,
                "digest": record.content_digest,
                "captured_seq": record.captured_seq,
                "issues": [_clip(i) for i in issues],
            }
        )
    domains = {r["domain"] for r in rows}
    missing = [d for d in REQUIRED_DOMAINS if d not in domains]
    ok = bool(rows) and not missing and all(not r["issues"] for r in rows)
    return {
        "status": "ok" if ok else "failed",
        "artefact_count": len(rows),
        "missing_domains": missing,
        "artefacts": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host-state-root", default=None)
    parser.add_argument("--disposition-root", default=None)
    parser.add_argument("--key-path", default=None)
    parser.add_argument("--session-tool", default=None)
    parser.add_argument("--expected-commit", default=PINNED_FRAMEWORK_COMMIT)
    args = parser.parse_args()

    paths = _resolve_inputs(args)
    disposition_root = paths["disposition_root"]
    key_path = paths["key_path"]
    session_tool_path = paths["session_tool"]

    report: dict[str, Any] = {
        "generated_at": _utc_now(),
        "objective_id": OBJECTIVE_ID,
        "test_id": TEST_ID,
        "consumer": "ApolloExplorer/atest",
        "bounds": {
            "no_physical_apolloos": True,
            "no_amiga_exec": True,
            "no_confined_micro_app_vehicle": True,
            "no_sibling_disposition_bypass": True,
            "pinned_installed_package_only": True,
            "reclaim_clamp_bytes": RECLAIM_CLAMP_BYTES,
        },
        "disposition_root": str(disposition_root),
    }

    # --- verify installed pinned framework package (no ATestFramework/src) ---
    fw_ok, fw_err, fw_meta = _verify_installed_framework(args.expected_commit)
    report["atestframework"] = fw_meta
    if not fw_ok:
        return _blocked(report, fw_err)

    # --- verify amigent package import ---
    try:
        import amigent
    except ImportError as exc:
        return _blocked(report, f"amigent package import failed: {_clip(exc)}")
    report["amigent"] = {
        "imported_from": str(Path(amigent.__file__).resolve()),
        "version": getattr(amigent, "__version__", ""),
    }

    # --- static preconditions ---
    for label, path in (
        ("session_tool", session_tool_path),
        ("disposable_key", key_path),
        ("server_binary", ATEST_ROOT / "artifacts" / "ApolloExplorerSrv"),
        ("launcher_binary", ATEST_ROOT / "artifacts" / "ae_lifecycle_launcher"),
        ("fixture", ATEST_ROOT / "fixtures" / "ram_dir_fixture.json"),
    ):
        if not Path(path).exists():
            return _blocked(report, f"missing {label}", missing_path=str(path))
    if _port_open(AE_PORT):
        return _blocked(
            report, f"AE port {AE_PORT} already open (isolation refusal)"
        )

    from atestframework.adapt.amigent.disposable_endpoint import (
        DISPOSABLE_MACHINE_ID,
    )
    from atestframework.disposition.store import (
        CorruptStateError,
        DispositionStore,
        TargetDisposition,
    )
    from atestframework.lifecycle.application_lifecycle import (
        seal_lifecycle_objective_authorisation,
    )
    from atestframework.lifecycle.runner import LifecycleRunner
    from atestframework.model.load import load_test_definition
    from atestframework.results.types import (
        CleanupDisposition,
        FunctionalVerdict,
        InfrastructureOutcome,
    )

    import ae_application_lifecycle_adapter as adapter_mod

    report["machine_id"] = DISPOSABLE_MACHINE_ID

    # --- session ownership (external WinUAE ownership tool) ---
    try:
        session_tool = _load_session_tool(session_tool_path)
        ownership = session_tool.verify_session_ownership()
    except Exception as exc:  # noqa: BLE001
        return _blocked(report, f"session ownership check failed: {_clip(exc)}")
    report["session_ownership"] = {
        "status": ownership.get("status"),
        "reason": ownership.get("reason"),
        "verified_pid": ownership.get("verified_pid"),
        "verified_start_time": ownership.get("verified_start_time"),
    }
    if ownership.get("status") != "owned":
        return _blocked(report, "disposable WinUAE session ownership not verified")

    # --- authoritative disposition (read-only pre-check) ---
    if not disposition_root.is_dir():
        return _blocked(report, "authoritative disposition store not found")
    try:
        store = DispositionStore(disposition_root)
        record = store.load_target(DISPOSABLE_MACHINE_ID)
        admissible, why = store.is_admissible(DISPOSABLE_MACHINE_ID)
    except CorruptStateError as exc:
        return _blocked(report, f"disposition store corrupt: {_clip(exc)}")
    report["pre_run_disposition"] = {
        "disposition": record.disposition.value,
        "admissible": admissible,
        "reason": _clip(why or record.reason),
        "recovery_verified": record.recovery_verified,
    }
    if record.disposition != TargetDisposition.CLEAN or not admissible:
        return _blocked(
            report,
            f"disposition {record.disposition.value}; target not admissible",
        )

    # --- sealed objective authorisation + test ---
    session_path = adapter_mod.SESSION_PATH
    defn = load_test_definition(
        {
            "id": TEST_ID,
            "description": (
                "ApolloExplorer server lifecycle on disposable WinUAE: "
                "startup, readiness, DIR fixture, orderly shutdown, reclaim"
            ),
            "environment": "workbench",
            "required_capabilities": [
                "lifecycle.application",
                "sim.baseline",
                "sim.cleanup",
                "sim.filesystem",
            ],
            "safety": {"write_scope": "ram_volatile"},
            "resources": {"min_free_bytes": 100, "max_scratch_bytes": 262144},
            "prepare": [{"op": "mkdir", "path": session_path}],
            "execute": [{"op": "observe_application_lifecycle"}],
            "assertions": [
                {"kind": "output_equals", "value": adapter_mod.EXPECTED_OUTPUT},
            ],
            "evidence": [
                {"kind": "stdout"},
                {"kind": "application_lifecycle"},
                {"kind": "baseline"},
            ],
            "cleanup": [{"op": "rmdir", "path": session_path}],
            "cleanup_verify": [{"kind": "path_absent", "path": session_path}],
        }
    )
    session_id = "session.lifecycle.ae.disposable." + datetime.now(
        timezone.utc
    ).strftime("%Y%m%dT%H%M%SZ")
    auth = seal_lifecycle_objective_authorisation(
        objective_id="objective.lifecycle.ae.disposable",
        target_id=DISPOSABLE_MACHINE_ID,
        session_id=session_id,
        test_id=defn.id,
        permitted_prepare=[{"op": o.op, "args": dict(o.args)} for o in defn.prepare],
        permitted_execute=[{"op": o.op, "args": dict(o.args)} for o in defn.execute],
        permitted_cleanup=[{"op": o.op, "args": dict(o.args)} for o in defn.cleanup],
        fictional=False,
        max_reclaim_tolerance_bytes=RECLAIM_CLAMP_BYTES,
    )
    report["session_id"] = session_id
    report["ae_staging_ownership"] = (
        "RAM:atest-ae and RAM:AEFixture are acquired by the adapter during "
        "execute (verified acquisitions) and removed at cleanup"
    )

    key = key_path.read_text(encoding="ascii").strip()
    adapter = adapter_mod.AeApplicationLifecycleAdapter(
        host="127.0.0.1",
        port=16801,
        roster="127.0.0.1",
        key=key,
        amigent_src=None,
        objective_authorised=True,
        require_tls=False,
        expected_machine_id=DISPOSABLE_MACHINE_ID,
        durable_artefact_root=ARTEFACT_ROOT,
    )

    runner = LifecycleRunner(
        store,
        adapter,
        target_id=DISPOSABLE_MACHINE_ID,
        machine_id=DISPOSABLE_MACHINE_ID,
    )
    try:
        result = runner.run(defn, lifecycle_authorisation=auth)
    except Exception as exc:  # noqa: BLE001
        report["status"] = "ERROR"
        report["error"] = f"{type(exc).__name__}: {_clip(exc)}"
        _write_summary(report)
        return 1

    post_disposition = store.load_target(DISPOSABLE_MACHINE_ID).disposition
    artefact_dir = ARTEFACT_ROOT / result.run_id
    post_exit = _verify_artefacts(artefact_dir)
    ae_detail = adapter.fetch_evidence(("ae_lifecycle",)).get("ae_lifecycle", {})
    report["ae_lifecycle_detail"] = ae_detail
    report["run"] = {
        "run_id": result.run_id,
        "functional": result.functional.value,
        "infrastructure": result.infrastructure.value,
        "cleanup": result.cleanup.value,
        "tainted": result.tainted,
        "taint_reason": _clip(result.taint_reason or ""),
        "messages": [_clip(m) for m in result.messages],
        "post_run_disposition": post_disposition.value,
        "reclaim_delta_bytes": getattr(adapter, "last_reclaim_delta_bytes", None),
        "durable_artefact_dir": str(artefact_dir),
    }
    report["post_runner_artefact_retrieval"] = post_exit

    success = (
        result.functional == FunctionalVerdict.PASS
        and result.infrastructure == InfrastructureOutcome.COMPLETED
        and result.cleanup == CleanupDisposition.CLEAN
        and not result.tainted
        and post_disposition == TargetDisposition.CLEAN
        and post_exit.get("status") == "ok"
    )
    report["status"] = "PASS" if success else "FAIL"
    report["acceptance"] = "prepared_for_operator_review"
    _write_summary(report)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
