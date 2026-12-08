#!/usr/bin/env python3
"""Pure and host-side helpers for the ApolloExplorer WinUAE firewall contract."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

RULE_PREFIX = "ATEST-AE-CONTAIN"
POLICY_ID = "apolloexplorer.winuae.process_containment"
POLICY_VERSION = 3
EVIDENCE_SCHEMA = "apolloexplorer.ae_network_containment_verification.v3"
OBJECTIVE_ID = "APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION"
TCP_APP_PORT = 30302
UDP_DISCOVERY_PORT = 30301
# New-NetFirewallRule on current Windows rejects IPv6 loopback (::1) as a
# RemoteAddress/LocalAddress for Allow rules. Local AE/AmiGent traffic is
# IPv4 127.0.0.1; IPv6 for the registered executable is refused entirely by
# the non-loopback block ranges below (full IPv6 span).
LOOPBACK_ADDRESSES = ("127.0.0.1",)
# IPv4 omits 127.0.0.0/8. IPv6 covers the full address space including :: and
# ::1 (expressed as ::-ffff:…; the shorter "::-::" form is rejected). Never
# use RemoteAddress Any on Block rules: that defeats IPv4 loopback Allows.
NON_LOOPBACK_ADDRESSES = (
    "0.0.0.0-126.255.255.255",
    "128.0.0.0-255.255.255.255",
    "::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
)
REQUIRED_UAE = {
    "bsdsocket_emu": "true",
    "sana2": "false",
    "uaeserial": "false",
    "scsi": "false",
}


@dataclass(frozen=True)
class RuleSpec:
    """One exact process-scoped firewall rule."""

    name: str
    direction: str
    action: str
    protocol: str
    local_ports: tuple[str, ...]
    remote_ports: tuple[str, ...]
    remote_addresses: tuple[str, ...]
    profiles: tuple[str, ...] = ("Any",)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_digest(value: Any) -> str:
    body = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    return hashlib.sha256(body).hexdigest()


def parse_uae(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def validate_tag(tag: str) -> str:
    if not tag or len(tag) > 41:
        raise ValueError("containment tag must contain 1..41 characters")
    if not tag[0].isalnum() or any(
        not (ch.isalnum() or ch in "._-") for ch in tag
    ):
        raise ValueError(
            "containment tag must start with an alphanumeric character and "
            "contain only alphanumerics, dot, underscore or hyphen"
        )
    return tag


def expected_rule_specs(tag: str, amigent_ports: Iterable[int]) -> tuple[RuleSpec, ...]:
    """Return the single authoritative rule design used by installer and verifier."""
    validate_tag(tag)
    endpoints = sorted({int(port) for port in amigent_ports})
    if not endpoints or any(port < 1024 or port > 65535 for port in endpoints):
        raise ValueError("at least one unprivileged AmiGent endpoint port is required")
    inbound_tcp = tuple(str(port) for port in sorted({TCP_APP_PORT, *endpoints}))
    prefix = f"{RULE_PREFIX}-{tag}"
    any_port = ("Any",)
    return (
        RuleSpec(
            name=f"{prefix}-allow-loopback-tcp-in",
            direction="Inbound",
            action="Allow",
            protocol="TCP",
            local_ports=inbound_tcp,
            remote_ports=any_port,
            remote_addresses=LOOPBACK_ADDRESSES,
        ),
        RuleSpec(
            name=f"{prefix}-allow-loopback-discovery-udp-in",
            direction="Inbound",
            action="Allow",
            protocol="UDP",
            local_ports=(str(UDP_DISCOVERY_PORT),),
            remote_ports=any_port,
            remote_addresses=LOOPBACK_ADDRESSES,
        ),
        RuleSpec(
            name=f"{prefix}-allow-loopback-tcp-out",
            direction="Outbound",
            action="Allow",
            protocol="TCP",
            local_ports=any_port,
            remote_ports=any_port,
            remote_addresses=LOOPBACK_ADDRESSES,
        ),
        RuleSpec(
            name=f"{prefix}-allow-loopback-udp-out",
            direction="Outbound",
            action="Allow",
            protocol="UDP",
            local_ports=any_port,
            remote_ports=any_port,
            remote_addresses=LOOPBACK_ADDRESSES,
        ),
        RuleSpec(
            name=f"{prefix}-block-nonloopback-in",
            direction="Inbound",
            action="Block",
            protocol="Any",
            local_ports=any_port,
            remote_ports=any_port,
            remote_addresses=NON_LOOPBACK_ADDRESSES,
        ),
        RuleSpec(
            name=f"{prefix}-block-nonloopback-out",
            direction="Outbound",
            action="Block",
            protocol="Any",
            local_ports=any_port,
            remote_ports=any_port,
            remote_addresses=NON_LOOPBACK_ADDRESSES,
        ),
    )


def network_policy(tag: str, amigent_ports: Iterable[int]) -> dict[str, Any]:
    specs = expected_rule_specs(tag, amigent_ports)
    policy = {
        "policy_id": POLICY_ID,
        "version": POLICY_VERSION,
        "tag": validate_tag(tag),
        "loopback_addresses": list(LOOPBACK_ADDRESSES),
        "non_loopback_addresses": list(NON_LOOPBACK_ADDRESSES),
        "tcp_application_port": TCP_APP_PORT,
        "udp_discovery_port": UDP_DISCOVERY_PORT,
        "amigent_endpoint_ports": sorted({int(port) for port in amigent_ports}),
        "rules": [asdict(spec) for spec in specs],
        "requirements": {
            "active_profiles_enabled": True,
            "rules_read_from": "ActiveStore",
            "conflicting_loopback_blocks_forbidden": True,
            "external_probe_hosts_forbidden": True,
        },
    }
    return {**policy, "sha256": json_digest(policy)}


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _powershell(script: str) -> subprocess.CompletedProcess[str]:
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        script,
    ]
    try:
        return subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            command,
            124,
            exc.stdout or "",
            "effective-policy query timed out",
        )
    except OSError as exc:
        return subprocess.CompletedProcess(command, 127, "", str(exc))


def _decode_last_json(stdout: str) -> dict[str, Any]:
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return {}


def _effective_policy_script(program: Path, specs: tuple[RuleSpec, ...]) -> str:
    names = ",".join(_ps_quote(spec.name) for spec in specs)
    exe = _ps_quote(str(program.resolve()))
    return f"""
$ErrorActionPreference = 'Stop'
$exe = {exe}
$names = @({names})
$rows = @()
foreach ($name in $names) {{
  $found = @(Get-NetFirewallRule -PolicyStore ActiveStore -DisplayName $name `
      -ErrorAction SilentlyContinue)
  if ($found.Count -ne 1) {{
    $rows += [pscustomobject]@{{
      name = $name; present = ($found.Count -gt 0); unique = ($found.Count -eq 1)
      active_store_count = $found.Count
    }}
    continue
  }}
  $rule = $found[0]
  $app = Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule
  $addr = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule
  $port = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule
  $service = Get-NetFirewallServiceFilter -AssociatedNetFirewallRule $rule
  $rows += [pscustomobject]@{{
    name = $name
    present = $true
    unique = $true
    active_store_count = 1
    enabled = [string]$rule.Enabled
    direction = [string]$rule.Direction
    action = [string]$rule.Action
    profile = [string]$rule.Profile
    primary_status = [string]$rule.PrimaryStatus
    enforcement_status = [string]$rule.EnforcementStatus
    policy_store_source_type = [string]$rule.PolicyStoreSourceType
    policy_store_source = [string]$rule.PolicyStoreSource
    program = [string]$app.Program
    program_matches = ([string]$app.Program).ToLowerInvariant() -eq $exe.ToLowerInvariant()
    service = [string]$service.Service
    protocol = [string]$port.Protocol
    local_port = @($port.LocalPort)
    remote_port = @($port.RemotePort)
    local_address = @($addr.LocalAddress)
    remote_address = @($addr.RemoteAddress)
  }}
}}

$activeProfiles = @()
$connectionProfiles = @()
try {{
  $connectionProfiles = @(Get-NetConnectionProfile -ErrorAction Stop)
  foreach ($connection in $connectionProfiles) {{
    $connected = (
      [string]$connection.IPv4Connectivity -ne 'Disconnected' -or
      [string]$connection.IPv6Connectivity -ne 'Disconnected'
    )
    if (-not $connected) {{ continue }}
    switch ([string]$connection.NetworkCategory) {{
      'DomainAuthenticated' {{ $activeProfiles += 'Domain' }}
      'Private' {{ $activeProfiles += 'Private' }}
      'Public' {{ $activeProfiles += 'Public' }}
      default {{ $activeProfiles += 'Public' }}
    }}
  }}
  $activeProfiles = @($activeProfiles | Sort-Object -Unique)
}} catch {{
  $connectionProfileError = $_.Exception.Message
}}

$firewallProfiles = @(
  Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {{
    [pscustomobject]@{{
      name = [string]$_.Name
      enabled = [string]$_.Enabled
      default_inbound_action = [string]$_.DefaultInboundAction
      default_outbound_action = [string]$_.DefaultOutboundAction
      allow_inbound_rules = [string]$_.AllowInboundRules
      allow_local_firewall_rules = [string]$_.AllowLocalFirewallRules
    }}
  }}
)

$conflicts = @()
$blockRules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True `
    -Action Block -ErrorAction Stop)
foreach ($rule in $blockRules) {{
  $app = Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule
  $program = [string]$app.Program
  if (
    $program.ToLowerInvariant() -ne $exe.ToLowerInvariant() -and
    $program -notin @('Any', '*')
  ) {{ continue }}
  $addr = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule
  $port = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule
  $service = Get-NetFirewallServiceFilter -AssociatedNetFirewallRule $rule
  $conflicts += [pscustomobject]@{{
    name = [string]$rule.DisplayName
    enabled = [string]$rule.Enabled
    direction = [string]$rule.Direction
    action = [string]$rule.Action
    profile = [string]$rule.Profile
    policy_store_source_type = [string]$rule.PolicyStoreSourceType
    policy_store_source = [string]$rule.PolicyStoreSource
    program = $program
    service = [string]$service.Service
    protocol = [string]$port.Protocol
    local_port = @($port.LocalPort)
    remote_port = @($port.RemotePort)
    remote_address = @($addr.RemoteAddress)
  }}
}}

$serviceState = Get-Service -Name mpssvc -ErrorAction Stop
[pscustomobject]@{{
  rules = $rows
  active_profiles = $activeProfiles
  connection_profiles = @($connectionProfiles | ForEach-Object {{
    [pscustomobject]@{{
      interface_alias = [string]$_.InterfaceAlias
      network_category = [string]$_.NetworkCategory
      ipv4_connectivity = [string]$_.IPv4Connectivity
      ipv6_connectivity = [string]$_.IPv6Connectivity
    }}
  }})
  connection_profile_error = $connectionProfileError
  firewall_profiles = $firewallProfiles
  firewall_service = [string]$serviceState.Status
  candidate_block_policies = $conflicts
}} | ConvertTo-Json -Depth 10 -Compress
"""


def _items(value: Any) -> list[str]:
    if value is None:
        return []
    raw = value if isinstance(value, list) else [value]
    result: list[str] = []
    for item in raw:
        for part in str(item).split(","):
            text = part.strip()
            if text:
                result.append(text)
    return result


def _enum(value: Any) -> str:
    text = str(value or "").strip()
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    return text.casefold()


def _protocol(value: Any) -> str:
    text = _enum(value)
    return {
        "6": "tcp",
        "17": "udp",
        "256": "any",
        "all": "any",
    }.get(text, text)


def _normalise_ip_token(token: str) -> str:
    text = token.strip()
    if text.casefold() in {"any", "*"}:
        return "any"
    if "-" in text:
        first, last = text.split("-", 1)
        try:
            return f"{ipaddress.ip_address(first)}-{ipaddress.ip_address(last)}"
        except ValueError:
            return text.casefold()
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return text.casefold()


def _address_set(value: Any) -> set[str]:
    return {_normalise_ip_token(item) for item in _items(value)}


def _port_set(value: Any) -> set[str]:
    result = {item.casefold() for item in _items(value)}
    if result & {"*", "all"}:
        result.difference_update({"*", "all"})
        result.add("any")
    return result


def _same_path(left: str | Path, right: str | Path) -> bool:
    try:
        a = os.path.normcase(os.path.abspath(os.fspath(left)))
        b = os.path.normcase(os.path.abspath(os.fspath(right)))
    except (OSError, TypeError, ValueError):
        return False
    return a == b


def _shape_problems(
    row: dict[str, Any],
    spec: RuleSpec,
    *,
    program: Path,
) -> list[str]:
    problems: list[str] = []
    if not row.get("present"):
        return ["rule absent from ActiveStore"]
    if not row.get("unique"):
        problems.append(
            f"expected one ActiveStore rule, found {row.get('active_store_count')}"
        )
    if _enum(row.get("enabled")) not in {"true", "1"}:
        problems.append("rule is disabled")
    if _enum(row.get("direction")) != spec.direction.casefold():
        problems.append(f"direction is {row.get('direction')!r}")
    if _enum(row.get("action")) != spec.action.casefold():
        problems.append(f"action is {row.get('action')!r}")
    if _protocol(row.get("protocol")) != spec.protocol.casefold():
        problems.append(f"protocol is {row.get('protocol')!r}")
    if not _same_path(str(row.get("program") or ""), program):
        problems.append(f"program is {row.get('program')!r}")
    if _port_set(row.get("local_port")) != {
        item.casefold() for item in spec.local_ports
    }:
        problems.append(f"local ports are {row.get('local_port')!r}")
    if _port_set(row.get("remote_port")) != {
        item.casefold() for item in spec.remote_ports
    }:
        problems.append(f"remote ports are {row.get('remote_port')!r}")
    if _address_set(row.get("remote_address")) != {
        _normalise_ip_token(item) for item in spec.remote_addresses
    }:
        problems.append(f"remote addresses are {row.get('remote_address')!r}")
    profile = _enum(row.get("profile"))
    if profile not in {"any", "0"}:
        problems.append(f"profile scope is {row.get('profile')!r}, expected Any")
    primary = _enum(row.get("primary_status"))
    # WFAS marks Enabled *outbound* Allow rules Inactive when the active
    # profile's default outbound action already allows traffic. Accept
    # Inactive only for that redundant outbound-Allow case. Inbound Allow
    # and all Block rules must remain actively OK.
    if primary:
        action = _enum(row.get("action"))
        direction = _enum(row.get("direction"))
        if (
            action == "allow"
            and direction == "outbound"
            and primary in {"ok", "0", "inactive"}
        ):
            pass
        elif primary not in {"ok", "0"}:
            problems.append(f"primary status is {row.get('primary_status')!r}")
    return problems


def _range_contains(token: str, address: str) -> bool:
    try:
        wanted = ipaddress.ip_address(address)
        if "-" in token:
            first, last = token.split("-", 1)
            low = ipaddress.ip_address(first)
            high = ipaddress.ip_address(last)
            return low.version == wanted.version == high.version and low <= wanted <= high
        return ipaddress.ip_address(token) == wanted
    except ValueError:
        return token.casefold() in {"any", "*", "localsubnet"}


def _block_can_reach_loopback(row: dict[str, Any]) -> bool:
    addresses = _items(row.get("remote_address"))
    return not addresses or any(
        _range_contains(token, loopback)
        for token in addresses
        for loopback in LOOPBACK_ADDRESSES
    )


def _ports_overlap(actual: Any, required: Iterable[int]) -> bool:
    ports = _port_set(actual)
    if not ports or "any" in ports:
        return True
    for required_port in required:
        for token in ports:
            if token.isdigit() and int(token) == required_port:
                return True
            if "-" in token:
                first, last = token.split("-", 1)
                if first.isdigit() and last.isdigit():
                    if int(first) <= required_port <= int(last):
                        return True
    return False


def loopback_conflict_problems(
    candidates: Iterable[dict[str, Any]],
    *,
    program: Path,
    amigent_ports: Iterable[int],
) -> list[dict[str, Any]]:
    """Return enabled block policies that can override required loopback traffic."""
    inbound_tcp = {TCP_APP_PORT, *(int(port) for port in amigent_ports)}
    conflicts: list[dict[str, Any]] = []
    for row in candidates:
        if _enum(row.get("action")) != "block":
            continue
        candidate_program = str(row.get("program") or "")
        if candidate_program.casefold() not in {"any", "*"} and not _same_path(
            candidate_program, program
        ):
            continue
        # A service-specific global rule is not an executable-wide WinUAE rule.
        if candidate_program.casefold() in {"any", "*"} and _enum(
            row.get("service")
        ) not in {"", "any", "*"}:
            continue
        if not _block_can_reach_loopback(row):
            continue
        direction = _enum(row.get("direction"))
        protocol = _protocol(row.get("protocol"))
        reason = ""
        if direction == "outbound" and protocol in {"any", "tcp", "udp"}:
            reason = "blocks required outbound loopback traffic"
        elif direction == "inbound":
            if protocol in {"any", "tcp"} and _ports_overlap(
                row.get("local_port"), inbound_tcp
            ):
                reason = "blocks required inbound loopback TCP traffic"
            if protocol in {"any", "udp"} and _ports_overlap(
                row.get("local_port"), {UDP_DISCOVERY_PORT}
            ):
                reason = (
                    reason + "; " if reason else ""
                ) + "blocks required inbound loopback discovery UDP"
        if reason:
            conflicts.append({"reason": reason, "rule": row})
    return conflicts


def _active_profile_problems(snapshot: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    active = {str(item).casefold() for item in snapshot.get("active_profiles") or []}
    profiles = {
        str(row.get("name") or "").casefold(): row
        for row in snapshot.get("firewall_profiles") or []
        if isinstance(row, dict)
    }
    if _enum(snapshot.get("firewall_service")) != "running":
        problems.append(
            f"Windows Firewall service is {snapshot.get('firewall_service')!r}"
        )
    if snapshot.get("connection_profile_error"):
        problems.append(
            "active connection profiles could not be read: "
            f"{snapshot['connection_profile_error']}"
        )
    if not active:
        problems.append("no active Windows network profile was established")
    for name in sorted(active):
        row = profiles.get(name)
        if row is None:
            problems.append(f"active profile {name!r} has no effective profile record")
        elif _enum(row.get("enabled")) not in {"true", "1"}:
            problems.append(f"active profile {name!r} has Windows Firewall disabled")
        else:
            if _enum(row.get("allow_inbound_rules")) in {"false", "0"}:
                problems.append(
                    f"active profile {name!r} ignores inbound allow rules"
                )
            if _enum(row.get("allow_local_firewall_rules")) in {"false", "0"}:
                problems.append(
                    f"active profile {name!r} does not merge local firewall rules"
                )
    return problems


def verify_effective_policy(
    *,
    program: Path,
    tag: str,
    amigent_ports: Iterable[int],
) -> dict[str, Any]:
    """Interrogate ActiveStore and evaluate the effective process policy."""
    ports = tuple(sorted({int(port) for port in amigent_ports}))
    specs = expected_rule_specs(tag, ports)
    proc = _powershell(_effective_policy_script(program, specs))
    snapshot = _decode_last_json(proc.stdout)
    rules = {
        str(row.get("name") or ""): row
        for row in snapshot.get("rules") or []
        if isinstance(row, dict)
    }
    shape = []
    problems: list[str] = []
    for spec in specs:
        row = rules.get(spec.name, {"name": spec.name, "present": False})
        row_problems = _shape_problems(row, spec, program=program)
        shape.append(
            {
                "name": spec.name,
                "passed": not row_problems,
                "problems": row_problems,
                "effective": row,
                "expected": asdict(spec),
            }
        )
        problems.extend(f"{spec.name}: {problem}" for problem in row_problems)
    profile_problems = _active_profile_problems(snapshot)
    problems.extend(profile_problems)
    conflicts = loopback_conflict_problems(
        snapshot.get("candidate_block_policies") or [],
        program=program,
        amigent_ports=ports,
    )
    problems.extend(
        f"conflicting effective policy {item['rule'].get('name')!r}: {item['reason']}"
        for item in conflicts
    )
    if proc.returncode != 0:
        problems.append(
            f"effective-policy query failed with exit {proc.returncode}: "
            f"{(proc.stderr or '').strip()}"
        )
    if not snapshot:
        problems.append("effective-policy query returned no JSON snapshot")
    return {
        "ok": not problems,
        "program": str(program.resolve()),
        "program_sha256": sha256_file(program) if program.is_file() else None,
        "policy": network_policy(tag, ports),
        "query": {
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "").strip(),
            "policy_store": "ActiveStore",
        },
        "rule_shape_checks": shape,
        "active_profiles": snapshot.get("active_profiles") or [],
        "connection_profiles": snapshot.get("connection_profiles") or [],
        "firewall_profiles": snapshot.get("firewall_profiles") or [],
        "firewall_service": snapshot.get("firewall_service"),
        "candidate_block_policies": snapshot.get("candidate_block_policies") or [],
        "conflicts": conflicts,
        "problems": problems,
    }


def build_launch_binding(
    *,
    target: str,
    executable: Path,
    config: Path,
    endpoint_host: str,
    endpoint_port: int,
    policy: dict[str, Any],
) -> dict[str, Any]:
    return {
        "objective_id": OBJECTIVE_ID,
        "registered_target": target,
        "executable": {
            "path": str(executable.resolve()),
            "sha256": sha256_file(executable) if executable.is_file() else None,
        },
        "uae_config": {
            "path": str(config.resolve()),
            "sha256": sha256_file(config) if config.is_file() else None,
        },
        "intended_endpoint": {
            "host": endpoint_host,
            "port": int(endpoint_port),
        },
        "network_policy_sha256": policy.get("sha256"),
        "network_policy_id": policy.get("policy_id"),
        "network_policy_version": policy.get("version"),
    }


def seal_evidence(report: dict[str, Any]) -> dict[str, Any]:
    sealed = dict(report)
    sealed.pop("record_sha256", None)
    sealed["record_sha256"] = json_digest(sealed)
    return sealed


def _parse_utc(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def assess_evidence(
    evidence: dict[str, Any],
    *,
    target: str,
    executable: Path,
    config: Path,
    endpoint_host: str,
    endpoint_port: int,
    tag: str,
    max_age_seconds: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate freshness, integrity and the complete launch binding."""
    problems: list[str] = []
    if evidence.get("schema") != EVIDENCE_SCHEMA:
        problems.append("containment evidence schema is missing or unsupported")
    if evidence.get("status") != "contained_ready":
        problems.append("containment evidence status is not contained_ready")
    recorded_digest = str(evidence.get("record_sha256") or "")
    unsealed = dict(evidence)
    unsealed.pop("record_sha256", None)
    actual_digest = json_digest(unsealed)
    if not recorded_digest or recorded_digest != actual_digest:
        problems.append("containment evidence record digest is missing or mismatched")
    generated = _parse_utc(evidence.get("generated_at"))
    current = now or datetime.now(timezone.utc)
    age_seconds: float | None = None
    if generated is None:
        problems.append("containment evidence generated_at is invalid")
    else:
        age_seconds = (current - generated).total_seconds()
        if age_seconds < -30:
            problems.append("containment evidence timestamp is in the future")
        elif age_seconds > max_age_seconds:
            problems.append(
                f"containment evidence is stale ({age_seconds:.0f}s old; "
                f"maximum {max_age_seconds}s)"
            )
    policy_data = evidence.get("network_policy")
    if not isinstance(policy_data, dict):
        policy_data = {}
        problems.append("network policy is missing from containment evidence")
    ports = policy_data.get("amigent_endpoint_ports") or []
    try:
        normalised_ports = sorted({int(port) for port in ports})
    except (TypeError, ValueError):
        normalised_ports = []
    if normalised_ports != [int(endpoint_port)]:
        problems.append(
            "containment policy is not least-privilege for the registered "
            f"endpoint port {endpoint_port}"
        )
    try:
        expected_policy = network_policy(tag, normalised_ports or [endpoint_port])
    except ValueError as exc:
        expected_policy = {}
        problems.append(f"containment policy cannot be reconstructed: {exc}")
    if policy_data.get("sha256") != expected_policy.get("sha256"):
        problems.append("network policy digest is mismatched")
    expected_binding = build_launch_binding(
        target=target,
        executable=executable,
        config=config,
        endpoint_host=endpoint_host,
        endpoint_port=endpoint_port,
        policy=expected_policy,
    )
    if evidence.get("launch_binding") != expected_binding:
        problems.append(
            "containment launch binding does not match the registered target, "
            "objective, executable, config, endpoint and policy"
        )
    firewall = evidence.get("firewall_verification")
    if not isinstance(firewall, dict) or firewall.get("ok") is not True:
        problems.append("recorded effective firewall verification did not pass")
    return {
        "ok": not problems,
        "problems": problems,
        "record_sha256": recorded_digest or None,
        "actual_record_sha256": actual_digest,
        "age_seconds": age_seconds,
        "max_age_seconds": max_age_seconds,
        "expected_launch_binding": expected_binding,
    }


def local_non_loopback_ipv4() -> str | None:
    """Select a local interface address without sending a network packet."""
    proc = _powershell(
        """
@(
  Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
    Where-Object {
      $_.IPAddress -ne '127.0.0.1' -and
      $_.IPAddress -ne '0.0.0.0' -and
      $_.AddressState -ne 'Duplicate'
    } |
    Select-Object -ExpandProperty IPAddress
) | ConvertTo-Json -Compress
"""
    )
    if proc.returncode != 0:
        return None
    try:
        decoded = json.loads((proc.stdout or "").strip())
    except ValueError:
        return None
    values = decoded if isinstance(decoded, list) else [decoded]
    candidates: set[str] = set()
    for value in values:
        address = str(value)
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not parsed.is_loopback and not parsed.is_unspecified:
            candidates.add(str(parsed))
    return sorted(candidates)[0] if candidates else None


def exercise_probe(
    *,
    probe_exe: Path,
    program_verification: dict[str, Any],
) -> dict[str, Any]:
    """Exercise loopback and local non-loopback shapes without external traffic."""
    local_address = local_non_loopback_ipv4()
    report: dict[str, Any] = {
        "requested": True,
        "probe_executable": str(probe_exe.resolve()),
        "probe_sha256": sha256_file(probe_exe) if probe_exe.is_file() else None,
        "external_hosts_contacted": False,
        "local_non_loopback_address": local_address,
        "isomorphic_rule_verification": program_verification,
        "checks": [],
    }
    if not probe_exe.is_file():
        report["ok"] = False
        report["problems"] = ["controlled probe executable is missing"]
        return report
    if not program_verification.get("ok"):
        report["ok"] = False
        report["problems"] = ["isomorphic probe firewall rules did not verify"]
        return report
    if not local_address:
        report["ok"] = False
        report["problems"] = [
            "no local non-loopback IPv4 address was available for a contained probe"
        ]
        return report
    cases = (
        ("tcp_loopback_permitted", "tcp-self", "127.0.0.1", TCP_APP_PORT, True),
        ("tcp_nonloopback_refused", "tcp-self", local_address, TCP_APP_PORT, False),
        ("udp_loopback_permitted", "udp-self", "127.0.0.1", UDP_DISCOVERY_PORT, True),
        ("udp_nonloopback_refused", "udp-self", local_address, UDP_DISCOVERY_PORT, False),
    )
    problems: list[str] = []
    for name, mode, address, port, expect_success in cases:
        proc = subprocess.run(
            [str(probe_exe.resolve()), mode, address, str(port), "1500"],
            text=True,
            capture_output=True,
            check=False,
            timeout=5,
        )
        passed = (proc.returncode == 0) is expect_success
        row = {
            "name": name,
            "address": address,
            "port": port,
            "expected": "permitted" if expect_success else "refused",
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
            "passed": passed,
        }
        report["checks"].append(row)
        if not passed:
            problems.append(f"{name} did not produce the expected result")
    report["ok"] = not problems
    report["problems"] = problems
    return report
