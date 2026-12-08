"""Offline regressions for the WinUAE containment and launch gate."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ATEST = Path(__file__).resolve().parents[2]
if str(ATEST) not in sys.path:
    sys.path.insert(0, str(ATEST))

from tools import ae_network_containment as containment  # noqa: E402
from tools import run_ae_resource_reclamation_correction as runner  # noqa: E402


def _ready_evidence(
    executable: Path,
    config: Path,
    *,
    generated_at: str,
    target: str = "target-b",
    endpoint_port: int = 16816,
) -> dict:
    policy = containment.network_policy("rrc", [endpoint_port])
    return containment.seal_evidence(
        {
            "schema": containment.EVIDENCE_SCHEMA,
            "generated_at": generated_at,
            "objective_id": containment.OBJECTIVE_ID,
            "registered_target": target,
            "network_policy": policy,
            "firewall_verification": {"ok": True},
            "launch_binding": containment.build_launch_binding(
                target=target,
                executable=executable,
                config=config,
                endpoint_host="127.0.0.1",
                endpoint_port=endpoint_port,
                policy=policy,
            ),
            "status": "contained_ready",
        }
    )


def test_rule_design_has_no_any_block_over_loopback() -> None:
    specs = containment.expected_rule_specs("rrc", [16816])
    blocks = [spec for spec in specs if spec.action == "Block"]
    allows = [spec for spec in specs if spec.action == "Allow"]

    assert len(specs) == 6
    assert all("Any" not in spec.remote_addresses for spec in blocks)
    assert all(
        set(spec.remote_addresses) == set(containment.NON_LOOPBACK_ADDRESSES)
        for spec in blocks
    )
    assert any(
        spec.protocol == "UDP"
        and spec.direction == "Inbound"
        and spec.local_ports == (str(containment.UDP_DISCOVERY_PORT),)
        for spec in allows
    )
    assert all(
        set(spec.remote_addresses) == set(containment.LOOPBACK_ADDRESSES)
        for spec in allows
    )


def test_conflict_detection_rejects_old_any_address_block(tmp_path: Path) -> None:
    executable = tmp_path / "winuae64.exe"
    executable.write_bytes(b"winuae")
    old_rule = {
        "name": "old-block-outbound",
        "enabled": "True",
        "direction": "Outbound",
        "action": "Block",
        "program": str(executable),
        "service": "Any",
        "protocol": "Any",
        "local_port": ["Any"],
        "remote_port": ["Any"],
        "remote_address": ["Any"],
    }
    corrected_rule = {
        **old_rule,
        "name": "corrected-block-outbound",
        "remote_address": list(containment.NON_LOOPBACK_ADDRESSES),
    }
    conflicts = containment.loopback_conflict_problems(
        [old_rule, corrected_rule],
        program=executable,
        amigent_ports=[16816],
    )
    assert [item["rule"]["name"] for item in conflicts] == ["old-block-outbound"]


def test_primary_status_inactive_accepted_only_for_outbound_allow(
    tmp_path: Path,
) -> None:
    executable = tmp_path / "winuae64.exe"
    executable.write_bytes(b"winuae")
    base = {
        "present": True,
        "unique": True,
        "enabled": "True",
        "protocol": "TCP",
        "program": str(executable),
        "local_port": ["Any"],
        "remote_port": ["Any"],
        "remote_address": ["127.0.0.1"],
        "profile": "Any",
        "primary_status": "Inactive",
    }
    outbound_allow = containment.RuleSpec(
        name="out-allow",
        direction="Outbound",
        action="Allow",
        protocol="TCP",
        local_ports=("Any",),
        remote_ports=("Any",),
        remote_addresses=("127.0.0.1",),
    )
    inbound_allow = containment.RuleSpec(
        name="in-allow",
        direction="Inbound",
        action="Allow",
        protocol="TCP",
        local_ports=("Any",),
        remote_ports=("Any",),
        remote_addresses=("127.0.0.1",),
    )
    outbound_block = containment.RuleSpec(
        name="out-block",
        direction="Outbound",
        action="Block",
        protocol="Any",
        local_ports=("Any",),
        remote_ports=("Any",),
        remote_addresses=containment.NON_LOOPBACK_ADDRESSES,
    )
    assert containment._shape_problems(
        {**base, "direction": "Outbound", "action": "Allow"},
        outbound_allow,
        program=executable,
    ) == []
    assert (
        "primary status is 'Inactive'"
        in containment._shape_problems(
            {**base, "direction": "Inbound", "action": "Allow"},
            inbound_allow,
            program=executable,
        )
    )
    assert (
        "primary status is 'Inactive'"
        in containment._shape_problems(
            {
                **base,
                "direction": "Outbound",
                "action": "Block",
                "protocol": "Any",
                "remote_address": list(containment.NON_LOOPBACK_ADDRESSES),
            },
            outbound_block,
            program=executable,
        )
    )


def test_installer_uses_nonloopback_scopes_and_transactional_rollback() -> None:
    script = (
        ATEST / "tools" / "install_ae_winuae_containment.ps1"
    ).read_text(encoding="utf-8")
    assert 'New-ContainedRule -Name "block-nonloopback-in"' in script
    assert 'New-ContainedRule -Name "block-nonloopback-out"' in script
    assert "-RemoteAddress $nonLoopback" in script
    assert "Remove-TaggedRules" in script
    assert "all $tagPrefix-* rules were rolled back" in script
    assert '-like "$tagPrefix-*"' not in script
    assert "Start-Process" not in script
    # Named parameters required: positional [string[]] args unroll in PowerShell.
    assert "Named parameters required" in script


def test_evidence_refuses_stale_and_mismatched_bindings(tmp_path: Path) -> None:
    executable = tmp_path / "winuae64.exe"
    config = tmp_path / "target.uae"
    executable.write_bytes(b"registered executable")
    config.write_text("bsdsocket_emu=true\n", encoding="utf-8")
    now = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)

    fresh = _ready_evidence(
        executable,
        config,
        generated_at=(now - timedelta(seconds=30)).isoformat(),
    )
    accepted = containment.assess_evidence(
        fresh,
        target="target-b",
        executable=executable,
        config=config,
        endpoint_host="127.0.0.1",
        endpoint_port=16816,
        tag="rrc",
        max_age_seconds=900,
        now=now,
    )
    assert accepted["ok"] is True

    stale = _ready_evidence(
        executable,
        config,
        generated_at=(now - timedelta(seconds=901)).isoformat(),
    )
    stale_result = containment.assess_evidence(
        stale,
        target="target-b",
        executable=executable,
        config=config,
        endpoint_host="127.0.0.1",
        endpoint_port=16816,
        tag="rrc",
        max_age_seconds=900,
        now=now,
    )
    assert stale_result["ok"] is False
    assert any("stale" in problem for problem in stale_result["problems"])

    mismatch = containment.assess_evidence(
        fresh,
        target="different-target",
        executable=executable,
        config=config,
        endpoint_host="127.0.0.1",
        endpoint_port=16816,
        tag="rrc",
        max_age_seconds=900,
        now=now,
    )
    assert mismatch["ok"] is False
    assert any("launch binding" in problem for problem in mismatch["problems"])


def test_probe_plan_uses_only_loopback_and_host_local_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = tmp_path / "ae_containment_probe.exe"
    probe.write_bytes(b"controlled probe")
    monkeypatch.setattr(
        containment, "local_non_loopback_ipv4", lambda: "192.0.2.10"
    )
    returncodes = iter((0, 1, 0, 1))
    calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, next(returncodes), "", "")

    monkeypatch.setattr(containment.subprocess, "run", fake_run)
    result = containment.exercise_probe(
        probe_exe=probe,
        program_verification={"ok": True},
    )
    assert result["ok"] is True
    assert result["external_hosts_contacted"] is False
    assert {command[2] for command in calls} == {"127.0.0.1", "192.0.2.10"}
    assert (ATEST / "tools" / "ae_containment_probe.cs").is_file()


def _preflight_payload(*, contained: bool, binding: dict | None = None) -> dict:
    checks = [
        {"check": "framework_pin_non_editable", "passed": True},
        {"check": "required_imports", "passed": True},
    ]
    if contained:
        checks.append({"check": "contained_ready", "passed": True})
    return {
        "schema": "apolloexplorer.qualified_lifecycle_preflight.v1",
        "objective_id": runner.OBJECTIVE_ID,
        "framework_commit": runner.PINNED_FRAMEWORK_COMMIT,
        "target": "target-b",
        "checks": checks,
        "live_launch_ready": True,
        "containment_binding": binding,
        "containment_record_sha256": "a" * 64 if contained else None,
    }


def _run_args(tmp_path: Path, preflight: Path) -> SimpleNamespace:
    return SimpleNamespace(
        preflight=str(preflight),
        target="target-b",
        containment_evidence=str(tmp_path / "containment.json"),
        containment_tag="rrc",
        summary=str(tmp_path / "summary.json"),
        protected=[],
        amigent=str(tmp_path),
        server=str(tmp_path / "server"),
        launcher=str(tmp_path / "launcher"),
        expected_server_sha256="b" * 64,
        expected_launcher_sha256="c" * 64,
    )


def test_otherwise_valid_preflight_cannot_launch_without_contained_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(_preflight_payload(contained=False)),
        encoding="utf-8",
    )

    def no_launch(*_args, **_kwargs):
        raise AssertionError("ManagedSession launch must not be reached")

    monkeypatch.setattr(runner.subprocess, "run", no_launch)
    with pytest.raises(SystemExit, match="mandatory contained_ready"):
        runner._cmd_run(_run_args(tmp_path, preflight))


def test_run_revalidates_effective_policy_before_managed_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binding = {"bound": "target-b"}
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(_preflight_payload(contained=True, binding=binding)),
        encoding="utf-8",
    )
    fake_registry = SimpleNamespace(
        load=lambda _target: SimpleNamespace(machine_id="target-b")
    )
    monkeypatch.setattr(
        runner.importlib,
        "import_module",
        lambda _name: SimpleNamespace(
            DisposableTargetRegistry=lambda: fake_registry
        ),
    )
    monkeypatch.setattr(
        runner,
        "_containment_gate",
        lambda **_kwargs: {
            "ok": False,
            "problems": ["injected effective-policy loss"],
        },
    )

    def no_launch(*_args, **_kwargs):
        raise AssertionError("ManagedSession launch must not be reached")

    monkeypatch.setattr(runner.subprocess, "run", no_launch)
    with pytest.raises(SystemExit, match="effective containment"):
        runner._cmd_run(_run_args(tmp_path, preflight))


def test_run_refuses_binding_changed_since_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            _preflight_payload(
                contained=True,
                binding={"bound": "preflight"},
            )
        ),
        encoding="utf-8",
    )
    fake_registry = SimpleNamespace(
        load=lambda _target: SimpleNamespace(machine_id="target-b")
    )
    monkeypatch.setattr(
        runner.importlib,
        "import_module",
        lambda _name: SimpleNamespace(
            DisposableTargetRegistry=lambda: fake_registry
        ),
    )
    monkeypatch.setattr(
        runner,
        "_containment_gate",
        lambda **_kwargs: {
            "ok": True,
            "problems": [],
            "launch_binding": {"bound": "now"},
            "record_sha256": "a" * 64,
        },
    )

    def no_launch(*_args, **_kwargs):
        raise AssertionError("ManagedSession launch must not be reached")

    monkeypatch.setattr(runner.subprocess, "run", no_launch)
    with pytest.raises(SystemExit, match="binding changed"):
        runner._cmd_run(_run_args(tmp_path, preflight))
