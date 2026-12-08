from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ATEST = Path(__file__).resolve().parents[1]
TOOLS = ATEST / "tools"
for path in (ATEST, TOOLS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import qualified_acceptance as acceptance
import run_ae_qualified_lifecycle as runner


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _qualification_fixture(
    root: Path,
    *,
    target: str = "fresh-ae",
    session: str = "session-1",
    objective: str = runner.OBJECTIVE_ID,
) -> tuple[Path, str]:
    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore

    run_id = "qualification-run"
    disposition = root / "disposition"
    _write_json(
        disposition / "runs" / run_id / "result.json",
        {
            "run_id": run_id,
            "functional": "PASS",
            "infrastructure": "COMPLETED",
            "cleanup": "CLEAN",
            "tainted": False,
            "evidence_completeness": "COMPLETE",
            "messages": [],
        },
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "live_baseline_admission.json",
        {
            "schema": "atestframework.live_baseline_admission.v1",
            "run_id": run_id,
            "target_id": target,
            "session_id": session,
            "objective_id": objective,
            "free_bytes": 100,
        },
    )
    store = DurableRetainedArtefactStore(
        root=disposition / "artefacts" / run_id
    )
    setattr(store, "require_semantic_payloads", True)
    store.retain(
        domain="reclamation_diagnostic",
        payload={
            "binding": {
                "run_id": run_id,
                "target_id": target,
                "session_id": session,
                "objective_id": objective,
                "verification_stage": "cleanup",
            },
            "raw": {
                "qualification": {
                    "profile_assessment": {
                        "profile_id": "amigaos31-a4000-disposable-workbench-newshell-avail",
                        "verdict": "ACCEPT",
                        "initialisation": {},
                        "qualification": {},
                        "framework_resources": {},
                        "cold_start_comparison": {
                            "cold": {
                                "total_free": 100,
                                "chip_free": 40,
                                "fast_free": 60,
                            }
                        },
                    }
                }
            },
            "semantic": {"diagnostic_only": True},
        },
    )
    return disposition, run_id


def test_successful_qualification_handoff_with_fake_evidence(tmp_path: Path) -> None:
    disposition, run_id = _qualification_fixture(tmp_path)
    profile, provenance, problems = acceptance.verify_qualification_handoff(
        disposition,
        run_id,
        machine_id="fresh-ae",
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert problems == []
    assert profile and profile["verdict"] == "ACCEPT"
    assert provenance


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target", "wrong-target"),
        ("session", "wrong-session"),
        ("objective", "WRONG_OBJECTIVE"),
    ],
)
def test_qualification_handoff_refuses_wrong_binding(
    tmp_path: Path, field: str, value: str
) -> None:
    kwargs = {field: value}
    disposition, run_id = _qualification_fixture(tmp_path, **kwargs)
    _profile, _provenance, problems = acceptance.verify_qualification_handoff(
        disposition,
        run_id,
        machine_id="fresh-ae",
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert problems


def test_failed_qualification_blocks_application() -> None:
    verdict = acceptance.assess(
        {
            "qualification": {
                "accepted": False,
                "evidence_problems": ["profile rejected"],
                "application_contacted_when_blocked": False,
            },
            "application": {},
            "managed_session": {"teardown_verified": True},
        }
    )
    assert verdict["verdict"] == acceptance.REJECTED


def test_binary_identity_refuses_incorrect_sha(tmp_path: Path) -> None:
    server = tmp_path / "server"
    launcher = tmp_path / "launcher"
    server.write_bytes(b"server")
    launcher.write_bytes(b"launcher")
    ok, detail = runner.binary_identity(
        server, launcher, "0" * 64, runner._sha256(launcher)
    )
    assert not ok
    assert detail["actual_server_sha256"] != detail["expected_server_sha256"]


def test_historical_209728_reclaim_remains_negative_reference() -> None:
    fixture = json.loads(
        (
            ATEST / "evidence" / "review" / "AE_RECLAIM_DEFECT_289d6efd.json"
        ).read_text(encoding="utf-8")
    )
    delta = fixture["measured"]["reclaim_deficit_bytes"]
    stages = [
        {"stage": n, "name": f"s{n}", "status": "completed" if n != 8 else "failed", "detail": ""}
        for n in range(1, 10)
    ]
    verdict = acceptance.assess(
        {
            "qualification": {
                "accepted": True,
                "evidence_problems": [],
                "application_contacted_when_blocked": False,
            },
            "application": {
                "result": {
                    "functional": "FAIL",
                    "infrastructure": "COMPLETED",
                    "cleanup": "CLEANUP_FAILED",
                    "tainted": True,
                    "stages": stages,
                },
                "evidence": {
                    "reclaim_delta_bytes": delta,
                    "non_reclaim_evidence_problems": [],
                },
                "evidence_problems": [],
                "disposition_after": "TAINTED",
            },
            "managed_session": {"teardown_verified": True},
        }
    )
    assert delta == 209728
    assert verdict["verdict"] == acceptance.DEFECT_DETECTION_DEMONSTRATED
    assert fixture["status"] == "open_recorded_only"


def test_functional_pass_requires_measured_reclaim_within_tolerance() -> None:
    stages = [
        {"stage": n, "name": f"s{n}", "status": "completed", "detail": ""}
        for n in range(1, 10)
    ]
    base = {
        "qualification": {
            "accepted": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": {
                "functional": "PASS",
                "infrastructure": "COMPLETED",
                "cleanup": "CLEAN",
                "tainted": False,
                "stages": stages,
            },
            "evidence": {
                "reclaim_delta_bytes": 0,
                "non_reclaim_evidence_problems": [],
            },
            "evidence_problems": [],
            "disposition_after": "CLEAN",
        },
        "managed_session": {"teardown_verified": True},
    }
    assert acceptance.assess(base)["verdict"] == acceptance.FUNCTIONAL_PASS
    bad = json.loads(json.dumps(base))
    bad["application"]["evidence"]["reclaim_delta_bytes"] = 176
    assert acceptance.assess(bad)["verdict"] == acceptance.REJECTED


def test_foreign_run_artefacts_are_refused(tmp_path: Path) -> None:
    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore

    disposition = tmp_path / "disposition"
    run_id = "application-run"
    _write_json(
        disposition / "runs" / run_id / "result.json",
        {"run_id": run_id, "functional": "PASS"},
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "application_ready_baseline_admission.json",
        {
            "application_run_id": run_id,
            "record": {
                "target_id": "fresh-ae",
                "session_id": "session-1",
                "objective_id": runner.OBJECTIVE_ID,
                "run_id": "qualification-run",
                "qualification_evidence_id": "qualification-run:qualification",
                "reading": {"total_free": 1000},
            },
        },
    )
    store = DurableRetainedArtefactStore(root=disposition / "artefacts" / run_id)
    setattr(store, "require_semantic_payloads", True)
    store.retain(
        domain="baseline_observation",
        payload={
            "binding": {
                "run_id": "other-run",
                "target_id": "fresh-ae",
                "session_id": "session-1",
                "objective_id": runner.OBJECTIVE_ID,
                "verification_stage": "baseline",
            },
            "raw": {"free_bytes": 1000},
            "semantic": {"observed": True},
        },
    )
    _facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id="fresh-ae",
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert any("foreign" in p for p in problems)


def test_durable_application_evidence_contract(tmp_path: Path) -> None:
    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore

    disposition = tmp_path / "disposition"
    run_id = "application-run"
    machine_id = "fresh-ae"
    _write_json(
        disposition / "runs" / run_id / "result.json",
        {"run_id": run_id, "functional": "PASS"},
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "application_ready_baseline_admission.json",
        {
            "application_run_id": run_id,
            "record": {
                "target_id": machine_id,
                "session_id": "session-1",
                "objective_id": runner.OBJECTIVE_ID,
                "run_id": "qualification-run",
                "qualification_evidence_id": "qualification-run:qualification",
                "reading": {"total_free": 1000},
            },
        },
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "live_baseline_admission.json",
        {
            "run_id": run_id,
            "target_id": machine_id,
            "session_id": "session-1",
            "objective_id": runner.OBJECTIVE_ID,
            "free_bytes": 1000,
            "markers": {"live_baseline_target_id": machine_id},
        },
    )
    store = DurableRetainedArtefactStore(
        root=disposition / "artefacts" / run_id
    )
    setattr(store, "require_semantic_payloads", True)
    sequence = [
        ("baseline_observation", "baseline", {"free_bytes": 1000}),
        ("application_ready_baseline", "baseline", {"observed": True}),
        ("filesystem", "execute", {"presence_status": "present", "still_present": ["RAM:x"]}),
        (
            "target_health",
            "execute",
            {"software_failure_tokens_present": False, "observation_quality": "ok"},
        ),
        (
            "process_termination",
            "execute",
            {
                "shutdown_protocol_verified": True,
                "orderly_shutdown_acknowledged": True,
                "listen_port_open": False,
                "classification": "ORDERLY",
            },
        ),
        ("resources", "execute", {"baseline_free_bytes": 1000, "final_free_bytes": 900, "reclaim_delta_bytes": 100}),
        (
            "filesystem",
            "post_cleanup",
            {"presence_status": "confirmed_absent", "still_present": []},
        ),
        (
            "target_health",
            "post_cleanup",
            {"software_failure_tokens_present": False},
        ),
        (
            "process_termination",
            "post_cleanup",
            {
                "listen_port_open": False,
                "classification": "ORDERLY",
                "orderly_shutdown_acknowledged": True,
            },
        ),
        (
            "resources",
            "post_cleanup",
            {
                "baseline_free_bytes": 1000,
                "final_free_bytes": 1000,
                "reclaim_delta_bytes": 0,
            },
        ),
    ]
    for domain, stage, raw in sequence:
        store.retain(
            domain=domain,
            payload={
                "binding": {
                    "run_id": run_id,
                    "target_id": machine_id
                    if domain in {"baseline_observation", "application_ready_baseline"}
                    else acceptance.APPLICATION_WORKLOAD_TARGET_ID,
                    "session_id": "session-1",
                    "objective_id": runner.OBJECTIVE_ID,
                    "verification_stage": stage,
                },
                "raw": raw,
                "semantic": {"observed": True, "still_present": raw.get("still_present", [])},
            },
        )
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id=machine_id,
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert problems == [], problems
    assert facts["reclaim_delta_bytes"] == 0


def test_outside_session_refusal_classifier() -> None:
    proc = subprocess_result(
        {
            "functional": "NOT_EXECUTED",
            "infrastructure": "PREREQUISITE_BLOCKED",
            "messages": ["managed session verification failed before contact"],
        }
    )
    assert runner._session_gate_refusal(proc)


def subprocess_result(body: dict) -> object:
    import subprocess

    return subprocess.CompletedProcess(
        args=["atest"], returncode=1, stdout=json.dumps(body), stderr=""
    )
