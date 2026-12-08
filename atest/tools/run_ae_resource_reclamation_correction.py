#!/usr/bin/env python3
"""Qualify one disposable AmigaOS 3.1 session, then observe ApolloExplorer.

No emulator is launched by ``preflight``. ``run`` launches only through the
installed framework's ManagedSession CLI and never closes the boot Shell or
otherwise warms the environment before the cold Stage 3 baseline.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import socket
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

ATEST_ROOT = Path(__file__).resolve().parents[1]
SPECS = ATEST_ROOT / "specs"
if str(ATEST_ROOT) not in sys.path:
    sys.path.insert(0, str(ATEST_ROOT))

import qualified_acceptance as acceptance  # noqa: E402
from disposition_record import verify_registered_disposition_record  # noqa: E402
from evidence_output import write_once_json  # noqa: E402

# Merged ATestFramework main after PR #52 squash-merge.
# Historical RRC Target A execution used 9bbc5ea87914285380ded6095df1f68f11548ed7.
# Historical qualified-lifecycle live run 235c6bf4 used e05575f….
PINNED_FRAMEWORK_COMMIT = "8e54de252c8d9b790f66914f718671d52637111b"
HISTORICAL_RRC_TARGET_A_FRAMEWORK_COMMIT = (
    "9bbc5ea87914285380ded6095df1f68f11548ed7"
)
HISTORICAL_LIVE_FRAMEWORK_COMMIT = "e05575f25bdce78c28340e94e3c2e1079c0192de"
PINNED_FRAMEWORK_REPOSITORY = "https://github.com/AmanitaHouse/ATestFramework"
OBJECTIVE_ID = "APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION"
QUALIFICATION_PLAN = "Q-amigaos31-a4000-workbench-newshell"
QUALIFICATION_SPEC = SPECS / "ae_environment_qualification.json"
APPLICATION_SPEC = SPECS / "ae_qualified_application_lifecycle.json"
ADAPTER = "ae_application_lifecycle"
DEFAULT_SERVER = (
    ATEST_ROOT
    / "artifacts"
    / "builds"
    / "d6b8583-a0a164b7571c"
    / "ApolloExplorerSrv"
)
DEFAULT_SERVER_SHA256 = (
    "a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f"
)
DEFAULT_LAUNCHER = ATEST_ROOT / "artifacts" / "ae_lifecycle_launcher"
DEFAULT_LAUNCHER_SHA256 = (
    "ac5956afad504efc1161c83a1c52342f4d76bb92ee301c9feffa5af48a733088"
)
AE_PORT = 30302
MAX_SESSION_SECONDS = 1800

REQUIRED_IMPORTS = (
    "atestframework",
    "atestframework.session.cli",
    "atestframework.qualification_profile",
    "PIL",
    "PIL.Image",
    "capstone",
    "packaging",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _consumer_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    return env


def _run_atest(args: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    # cwd must be the consumer atest root so target-config extensions such as
    # ae_application_lifecycle_adapter are importable without PYTHONPATH.
    return subprocess.run(
        [sys.executable, "-m", "atestframework.cli", *args],
        cwd=str(ATEST_ROOT),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def verify_framework_pin() -> tuple[bool, dict[str, Any]]:
    """Verify a non-editable VCS install of the exact merged framework revision."""
    detail: dict[str, Any] = {"expected_commit": PINNED_FRAMEWORK_COMMIT}
    try:
        import atestframework

        dist = importlib.metadata.distribution("atestframework")
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
    except Exception as exc:  # noqa: BLE001
        detail["error"] = f"{type(exc).__name__}: {exc}"
        return False, detail
    module = Path(atestframework.__file__).resolve()
    vcs = direct.get("vcs_info") or {}
    detail.update(
        module=str(module),
        version=dist.version,
        direct_url=direct,
        installed_commit=vcs.get("commit_id"),
    )
    installed = any(part.lower() in {"site-packages", "dist-packages"} for part in module.parts)
    ok = (
        installed
        and not (direct.get("dir_info") or {}).get("editable")
        and direct.get("url", "").startswith(PINNED_FRAMEWORK_REPOSITORY)
        and vcs.get("vcs") == "git"
        and vcs.get("commit_id") == PINNED_FRAMEWORK_COMMIT
    )
    return ok, detail


def verify_amigent_source(path: Path) -> tuple[bool, dict[str, Any]]:
    path = path.resolve()
    expected = path / "amigent" / "__init__.py"
    detail: dict[str, Any] = {"source": str(path)}
    if not expected.is_file():
        return False, {**detail, "error": "amigent/__init__.py missing"}
    old_path = list(sys.path)
    previous = sys.modules.pop("amigent", None)
    try:
        sys.path.insert(0, str(path))
        module = importlib.import_module("amigent")
        detail["module"] = str(Path(module.__file__).resolve())
        ok = Path(module.__file__).resolve() == expected
    except Exception as exc:  # noqa: BLE001
        detail["error"] = f"{type(exc).__name__}: {exc}"
        ok = False
    finally:
        sys.path[:] = old_path
        sys.modules.pop("amigent", None)
        if previous is not None:
            sys.modules["amigent"] = previous
    return ok, detail


def binary_identity(
    server: Path,
    launcher: Path,
    expected_server_sha256: str,
    expected_launcher_sha256: str,
) -> tuple[bool, dict[str, Any]]:
    detail = {
        "server": str(server.resolve()),
        "launcher": str(launcher.resolve()),
        "expected_server_sha256": expected_server_sha256.lower(),
        "expected_launcher_sha256": expected_launcher_sha256.lower(),
    }
    if not server.is_file() or not launcher.is_file():
        return False, {**detail, "error": "server or launcher binary missing"}
    detail["actual_server_sha256"] = _sha256(server)
    detail["actual_launcher_sha256"] = _sha256(launcher)
    ok = (
        detail["actual_server_sha256"] == expected_server_sha256.lower()
        and detail["actual_launcher_sha256"] == expected_launcher_sha256.lower()
    )
    return ok, detail


def _target_config(
    path: Path,
    *,
    adapter: str,
    target: str,
    amigent: Path,
    server: Path | None = None,
    launcher: Path | None = None,
    server_sha256: str | None = None,
    launcher_sha256: str | None = None,
    qualified_admission: Path | None = None,
) -> dict[str, Any]:
    options: dict[str, Any] = {"amigent_src": str(amigent.resolve())}
    extensions: list[str] = []
    if adapter == ADAPTER:
        extensions = ["ae_application_lifecycle_adapter"]
        options.update(
            server_binary_path=str(server.resolve()),
            launcher_binary_path=str(launcher.resolve()),
            expected_server_sha256=server_sha256,
            expected_launcher_sha256=launcher_sha256,
        )
        if qualified_admission is not None:
            options["qualified_environment_admission_path"] = str(
                qualified_admission.resolve()
            )
    config = {
        "adapter": adapter,
        "target_id": (
            "apolloexplorer-qualified-application"
            if adapter == ADAPTER
            else "apolloexplorer-environment-qualification"
        ),
        "registered_target": target,
        "extensions": extensions,
        "adapter_options": options,
    }
    write_once_json(path, config)
    return config


def _session_gate_refusal(proc: subprocess.CompletedProcess[str]) -> bool:
    body = _json(proc.stdout)
    messages = " ".join(str(item) for item in body.get("messages") or ())
    return (
        proc.returncode != 0
        and body.get("functional") == "NOT_EXECUTED"
        and body.get("infrastructure") == "PREREQUISITE_BLOCKED"
        and "managed session verification failed" in messages
    )


def _check_imports() -> tuple[bool, dict[str, str]]:
    detail: dict[str, str] = {}
    ok = True
    for name in REQUIRED_IMPORTS:
        try:
            module = importlib.import_module(name)
            detail[name] = str(getattr(module, "__file__", ""))
        except Exception as exc:  # noqa: BLE001
            ok = False
            detail[name] = f"{type(exc).__name__}: {exc}"
    return ok, detail


def run_preflight(args: argparse.Namespace) -> dict[str, Any]:
    """Host-only preflight. A missing target is reported without launching."""
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: Any) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    framework_ok, framework = verify_framework_pin()
    check("framework_pin_non_editable", framework_ok, framework)
    imports_ok, imports = _check_imports()
    check("required_imports", imports_ok, imports)
    amigent_ok, amigent = verify_amigent_source(Path(args.amigent))
    check("amigent_source", amigent_ok, amigent)
    identity_ok, identity = binary_identity(
        Path(args.server),
        Path(args.launcher),
        args.expected_server_sha256,
        args.expected_launcher_sha256,
    )
    check("binary_identity_arguments", identity_ok, identity)
    check(
        "ae_network_isolation",
        not _port_open(AE_PORT),
        {"listen_port": AE_PORT, "open": _port_open(AE_PORT)},
    )
    selected: dict[str, Any] = {}
    registration_ok = False
    scope_ok = False
    outside_ok = False
    endpoint_ok = False
    if args.target:
        try:
            from atestframework.admit.disposable_registry import DisposableTargetRegistry
            from atestframework.admit.registered_binding import enforce_objective_grant_scope
            from atestframework.model.load import load_test_file
            from atestframework.session import _platform

            registry = DisposableTargetRegistry()
            reg = registry.load(args.target)
            grant = reg.find_objective_grant(OBJECTIVE_ID)
            selected = {
                "machine_id": reg.machine_id,
                "endpoint_host": reg.endpoint_host,
                "endpoint_port": reg.endpoint_port,
                "permitted_adapters": list(reg.permitted_adapters),
                "objective_id": grant.objective_id,
            }
            registration_ok = set(("disposable_lifecycle", ADAPTER)).issubset(
                reg.permitted_adapters
            )
            enforce_objective_grant_scope(
                reg,
                grant,
                load_test_file(QUALIFICATION_SPEC),
                adapter_name="disposable_lifecycle",
            )
            enforce_objective_grant_scope(
                reg,
                grant,
                load_test_file(APPLICATION_SPEC),
                adapter_name=ADAPTER,
            )
            scope_ok = True
            view = _platform.listener_view(reg.endpoint_port)
            endpoint_ok = view.complete and view.listener_count == 0
            probe_dir = Path(args.out).resolve().parent
            probe_dir.mkdir(parents=True, exist_ok=True)
            probe_cfg = probe_dir / f".{Path(args.out).name}.outside-session.json"
            _target_config(
                probe_cfg,
                adapter=ADAPTER,
                target=args.target,
                amigent=Path(args.amigent),
                server=Path(args.server),
                launcher=Path(args.launcher),
                server_sha256=args.expected_server_sha256,
                launcher_sha256=args.expected_launcher_sha256,
            )
            env = _consumer_env()
            from atestframework.admit.disposable_registry import ACTIVE_OBJECTIVE_ENV

            env[ACTIVE_OBJECTIVE_ENV] = OBJECTIVE_ID
            outside_ok = _session_gate_refusal(
                _run_atest(
                    ["run", str(APPLICATION_SPEC), "--target-config", str(probe_cfg)],
                    env=env,
                )
            )
            probe_cfg.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            selected["error"] = f"{type(exc).__name__}: {exc}"
    else:
        selected = {
            "status": "pending fresh registered target",
            "required_objective": OBJECTIVE_ID,
            "required_adapters": ["disposable_lifecycle", ADAPTER],
        }
    check("registered_target_adapter_allowlist", registration_ok, selected)
    check("objective_scope", scope_ok, selected)
    check("outside_session_refusal", outside_ok, selected)
    check("registered_endpoint_isolation", endpoint_ok, selected)
    host_checks = {
        "framework_pin_non_editable",
        "required_imports",
        "amigent_source",
        "binary_identity_arguments",
        "ae_network_isolation",
    }
    host_ready = all(
        row["passed"] for row in checks if row["check"] in host_checks
    )
    live_ready = host_ready and all(row["passed"] for row in checks)
    report = {
        "schema": "apolloexplorer.qualified_lifecycle_preflight.v1",
        "objective_id": OBJECTIVE_ID,
        "framework_commit": PINNED_FRAMEWORK_COMMIT,
        "target": args.target,
        "selected_target": selected,
        "checks": checks,
        "host_ready": host_ready,
        "live_launch_ready": live_ready,
        "emulator_launched": False,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    return report


def _protected_digests(registry: Any, machine_ids: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for machine_id in machine_ids:
        path = registry.root / "targets" / f"{machine_id}.json"
        out[machine_id] = _sha256(path) if path.is_file() else ""
    return out


def _cmd_inner(args: argparse.Namespace) -> int:
    from atestframework.adapt.application_ready_baseline import (
        build_qualification_evidence_record,
        build_qualified_environment_admission,
    )
    from atestframework.admit.disposable_registry import (
        DisposableTargetRegistry,
        inspect_registered_disposition,
        verify_live_session_target_admission,
    )
    from atestframework.qualification_profile import (
        PROFILE_ID,
        PROFILE_OPERATING_SYSTEM,
        PROFILE_ROUTE_ID,
    )

    inv = Path(args.invocation_dir)
    registry = DisposableTargetRegistry()
    reg = registry.load(args.target)
    receipt = verify_live_session_target_admission(
        registry,
        machine_id=args.target,
        objective_id=OBJECTIVE_ID,
        adapter_name="disposable_lifecycle",
        allow_active_self_lock=True,
    )
    disposition = Path(reg.authoritative_disposition_dir)
    q_cfg = inv / "qualification-target.json"
    _target_config(
        q_cfg,
        adapter="disposable_lifecycle",
        target=args.target,
        amigent=Path(args.amigent),
    )
    q_proc = _run_atest(
        ["run", str(QUALIFICATION_SPEC), "--target-config", str(q_cfg)],
        env=_consumer_env(),
    )
    q_result = _json(q_proc.stdout)
    q_run_id = str(q_result.get("run_id") or "")
    profile, cold_provenance, q_problems = (
        acceptance.verify_qualification_handoff(
            disposition,
            q_run_id,
            machine_id=reg.machine_id,
            session_id=receipt.session_id,
            objective_id=OBJECTIVE_ID,
        )
        if q_run_id
        else (None, None, ["qualification run_id missing"])
    )
    after_q_admit_ok, after_q_admit_reason, after_q_disp = (
        inspect_registered_disposition(
            reg, registry_root=registry.root, allow_active_self_lock=True
        )
    )
    after_q_rec_ok, after_q_rec_reason, after_q_rec_disp, after_q_rec = (
        verify_registered_disposition_record(
            reg, registry_root=registry.root
        )
    )
    accepted = bool(
        q_proc.returncode == 0
        and profile
        and profile.get("verdict") == "ACCEPT"
        and cold_provenance
        and not q_problems
        and after_q_admit_ok
        and after_q_disp.value == "CLEAN"
        and after_q_rec_ok
        and after_q_rec_disp.value == "CLEAN"
    )
    report: dict[str, Any] = {
        "qualification": {
            "exit_code": q_proc.returncode,
            "stderr": q_proc.stderr.strip(),
            "result": q_result,
            "profile": profile,
            "evidence_problems": q_problems,
            "disposition_after": after_q_rec_disp.value,
            "disposition_reason": after_q_admit_reason,
            "disposition_record_reason": after_q_rec_reason,
            "disposition_verified": after_q_rec_ok,
            "contact_admitted": after_q_admit_ok,
            "disposition_record": after_q_rec,
            "accepted": accepted,
            "application_contacted_when_blocked": False,
        }
    }
    if accepted:
        assert profile is not None and cold_provenance is not None
        evidence = build_qualification_evidence_record(
            evidence_id=f"{q_run_id}:qualification",
            profile_id=PROFILE_ID,
            initialisation=profile["initialisation"],
            qualification=profile["qualification"],
            framework_resources=profile["framework_resources"],
            run_id=q_run_id,
            objective_id=OBJECTIVE_ID,
            target_id=reg.machine_id,
            operating_system=PROFILE_OPERATING_SYSTEM,
            route_id=PROFILE_ROUTE_ID,
            boot_id=receipt.session_id,
            session_id=receipt.session_id,
        )
        admission = build_qualified_environment_admission(
            qualification_evidence=evidence,
            cold_baseline=profile["cold_start_comparison"]["cold"],
            cold_baseline_provenance=cold_provenance,
            profile_id=PROFILE_ID,
        )
        admission_path = inv / "qualified-environment-admission.json"
        write_once_json(admission_path, admission)
        app_cfg = inv / "application-target.json"
        _target_config(
            app_cfg,
            adapter=ADAPTER,
            target=args.target,
            amigent=Path(args.amigent),
            server=Path(args.server),
            launcher=Path(args.launcher),
            server_sha256=args.expected_server_sha256,
            launcher_sha256=args.expected_launcher_sha256,
            qualified_admission=admission_path,
        )
        app_proc = _run_atest(
            ["run", str(APPLICATION_SPEC), "--target-config", str(app_cfg)],
            env=_consumer_env(),
        )
        app_result = _json(app_proc.stdout)
        app_run_id = str(app_result.get("run_id") or "")
        facts, app_problems = (
            acceptance.inspect_application_evidence(
                disposition,
                app_run_id,
                machine_id=reg.machine_id,
                session_id=receipt.session_id,
                objective_id=OBJECTIVE_ID,
                expected_qualification_run_id=q_run_id,
                expected_qualification_profile=profile,
            )
            if app_run_id
            else ({}, ["application run_id missing"])
        )
        admit_ok, admit_reason, admit_disp = inspect_registered_disposition(
            reg, registry_root=registry.root, allow_active_self_lock=True
        )
        rec_ok, rec_reason, disposition_after, rec_detail = (
            verify_registered_disposition_record(
                reg,
                registry_root=registry.root,
                expected_run_id=app_run_id or None,
            )
        )
        report["application"] = {
            "exit_code": app_proc.returncode,
            "stderr": app_proc.stderr.strip(),
            "result": app_result,
            "evidence": facts,
            "evidence_problems": app_problems,
            "disposition_after": disposition_after.value,
            "disposition_reason": admit_reason,
            "disposition_record_reason": rec_reason,
            "disposition_verified": rec_ok,
            "contact_admitted": admit_ok,
            "contact_admission_disposition": admit_disp.value,
            "disposition_record": rec_detail,
        }
    write_once_json(inv / "inner-session-report.json", report)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    preflight = _json(Path(args.preflight).read_text(encoding="utf-8"))
    if not (
        preflight.get("schema") == "apolloexplorer.qualified_lifecycle_preflight.v1"
        and preflight.get("objective_id") == OBJECTIVE_ID
        and preflight.get("framework_commit") == PINNED_FRAMEWORK_COMMIT
        and preflight.get("target") == args.target
        and preflight.get("live_launch_ready") is True
    ):
        raise SystemExit("preflight does not authorise this live invocation")
    registry_import = importlib.import_module(
        "atestframework.admit.disposable_registry"
    )
    registry = registry_import.DisposableTargetRegistry()
    reg = registry.load(args.target)
    summary_path = Path(args.summary)
    if summary_path.exists():
        raise SystemExit(f"refusing to overwrite {summary_path}")
    inv = summary_path.resolve().parent / "invocations" / uuid.uuid4().hex
    inv.mkdir(parents=True, exist_ok=False)
    protected_before = _protected_digests(registry, args.protected)
    envelope_path = inv / "session-envelope.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "atestframework.session.cli",
            "run",
            "--target",
            args.target,
            "--objective",
            OBJECTIVE_ID,
            "--max-duration",
            str(MAX_SESSION_SECONDS),
            "--summary-out",
            str(envelope_path),
            "--",
            sys.executable,
            str(Path(__file__).resolve()),
            "_inner",
            "--target",
            args.target,
            "--amigent",
            str(Path(args.amigent).resolve()),
            "--server",
            str(Path(args.server).resolve()),
            "--launcher",
            str(Path(args.launcher).resolve()),
            "--expected-server-sha256",
            args.expected_server_sha256,
            "--expected-launcher-sha256",
            args.expected_launcher_sha256,
            "--invocation-dir",
            str(inv),
        ],
        cwd=str(ATEST_ROOT),
        env=_consumer_env(),
        text=True,
        capture_output=True,
        check=False,
    )
    envelope = (
        _json(envelope_path.read_text(encoding="utf-8"))
        if envelope_path.is_file()
        else _json(proc.stdout)
    )
    inner = _read_inner(inv / "inner-session-report.json")
    teardown = envelope.get("teardown") or {}
    from atestframework.session import _platform

    view = _platform.listener_view(reg.endpoint_port)
    endpoint_free = (
        view.complete
        and view.listener_count == 0
        and not _platform.endpoint_accepting(reg.endpoint_host, reg.endpoint_port)
    )
    summary = {
        "schema": "apolloexplorer.qualified_lifecycle_invocation.v1",
        "objective_id": OBJECTIVE_ID,
        "framework_commit": PINNED_FRAMEWORK_COMMIT,
        "registered_target": reg.machine_id,
        "cold_start_result_remains_independent": True,
        "historical_run_289d6efd_reclassified": False,
        "boot_shell_closed_before_cold_baseline": False,
        "managed_session": {
            "session_id": envelope.get("session_id"),
            "status": envelope.get("status"),
            "teardown": teardown,
            "endpoint_free": endpoint_free,
            "teardown_verified": bool(teardown.get("verified")) and endpoint_free,
        },
        **inner,
        "protected_records_before": protected_before,
        "protected_records_after": _protected_digests(registry, args.protected),
        "invocation_dir": inv.name,
    }
    summary["protected_records_unchanged"] = (
        summary["protected_records_before"] == summary["protected_records_after"]
    )
    summary["acceptance"] = acceptance.assess(summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with summary_path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"summary": str(summary_path), **summary["acceptance"]}, indent=2))
    return int(summary["acceptance"]["exit_code"])


def _read_inner(path: Path) -> dict[str, Any]:
    try:
        return _json(path.read_text(encoding="utf-8"))
    except OSError:
        return {}


def main(argv: list[str] | None = None) -> int:
    values = list(sys.argv[1:] if argv is None else argv)
    if values and values[0] == "_inner":
        parser = argparse.ArgumentParser()
        parser.add_argument("_mode")
        parser.add_argument("--target", required=True)
        parser.add_argument("--amigent", required=True)
        parser.add_argument("--server", required=True)
        parser.add_argument("--launcher", required=True)
        parser.add_argument("--expected-server-sha256", required=True)
        parser.add_argument("--expected-launcher-sha256", required=True)
        parser.add_argument("--invocation-dir", required=True)
        return _cmd_inner(parser.parse_args(values))
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("preflight")
    pre.add_argument("--target")
    pre.add_argument("--amigent", required=True)
    pre.add_argument("--server", default=str(DEFAULT_SERVER))
    pre.add_argument("--launcher", default=str(DEFAULT_LAUNCHER))
    pre.add_argument("--expected-server-sha256", default=DEFAULT_SERVER_SHA256)
    pre.add_argument("--expected-launcher-sha256", default=DEFAULT_LAUNCHER_SHA256)
    pre.add_argument("--out", required=True)
    run = sub.add_parser("run")
    run.add_argument("--target", required=True)
    run.add_argument("--preflight", required=True)
    run.add_argument("--amigent", required=True)
    run.add_argument("--server", default=str(DEFAULT_SERVER))
    run.add_argument("--launcher", default=str(DEFAULT_LAUNCHER))
    run.add_argument("--expected-server-sha256", default=DEFAULT_SERVER_SHA256)
    run.add_argument("--expected-launcher-sha256", default=DEFAULT_LAUNCHER_SHA256)
    run.add_argument("--summary", required=True)
    run.add_argument("--protected", action="append", default=[])
    args = parser.parse_args(values)
    if args.command == "preflight":
        report = run_preflight(args)
        print(json.dumps(report, indent=2))
        return 0 if report["host_ready"] else 1
    return _cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
