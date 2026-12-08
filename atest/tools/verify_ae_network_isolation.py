#!/usr/bin/env python3
"""Host-side network containment contract for AE disposable WinUAE launches.

WinUAE ``bsdsocket_emu`` shares the host Winsock stack. A guest bind to
INADDR_ANY is therefore visible on non-loopback host interfaces unless the
host enforces a process-scoped boundary. This tool does **not** assume
bsdsocket is loopback-only.

It establishes and verifies Windows Firewall rules bound to the actual
WinUAE executable that:

* allow loopback TCP for the AE application port and AmiGent endpoint ports
* block other inbound TCP for that executable
* block outbound TCP/UDP from that executable except to loopback

No WinUAE process is launched. No probes are sent to external hosts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import write_once_json  # noqa: E402

RULE_PREFIX = "ATEST-AE-CONTAIN"
TCP_APP_PORT = 30302
UDP_DISCOVERY_PORT = 30301
REQUIRED_UAE = {
    "bsdsocket_emu": "true",
    "sana2": "false",
    "uaeserial": "false",
    "scsi": "false",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_uae(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _powershell(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def _rule_names(tag: str) -> dict[str, str]:
    return {
        "allow_loopback_in": f"{RULE_PREFIX}-{tag}-allow-loopback-in",
        "block_inbound": f"{RULE_PREFIX}-{tag}-block-inbound",
        "allow_loopback_out": f"{RULE_PREFIX}-{tag}-allow-loopback-out",
        "block_outbound": f"{RULE_PREFIX}-{tag}-block-outbound",
    }


def ensure_containment_rules(
    *,
    winuae_exe: Path,
    tag: str,
    amigent_ports: list[int],
) -> dict:
    exe = str(winuae_exe.resolve())
    names = _rule_names(tag)
    allowed_in = ",".join(str(p) for p in sorted({TCP_APP_PORT, *amigent_ports}))
    script = f"""
$ErrorActionPreference = 'Stop'
$exe = '{exe.replace("'", "''")}'
function Ensure-Rule($name, $create) {{
  $existing = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
  if ($existing) {{ Remove-NetFirewallRule -DisplayName $name }}
  Invoke-Command -ScriptBlock $create | Out-Null
  $rule = Get-NetFirewallRule -DisplayName $name
  [pscustomobject]@{{
    name = $name
    enabled = [bool]$rule.Enabled
    direction = [string]$rule.Direction
    action = [string]$rule.Action
  }} | ConvertTo-Json -Compress
}}
Ensure-Rule '{names["allow_loopback_in"]}' {{
  New-NetFirewallRule -DisplayName '{names["allow_loopback_in"]}' -Direction Inbound -Action Allow -Program $exe -Protocol TCP -LocalPort {allowed_in} -RemoteAddress 127.0.0.1 -Profile Any -Enabled True
}}
Ensure-Rule '{names["block_inbound"]}' {{
  New-NetFirewallRule -DisplayName '{names["block_inbound"]}' -Direction Inbound -Action Block -Program $exe -Protocol TCP -Profile Any -Enabled True
}}
Ensure-Rule '{names["allow_loopback_out"]}' {{
  New-NetFirewallRule -DisplayName '{names["allow_loopback_out"]}' -Direction Outbound -Action Allow -Program $exe -RemoteAddress 127.0.0.1 -Profile Any -Enabled True
}}
Ensure-Rule '{names["block_outbound"]}' {{
  New-NetFirewallRule -DisplayName '{names["block_outbound"]}' -Direction Outbound -Action Block -Program $exe -Profile Any -Enabled True
}}
"""
    proc = _powershell(script)
    rows = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            rows.append(json.loads(line))
    return {
        "created": proc.returncode == 0 and len(rows) == 4,
        "returncode": proc.returncode,
        "stderr": (proc.stderr or "").strip(),
        "rules": rows,
        "rule_names": names,
        "program": exe,
        "allowed_inbound_tcp_ports": sorted({TCP_APP_PORT, *amigent_ports}),
        "allowed_remote": "127.0.0.1",
        "blocked": ["non-loopback inbound TCP", "non-loopback outbound TCP/UDP"],
    }


def verify_containment_rules(*, winuae_exe: Path, tag: str) -> dict:
    names = _rule_names(tag)
    exe = str(winuae_exe.resolve())
    listed = ",".join(f"'{n}'" for n in names.values())
    script = f"""
$ErrorActionPreference = 'Continue'
$exe = '{exe.replace("'", "''")}'
$names = @({listed})
foreach ($name in $names) {{
  $rule = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
  if (-not $rule) {{
    [pscustomobject]@{{ name=$name; present=$false }} | ConvertTo-Json -Compress
    continue
  }}
  $app = Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule
  $addr = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule
  [pscustomobject]@{{
    name = $name
    present = $true
    enabled = [bool]$rule.Enabled
    direction = [string]$rule.Direction
    action = [string]$rule.Action
    program = [string]$app.Program
    remote_address = @($addr.RemoteAddress)
    program_matches = ([string]$app.Program).ToLower() -eq $exe.ToLower()
  }} | ConvertTo-Json -Compress
}}
"""
    proc = _powershell(script)
    rows = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            rows.append(json.loads(line))
    present = all(r.get("present") for r in rows) and len(rows) == 4
    enabled = all(r.get("enabled") for r in rows if r.get("present"))
    matched = all(r.get("program_matches") for r in rows if r.get("present"))
    return {
        "ok": present and enabled and matched and proc.returncode == 0,
        "returncode": proc.returncode,
        "stderr": (proc.stderr or "").strip(),
        "rules": rows,
        "program": exe,
    }


def offline_policy_assertions(rules: list[dict]) -> list[dict]:
    """Document expected permitted vs refused traffic without external probes."""
    by_name = {r.get("name"): r for r in rules}
    checks = []
    for name, expect_action, expect_dir in (
        ( "allow-loopback-in", "Allow", "Inbound"),
        ( "block-inbound", "Block", "Inbound"),
        ( "allow-loopback-out", "Allow", "Outbound"),
        ( "block-outbound", "Block", "Outbound"),
    ):
        match = next((r for k, r in by_name.items() if k and name in k), None)
        ok = bool(
            match
            and match.get("present")
            and match.get("enabled")
            and str(match.get("action")).endswith(expect_action)
            and expect_dir in str(match.get("direction"))
        )
        checks.append(
            {
                "traffic": name,
                "expected_action": expect_action,
                "passed": ok,
                "detail": match,
            }
        )
    checks.append(
        {
            "traffic": "external_host_probes",
            "expected_action": "not_performed",
            "passed": True,
            "detail": "no packets sent to non-loopback hosts",
        }
    )
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uae", required=True, type=Path)
    parser.add_argument("--winuae-exe", required=True, type=Path)
    parser.add_argument("--tag", default="rrc")
    parser.add_argument("--amigent-port", action="append", type=int, default=[])
    parser.add_argument("--ensure", action="store_true")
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

    uae_values = _parse_uae(args.uae)
    uae_ok = args.uae.is_file() and all(
        uae_values.get(k, "").lower() == v.lower() for k, v in REQUIRED_UAE.items()
    )
    exe_ok = args.winuae_exe.is_file()
    ensure_report = None
    if args.ensure and exe_ok:
        ensure_report = ensure_containment_rules(
            winuae_exe=args.winuae_exe,
            tag=args.tag,
            amigent_ports=args.amigent_port or [],
        )
    verify = (
        verify_containment_rules(winuae_exe=args.winuae_exe, tag=args.tag)
        if exe_ok
        else {"ok": False, "error": "winuae executable missing"}
    )
    policy = offline_policy_assertions(verify.get("rules") or [])
    isolated = bool(uae_ok and exe_ok and verify.get("ok") and all(c["passed"] for c in policy))
    report = {
        "schema": "apolloexplorer.ae_network_containment_verification.v1",
        "generated_at": _utc_now(),
        "objective_id": "APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION",
        "emulator_launched": False,
        "target_contact": False,
        "external_probes_sent": False,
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
            "tcp_application": TCP_APP_PORT,
            "udp_discovery_broadcast": UDP_DISCOVERY_PORT,
        },
        "uae_configuration": {
            "path": str(args.uae.resolve()) if args.uae.exists() else str(args.uae),
            "sha256": _sha256(args.uae) if args.uae.is_file() else None,
            "present": args.uae.is_file(),
            "ok": uae_ok,
            "values": {k: uae_values.get(k) for k in REQUIRED_UAE},
            "required": REQUIRED_UAE,
        },
        "winuae_executable": {
            "path": str(args.winuae_exe.resolve()) if exe_ok else str(args.winuae_exe),
            "sha256": _sha256(args.winuae_exe) if exe_ok else None,
            "present": exe_ok,
        },
        "ensure": ensure_report,
        "firewall_verification": verify,
        "offline_policy_assertions": policy,
        "launch_contract": {
            "require_firewall_ok_before_managed_session": True,
            "bound_executable": str(args.winuae_exe.resolve()) if exe_ok else None,
            "bound_uae_config": str(args.uae.resolve()) if args.uae.exists() else None,
        },
        "status": "contained_ready" if isolated else "blocked",
    }
    if args.out.exists():
        raise SystemExit(f"refusing to overwrite {args.out}")
    write_once_json(args.out, report)
    print(json.dumps(report, indent=2))
    return 0 if isolated else 3


if __name__ == "__main__":
    raise SystemExit(main())
