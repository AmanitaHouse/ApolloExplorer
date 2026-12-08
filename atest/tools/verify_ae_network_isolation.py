#!/usr/bin/env python3
"""Verify the process-scoped network boundary for an AE WinUAE target.

Installation and rollback are deliberately separate, explicit operator
actions in ``install_ae_winuae_containment.ps1``. This verifier never requests
elevation, launches WinUAE or sends traffic to an external host.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import write_once_json  # noqa: E402
from tools import ae_network_containment as containment  # noqa: E402


def verify_effective_containment(
    *,
    winuae_exe: Path,
    tag: str,
    amigent_ports: list[int],
) -> dict:
    return containment.verify_effective_policy(
        program=winuae_exe,
        tag=tag,
        amigent_ports=amigent_ports,
    )


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.abspath(os.fspath(left))) == os.path.normcase(
        os.path.abspath(os.fspath(right))
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--uae", required=True, type=Path)
    parser.add_argument("--winuae-exe", required=True, type=Path)
    parser.add_argument("--tag", default="rrc")
    parser.add_argument("--amigent-port", action="append", type=int, default=[])
    parser.add_argument(
        "--probe-exe",
        type=Path,
        help=(
            "Optional controlled probe executable. Its isomorphic rules must "
            "be installed under <tag>-probe."
        ),
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--claim-historical-isolation",
        action="store_true",
        help="Forbidden for Target A; retained only to refuse accidental claims.",
    )
    args = parser.parse_args(argv)
    if args.claim_historical_isolation:
        raise SystemExit(
            "refusing to claim historical Target A isolation without retained "
            "positive containment evidence"
        )

    uae_values = containment.parse_uae(args.uae)
    uae_ok = args.uae.is_file() and all(
        uae_values.get(key, "").lower() == value.lower()
        for key, value in containment.REQUIRED_UAE.items()
    )
    exe_ok = args.winuae_exe.is_file()
    registration: dict = {"target": args.target}
    registration_ok = False
    endpoint_host = ""
    endpoint_port = 0
    registered_ports: list[int] = []
    try:
        from atestframework.admit.disposable_registry import DisposableTargetRegistry

        reg = DisposableTargetRegistry().load(args.target)
        grant = reg.find_objective_grant(containment.OBJECTIVE_ID)
        endpoint_host = reg.endpoint_host
        endpoint_port = int(reg.endpoint_port)
        registered_ports = sorted(
            {int(port) for port in (args.amigent_port or [endpoint_port])}
        )
        actual_exe_sha = (
            containment.sha256_file(args.winuae_exe) if exe_ok else None
        )
        actual_config_sha = (
            containment.sha256_file(args.uae) if args.uae.is_file() else None
        )
        registration_checks = {
            "target_matches": reg.machine_id == args.target,
            "objective_active": grant.objective_id == containment.OBJECTIVE_ID,
            "emulator_kind_winuae": reg.emulator_kind == "winuae",
            "executable_path_matches": _same_path(
                reg.emulator_exe, args.winuae_exe
            ),
            "executable_sha256_matches": actual_exe_sha
            == reg.emulator_sha256.lower(),
            "config_path_matches": _same_path(reg.config_path, args.uae),
            "config_sha256_matches": actual_config_sha
            == reg.config_sha256.lower(),
            "endpoint_is_loopback": endpoint_host in {"127.0.0.1", "::1"},
            "policy_ports_are_least_privilege": registered_ports
            == [endpoint_port],
        }
        registration_ok = all(registration_checks.values())
        registration.update(
            {
                "machine_id": reg.machine_id,
                "objective_id": grant.objective_id,
                "emulator_kind": reg.emulator_kind,
                "registered_executable": {
                    "path": reg.emulator_exe,
                    "sha256": reg.emulator_sha256,
                },
                "registered_config": {
                    "path": reg.config_path,
                    "sha256": reg.config_sha256,
                },
                "endpoint": {
                    "host": endpoint_host,
                    "port": endpoint_port,
                },
                "checks": registration_checks,
                "ok": registration_ok,
            }
        )
    except Exception as exc:  # noqa: BLE001
        registration["error"] = f"{type(exc).__name__}: {exc}"
        registration["ok"] = False

    try:
        policy = containment.network_policy(args.tag, registered_ports)
    except ValueError as exc:
        policy = {
            "policy_id": containment.POLICY_ID,
            "version": containment.POLICY_VERSION,
            "tag": args.tag,
            "error": str(exc),
        }
    verify = (
        verify_effective_containment(
            winuae_exe=args.winuae_exe,
            tag=args.tag,
            amigent_ports=registered_ports,
        )
        if exe_ok and registered_ports
        else {
            "ok": False,
            "problems": [
                "registered executable or least-privilege endpoint port is missing"
            ],
        }
    )
    launch_binding = containment.build_launch_binding(
        target=args.target,
        executable=args.winuae_exe,
        config=args.uae,
        endpoint_host=endpoint_host,
        endpoint_port=endpoint_port,
        policy=policy,
    )
    probe: dict = {
        "requested": False,
        "external_hosts_contacted": False,
        "note": (
            "Use --probe-exe only after installing the same rule shape for "
            "that binary under the <tag>-probe tag."
        ),
    }
    if args.probe_exe:
        probe_verification = verify_effective_containment(
            winuae_exe=args.probe_exe,
            tag=f"{args.tag}-probe",
            amigent_ports=registered_ports,
        )
        probe = containment.exercise_probe(
            probe_exe=args.probe_exe,
            program_verification=probe_verification,
        )
    isolated = bool(
        registration_ok
        and uae_ok
        and exe_ok
        and verify.get("ok")
        and (not args.probe_exe or probe.get("ok"))
    )
    report = containment.seal_evidence({
        "schema": containment.EVIDENCE_SCHEMA,
        "generated_at": containment.utc_now(),
        "objective_id": containment.OBJECTIVE_ID,
        "registered_target": args.target,
        "emulator_launched": False,
        "target_contact": False,
        "external_hosts_contacted": False,
        "bsdsocket_model": (
            "WinUAE bsdsocket.library emulation shares the host Winsock stack; "
            "guest INADDR_ANY binds are host-visible on non-loopback interfaces "
            "unless a host process-scoped boundary is enforced."
        ),
        "historical_target_a_isolation_claimed": False,
        "historical_target_a_isolation_note": (
            "Target A preflight recorded UAE flags and free ports only; it did "
            "not establish positively enforced host containment. That run must "
            "not be retrospectively described as network-isolated."
        ),
        "application_ports": {
            "tcp_application": containment.TCP_APP_PORT,
            "udp_discovery_broadcast": containment.UDP_DISCOVERY_PORT,
        },
        "registration_verification": registration,
        "uae_configuration": {
            "path": str(args.uae.resolve()) if args.uae.exists() else str(args.uae),
            "sha256": (
                containment.sha256_file(args.uae) if args.uae.is_file() else None
            ),
            "present": args.uae.is_file(),
            "ok": uae_ok,
            "values": {
                key: uae_values.get(key) for key in containment.REQUIRED_UAE
            },
            "required": containment.REQUIRED_UAE,
        },
        "winuae_executable": {
            "path": str(args.winuae_exe.resolve()) if exe_ok else str(args.winuae_exe),
            "sha256": (
                containment.sha256_file(args.winuae_exe) if exe_ok else None
            ),
            "present": exe_ok,
        },
        "network_policy": policy,
        "firewall_verification": verify,
        "controlled_probe": probe,
        "launch_binding": launch_binding,
        "status": "contained_ready" if isolated else "blocked",
    })
    if args.out.exists():
        raise SystemExit(f"refusing to overwrite {args.out}")
    write_once_json(args.out, report)
    print(json.dumps(report, indent=2))
    return 0 if isolated else 3


if __name__ == "__main__":
    raise SystemExit(main())
