#!/usr/bin/env python3
"""Run ApolloExplorer disposable lifecycle adoption (ATestFramework ADR-0013).

Consumes an **installed** ``atestframework`` package pinned to a specific
reviewed commit SHA (no hardcoded ``ATestFramework/src`` source dependency).

Preconditions are verified, never assumed:
- ``atestframework`` is imported from an installed non-editable site-packages
  distribution matching ``PINNED_FRAMEWORK_COMMIT``;
- the authoritative DispositionStore holds ``disposable-amigaos-a4000`` as CLEAN
  and admissible (TAINTED / UNKNOWN / RECOVERY_REQUIRED are refused before any
  emulator is launched).

Session lifecycle is enforced by this harness, not by operator or agent
recollection: it launches disposable WinUAE itself as a framework
``ManagedSession`` (refusing if the endpoint is already occupied, never
terminating unrelated instances), and always tears it down on success,
failure, timeout, exception and cancellation. PASS additionally requires
verified process termination and release of the session-owned endpoint.

Never contacts physical ApolloOS, never calls unrestricted EXEC, and never
writes to any sibling disposition store. Each invocation writes its summary to
a new directory under ``evidence/adoption/runs/``; earlier summaries (including
the failed run ``289d6efd``) are never rewritten.
"""

from __future__ import annotations

import argparse
import importlib.metadata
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
SUMMARY_NAME = "AE_LIFECYCLE_ADOPTION_RUN.json"

PINNED_FRAMEWORK_COMMIT = "42fdcdf52993885b1658d06f528a4951c5e5b0c7"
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

from evidence_output import new_output_dir, write_once_json  # noqa: E402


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


def _write_summary(report: dict[str, Any]) -> Path:
    """Each invocation writes a new run directory; earlier summaries are never rewritten."""
    path = write_once_json(new_output_dir(ADOPTION_DIR / "runs", "ae-lifecycle") / SUMMARY_NAME,
                           report)
    print(json.dumps(report, indent=2))
    print(f"summary: {path}")
    return path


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
    winuae_config = (
        Path(args.winuae_config)
        if args.winuae_config
        else Path(
            os.environ.get(
                "ATEST_WINUAE_CONFIG",
                str(host_state / "physical-enablement" / "A4000Test-shell-route-disposable.uae"),
            )
        )
    )
    session_record_dir = (
        Path(args.session_record_dir)
        if args.session_record_dir
        else Path(os.environ.get("ATEST_SESSION_RECORD_DIR", str(host_state / "sessions")))
    )
    return {
        "host_state_root": host_state,
        "disposition_root": disposition_root,
        "key_path": key_path,
        "winuae_config": winuae_config,
        "session_record_dir": session_record_dir,
    }


def acceptance_passed(
    *,
    functional: str,
    infrastructure: str,
    cleanup: str,
    tainted: bool,
    post_disposition: str,
    artefacts_ok: bool,
    teardown_verified: bool,
) -> bool:
    """PASS requires a clean lifecycle result *and* verified emulator teardown."""
    return (
        functional == "PASS"
        and infrastructure == "COMPLETED"
        and cleanup == "CLEAN"
        and not tainted
        and post_disposition == "CLEAN"
        and artefacts_ok
        and teardown_verified
    )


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
    parser.add_argument("--winuae-exe", default=None)
    parser.add_argument("--winuae-config", default=None)
    parser.add_argument("--session-record-dir", default=None)
    parser.add_argument("--max-duration", type=float, default=900.0)
    parser.add_argument("--expected-commit", default=PINNED_FRAMEWORK_COMMIT)
    args = parser.parse_args()

    paths = _resolve_inputs(args)
    disposition_root = paths["disposition_root"]
    key_path = paths["key_path"]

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
    from atestframework.results.types import FunctionalVerdict

    import ae_application_lifecycle_adapter as adapter_mod

    report["machine_id"] = DISPOSABLE_MACHINE_ID

    # --- authoritative disposition (read-only pre-check, before any launch) ---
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

    from atestframework.session import ManagedSession, SessionError, SessionTeardownError
    from atestframework.session.winuae import disposable_winuae_spec, resolve_winuae_paths
    from disposable_session_prep import close_boot_shell, wait_for_workbench

    try:
        exe, config = resolve_winuae_paths(args.winuae_exe, paths["winuae_config"])
        spec = disposable_winuae_spec(
            exe=exe,
            config=config,
            record_dir=paths["session_record_dir"],
            name="ae-adoption-winuae",
            max_duration=args.max_duration,
        )
    except SessionError as exc:
        return _blocked(report, f"managed WinUAE session refused: {_clip(exc)}")

    key = key_path.read_text(encoding="ascii").strip()
    session = ManagedSession(spec)
    session_report: dict[str, Any] = {
        "session_id": session.session_id,
        "record": str(session.record_path),
        "max_duration_seconds": args.max_duration,
    }
    report["session"] = session_report
    result = None
    adapter = None
    blocked_reason = ""
    try:
        with session:
            session_report["pid"] = session.identity.pid if session.identity else None
            session_report["reaped_orphans"] = session.reaped
            wb = wait_for_workbench(host="127.0.0.1", port=16801, key=key)
            session_report["workbench"] = wb
            boot = (
                close_boot_shell(host="127.0.0.1", port=16801, key=key)
                if wb.get("status") == "ready"
                else {"status": "skipped"}
            )
            session_report["boot_shell"] = boot
            if wb.get("status") != "ready":
                blocked_reason = "Workbench not ready in managed session"
            elif boot.get("status") not in {"closed", "no_boot_shell"}:
                blocked_reason = f"boot Shell not closed ({boot.get('status')})"
            elif _port_open(AE_PORT):
                blocked_reason = f"AE port {AE_PORT} already open (isolation refusal)"
            if blocked_reason:
                session.mark_outcome("blocked")
            else:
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
                result = runner.run(defn, lifecycle_authorisation=auth)
                if result.functional != FunctionalVerdict.PASS or result.tainted:
                    session.mark_outcome("failure")
    except SessionTeardownError as exc:
        session_report["teardown"] = exc.report.to_dict()
    except SessionError as exc:
        session_report["error"] = _clip(exc)
        if session.teardown_report is not None:
            session_report["teardown"] = session.teardown_report.to_dict()
        if session.teardown_report is None or session.teardown_report.verified:
            return _blocked(report, f"managed WinUAE session failed: {_clip(exc)}")
    except BaseException as exc:  # noqa: BLE001 - teardown already ran in ManagedSession.__exit__
        report["status"] = "ERROR"
        report["error"] = f"{type(exc).__name__}: {_clip(exc)}"
        teardown = session.teardown_report or session.teardown(f"error:{type(exc).__name__}")
        session_report["teardown"] = teardown.to_dict()
        _write_summary(report)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1

    teardown = session.teardown_report
    if teardown is not None and "teardown" not in session_report:
        session_report["teardown"] = teardown.to_dict()
    teardown_verified = bool(teardown is not None and teardown.verified)
    session_report["teardown_verified"] = teardown_verified

    if result is None:
        if not teardown_verified:
            report["status"] = "FAIL"
            report["reason"] = "emulator teardown not verified"
            _write_summary(report)
            return 1
        return _blocked(report, blocked_reason or "lifecycle run did not start")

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

    success = acceptance_passed(
        functional=result.functional.value,
        infrastructure=result.infrastructure.value,
        cleanup=result.cleanup.value,
        tainted=result.tainted,
        post_disposition=post_disposition.value,
        artefacts_ok=post_exit.get("status") == "ok",
        teardown_verified=teardown_verified,
    )
    report["status"] = "PASS" if success else "FAIL"
    if not teardown_verified:
        report["reason"] = "emulator teardown not verified"
    report["acceptance"] = "prepared_for_operator_review"
    _write_summary(report)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
