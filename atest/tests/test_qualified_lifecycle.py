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
        {"schema": "atestframework.live_baseline_admission.v1"},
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
                    "cleanup": "CLEANUP_FAILED",
                    "tainted": True,
                },
                "evidence": {"reclaim_delta_bytes": delta},
                "evidence_problems": [],
                "disposition_after": "TAINTED",
            },
            "managed_session": {"teardown_verified": True},
        }
    )
    assert delta == 209728
    assert verdict["verdict"] == acceptance.DEFECT_DETECTION_DEMONSTRATED
    assert fixture["status"] == "open_recorded_only"


def test_durable_application_evidence_contract(tmp_path: Path) -> None:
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
        {"application_run_id": run_id},
    )
    store = DurableRetainedArtefactStore(
        root=disposition / "artefacts" / run_id
    )
    setattr(store, "require_semantic_payloads", True)
    sequence = [
        ("baseline_observation", "baseline"),
        ("application_ready_baseline", "baseline"),
        ("filesystem", "execute"),
        ("target_health", "execute"),
        ("process_termination", "execute"),
        ("resources", "execute"),
        ("filesystem", "post_cleanup"),
        ("target_health", "post_cleanup"),
        ("process_termination", "post_cleanup"),
        ("resources", "post_cleanup"),
        ("filesystem", "acquisition"),
    ]
    for domain, stage in sequence:
        raw = {"observer": "fake"}
        semantic = {"observed": True}
        if domain == "resources" and stage == "post_cleanup":
            raw.update(
                baseline_free_bytes=1000,
                final_free_bytes=1000,
                reclaim_delta_bytes=0,
            )
            semantic.update(baseline_free_bytes=1000, final_free_bytes=1000)
        store.retain(
            domain=domain,
            payload={
                "binding": {
                    "run_id": run_id,
                    "target_id": "fresh-ae",
                    "session_id": "session-1",
                    "objective_id": runner.OBJECTIVE_ID,
                    "verification_stage": stage,
                },
                "raw": raw,
                "semantic": semantic,
            },
        )
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id="fresh-ae",
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert problems == []
    for domain, minimum in acceptance.REQUIRED_QUALIFIED_DOMAIN_MINIMA.items():
        assert facts["domain_counts"].get(domain, 0) >= minimum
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
