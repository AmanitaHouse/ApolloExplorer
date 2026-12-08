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


def _verified_teardown() -> dict:
    return {
        "teardown_verified": True,
        "endpoint_free": True,
        "teardown": {
            "verified": True,
            "process_gone": True,
            "descendants_gone": True,
            "endpoint_released": True,
            "endpoint_listeners_after": [],
            "errors": [],
            "record_errors": [],
        },
    }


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
                        "schema": "atestframework.qualified_profile_assessment.v1",
                        "profile_id": "amigaos31-a4000-disposable-workbench-newshell-avail",
                        "verdict": "ACCEPT",
                        "initialisation": {"verdict": "ACCEPT"},
                        "qualification": {
                            "verdict": "ACCEPT",
                            "stability": {
                                "verdict": "STABLE",
                                "failures": [],
                                "minimum_cycles": 5,
                                "cycles_supplied": 5,
                                "cycles": [{"cycle": n} for n in range(1, 6)],
                            },
                        },
                        "framework_resources": {
                            "verdict": "ACCEPT",
                            "failures": [],
                            "independent_of_memory": True,
                            "cycles": [{"cycle": n} for n in range(1, 6)],
                        },
                        "post_qualification_cleanup": {
                            "verdict": "ACCEPT",
                            "failures": [],
                        },
                        "cold_start_comparison": {
                            "independent": True,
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


def test_qualification_profile_requires_complete_cycles_and_cleanup() -> None:
    assert not acceptance._qualification_profile_is_complete(
        {
            "schema": "atestframework.qualified_profile_assessment.v1",
            "profile_id": "test-profile",
            "verdict": "ACCEPT",
            "initialisation": {"verdict": "ACCEPT"},
            "qualification": {
                "verdict": "ACCEPT",
                "stability": {
                    "verdict": "STABLE",
                    "failures": [],
                    "minimum_cycles": 5,
                    "cycles_supplied": 1,
                    "cycles": [{"cycle": 1}],
                },
            },
            "framework_resources": {
                "verdict": "ACCEPT",
                "failures": [],
                "independent_of_memory": True,
                "cycles": [{"cycle": 1}],
            },
            "post_qualification_cleanup": {
                "verdict": "REJECT",
                "failures": ["incomplete cleanup"],
            },
            "cold_start_comparison": {"independent": True},
        }
    )


def test_failed_qualification_blocks_application() -> None:
    verdict = acceptance.assess(
        {
            "qualification": {
                "accepted": False,
                "evidence_problems": ["profile rejected"],
                "application_contacted_when_blocked": False,
            },
            "application": {},
            "managed_session": _verified_teardown(),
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


def test_historical_209728_reclaim_is_preservation_only_not_acceptance() -> None:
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
                "disposition_verified": True,
                "evidence_problems": [],
                "application_contacted_when_blocked": False,
            },
            "application": {
                "result": {
                    "functional": "FAIL",
                    "infrastructure": "COMPLETED",
                    "cleanup": "CLEANUP_FAILED",
                    "tainted": True,
                    "evidence_completeness": "COMPLETE",
                    "stages": stages,
                },
                "evidence": {
                    "reclaim_delta_bytes": delta,
                    "non_reclaim_evidence_problems": [
                        "historical fixture has no complete retained lifecycle evidence"
                    ],
                },
                "evidence_problems": [
                    "historical fixture has no complete retained lifecycle evidence"
                ],
                "disposition_after": "TAINTED",
                "disposition_verified": True,
            },
            "managed_session": _verified_teardown(),
        }
    )
    assert delta == 209728
    assert verdict["verdict"] == acceptance.REJECTED
    assert fixture["status"] == "open_recorded_only"


def test_functional_pass_requires_measured_reclaim_within_tolerance() -> None:
    stages = [
        {"stage": n, "name": f"s{n}", "status": "completed", "detail": ""}
        for n in range(1, 10)
    ]
    base = {
        "qualification": {
            "accepted": True,
            "disposition_verified": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": {
                "functional": "PASS",
                "infrastructure": "COMPLETED",
                "cleanup": "CLEAN",
                "tainted": False,
                "evidence_completeness": "COMPLETE",
                "stages": stages,
            },
            "evidence": {
                "reclaim_delta_bytes": 0,
                "reclaim_baseline_free_bytes": 1000,
                "reclaim_final_free_bytes": 1000,
                "non_reclaim_evidence_problems": [],
            },
            "evidence_problems": [],
            "disposition_after": "CLEAN",
            "disposition_verified": True,
        },
        "managed_session": _verified_teardown(),
    }
    assert acceptance.assess(base)["verdict"] == acceptance.FUNCTIONAL_PASS
    bad = json.loads(json.dumps(base))
    bad["application"]["evidence"]["reclaim_delta_bytes"] = 176
    bad["application"]["evidence"]["reclaim_final_free_bytes"] = 824
    assert acceptance.assess(bad)["verdict"] == acceptance.REJECTED
    incomplete = json.loads(json.dumps(base))
    del incomplete["application"]["evidence"]["reclaim_baseline_free_bytes"]
    del incomplete["application"]["evidence"]["reclaim_final_free_bytes"]
    assert acceptance.assess(incomplete)["verdict"] == acceptance.REJECTED


def test_defect_detection_requires_valid_excess_measurement_not_reclaim_wording() -> None:
    stages = [
        {
            "stage": n,
            "name": f"s{n}",
            "status": "failed" if n == 8 else "completed",
            "detail": "",
        }
        for n in range(1, 10)
    ]
    base = {
        "qualification": {
            "accepted": True,
            "disposition_verified": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": {
                "functional": "FAIL",
                "infrastructure": "COMPLETED",
                "cleanup": "CLEANUP_FAILED",
                "tainted": True,
                "evidence_completeness": "COMPLETE",
                "taint_reason": "reclaim delta exceeded tolerance",
                "stages": stages,
            },
            "evidence": {
                "reclaim_delta_bytes": 176,
                "reclaim_baseline_free_bytes": 1000,
                "reclaim_final_free_bytes": 824,
                "non_reclaim_evidence_problems": [],
            },
            "evidence_problems": [],
            "disposition_after": "TAINTED",
            "disposition_verified": True,
        },
        "managed_session": _verified_teardown(),
    }
    assert (
        acceptance.assess(base)["verdict"]
        == acceptance.DEFECT_DETECTION_DEMONSTRATED
    )
    # Arbitrary evidence errors that merely mention reclaim/free_bytes are REJECTED.
    wording = json.loads(json.dumps(base))
    wording["application"]["evidence_problems"] = [
        "filesystem reclaim path free_bytes observation malformed"
    ]
    wording["application"]["evidence"]["non_reclaim_evidence_problems"] = [
        "filesystem reclaim path free_bytes observation malformed"
    ]
    assert acceptance.assess(wording)["verdict"] == acceptance.REJECTED
    missing = json.loads(json.dumps(base))
    missing["application"]["evidence"] = {
        "reclaim_delta_bytes": None,
        "non_reclaim_evidence_problems": [],
    }
    missing["application"]["evidence_problems"] = [
        "post-cleanup reclaim measurement is missing"
    ]
    assert acceptance.assess(missing)["verdict"] == acceptance.REJECTED
    inconsistent = json.loads(json.dumps(base))
    inconsistent["application"]["evidence"] = {
        "reclaim_delta_bytes": 176,
        "reclaim_baseline_free_bytes": 1000,
        "reclaim_final_free_bytes": 900,
        "non_reclaim_evidence_problems": [],
    }
    inconsistent["application"]["evidence_problems"] = [
        "post-cleanup reclaim measurement is inconsistent"
    ]
    assert acceptance.assess(inconsistent)["verdict"] == acceptance.REJECTED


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
    from atestframework.adapt.application_ready_baseline import (
        build_application_ready_record,
        build_qualification_evidence_record,
        build_qualified_environment_admission,
    )
    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore

    disposition = tmp_path / "disposition"
    run_id = "application-run"
    qualification_run = "qualification-run"
    machine_id = "fresh-ae"
    session_id = "session-1"
    profile_id = "test-profile"
    memory = {"total_free": 1000, "chip_free": 400, "fast_free": 600}
    markers = {
        "live_baseline_artefact_id": "baseline-id",
        "live_baseline_content_digest": "a" * 64,
        "live_baseline_observed_at_utc": "2026-12-08T00:00:00Z",
        "live_baseline_observer": "sysinfo.total_free",
        "live_baseline_provenance_source": "registered_disposable_current_run",
        "live_baseline_provenance_tier": "observed",
        "live_baseline_run_id": qualification_run,
        "live_baseline_session_id": session_id,
        "live_baseline_target_id": machine_id,
        "live_current_run_observation": True,
    }
    qualification_evidence = build_qualification_evidence_record(
        evidence_id=f"{qualification_run}:qualification",
        profile_id=profile_id,
        initialisation={"verdict": "ACCEPT"},
        qualification={"verdict": "ACCEPT"},
        framework_resources={"verdict": "ACCEPT"},
        run_id=qualification_run,
        objective_id=runner.OBJECTIVE_ID,
        target_id=machine_id,
        operating_system="AmigaOS 3.1",
        route_id="test-route",
        boot_id=session_id,
        session_id=session_id,
    )
    cold_admission = {
        "schema": "atestframework.live_baseline_admission.v1",
        "run_id": qualification_run,
        "target_id": machine_id,
        "session_id": session_id,
        "objective_id": runner.OBJECTIVE_ID,
        "free_bytes": 1000,
        "markers": markers,
    }
    qualified_admission = build_qualified_environment_admission(
        qualification_evidence=qualification_evidence,
        cold_baseline=memory,
        cold_baseline_provenance=cold_admission,
        profile_id=profile_id,
    )
    ready_record = build_application_ready_record(
        memory,
        profile_id=profile_id,
        qualification_evidence=qualification_evidence,
        cold_baseline=memory,
        observed_at="2026-12-08T00:01:00Z",
        run_id=qualification_run,
        objective_id=runner.OBJECTIVE_ID,
        target_id=machine_id,
        operating_system="AmigaOS 3.1",
        route_id="test-route",
        boot_id=session_id,
        session_id=session_id,
    )
    application_markers = dict(markers)
    application_markers.update(
        live_baseline_run_id=run_id,
        live_baseline_artefact_id="application-baseline-id",
        live_baseline_content_digest="b" * 64,
        live_baseline_observed_at_utc="2026-12-08T00:01:00Z",
    )
    live_admission = {
        "schema": "atestframework.live_baseline_admission.v1",
        "run_id": run_id,
        "target_id": machine_id,
        "session_id": session_id,
        "objective_id": runner.OBJECTIVE_ID,
        "free_bytes": 1000,
        "markers": application_markers,
    }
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
            "schema": "atestframework.application_ready_baseline_admission.v1",
            "application_run_id": run_id,
            "record": ready_record,
            "live_baseline_admission": live_admission,
            "qualified_environment_admission": qualified_admission,
        },
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "live_baseline_admission.json",
        live_admission,
    )
    store = DurableRetainedArtefactStore(
        root=disposition / "artefacts" / run_id
    )
    setattr(store, "require_semantic_payloads", True)
    owned = sorted(acceptance.EXPECTED_OWNED_PATHS)
    sequence = [
        ("baseline_observation", "baseline", {"free_bytes": 1000}, {"observed": True}),
        (
            "application_ready_baseline",
            "baseline",
            {
                "record": ready_record,
                "qualified_environment_admission": qualified_admission,
                "qualified_environment_admission_digest": qualified_admission[
                    "content_digest"
                ],
            },
            {"observed": True},
        ),
    ]
    for path in owned:
        sequence.append(
            (
                "filesystem",
                "execute",
                {
                    "event": "acquisition",
                    "path": path,
                    "presence_status": "present",
                    "error": "",
                },
                {"owned_paths": [path], "still_present": [path]},
            )
        )
    stage_records: dict[str, list[dict]] = {"execute": [], "post_cleanup": []}
    admission_records: dict[str, object] = {}
    for stage, still, final in (
        ("execute", owned, 900),
        ("post_cleanup", [], 1000),
    ):
        sequence.extend(
            [
                (
                    "target_health",
                    stage,
                    {
                        "software_failure_tokens_present": False,
                        "observation_quality": "verified_healthy",
                        "screen_text_excerpt": "Workbench healthy",
                    },
                    {"healthy": True, "software_failure_detected": False},
                ),
                (
                    "process_termination",
                    stage,
                    {
                        "shutdown_protocol_verified": True,
                        "orderly_shutdown_acknowledged": True,
                        "listen_port_open": False,
                        "classification": "ORDERLY",
                        "tasks_observation_ok": True,
                        "echo_task_present": False,
                        "rc": 0,
                        "oracle_ok": True,
                        "outcome": "PASS",
                        "fresh_final_observation": True,
                    },
                    {
                        "classification": "ORDERLY",
                        "orderly_shutdown_acknowledged": True,
                    },
                ),
                (
                    "filesystem",
                    stage,
                    {
                        "presence_status": "confirmed_absent"
                        if stage == "post_cleanup"
                        else "present",
                        "still_present": still,
                    },
                    {"owned_paths": owned, "still_present": still},
                ),
                (
                    "resources",
                    stage,
                    {
                        "baseline_free_bytes": 1000,
                        "final_free_bytes": final,
                        "reclaim_delta_bytes": abs(1000 - final),
                    },
                    {"baseline_free_bytes": 1000, "final_free_bytes": final},
                ),
            ]
        )
    for domain, stage, raw, semantic in sequence:
        record = store.retain(
            domain=domain,
            payload={
                "binding": {
                    "run_id": run_id,
                    "target_id": machine_id
                    if domain in {"baseline_observation", "application_ready_baseline"}
                    else acceptance.APPLICATION_WORKLOAD_TARGET_ID,
                    "session_id": session_id,
                    "objective_id": runner.OBJECTIVE_ID,
                    "verification_stage": stage,
                },
                "raw": raw,
                "semantic": semantic,
            },
        )
        if domain in {"baseline_observation", "application_ready_baseline"}:
            admission_records[domain] = record
        if domain in {"target_health", "process_termination", "filesystem", "resources"} and not (
            domain == "filesystem" and raw.get("event") == "acquisition"
        ):
            stage_records[stage].append(
                {
                    "domain": domain,
                    "artefact_id": record.artefact_id,
                    "content_digest": record.content_digest,
                    "captured_seq": record.captured_seq,
                }
            )

    baseline_record = admission_records["baseline_observation"]
    ready_artefact_record = admission_records["application_ready_baseline"]
    application_markers.update(
        live_baseline_artefact_id=baseline_record.artefact_id,
        live_baseline_content_digest=baseline_record.content_digest,
    )
    live_admission["markers"] = application_markers
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "live_baseline_admission.json",
        live_admission,
    )
    _write_json(
        disposition
        / "runs"
        / run_id
        / "evidence"
        / "application_ready_baseline_admission.json",
        {
            "schema": "atestframework.application_ready_baseline_admission.v1",
            "application_run_id": run_id,
            "record": ready_record,
            "artefact": {
                "artefact_id": ready_artefact_record.artefact_id,
                "content_digest": ready_artefact_record.content_digest,
            },
            "live_baseline_admission": live_admission,
            "qualified_environment_admission": qualified_admission,
        },
    )

    def lifecycle(stage: str) -> dict:
        post = stage == "post_cleanup"
        return {
            "startup": {"completed": True, "observer": "test", "adapter_claimed_ok": True},
            "readiness": {"completed": True, "observer": "test", "adapter_claimed_ok": True},
            "execution": {"completed": True, "observer": "test", "adapter_claimed_ok": True},
            "shutdown": {"completed": True, "observer": "test", "adapter_claimed_ok": True},
            "reclamation": {"completed": post, "observer": "test", "adapter_claimed_ok": post},
            "target_health": {
                "observed": True,
                "healthy": True,
                "software_failure_detected": False,
                "software_failure_code": None,
                "observer": "test",
            },
            "termination": {
                "observed": True,
                "classification": "ORDERLY",
                "listen_port_open": False,
                "orderly_shutdown_acknowledged": True,
                "observer": "test",
            },
            "filesystem": {
                "observed": True,
                "owned_paths": owned,
                "still_present": [] if post else owned,
                "observer": "test",
            },
            "resources": {
                "observed": True,
                "baseline_free_bytes": 1000,
                "final_free_bytes": 1000 if post else 900,
                "tolerance_bytes": 64,
                "observer": "test",
            },
            "provenance": "observed",
            "verification_stage": stage,
            "run_id": run_id,
            "objective_id": runner.OBJECTIVE_ID,
            "target_id": acceptance.APPLICATION_WORKLOAD_TARGET_ID,
            "session_id": session_id,
            "session_owned_paths": owned,
            "observation_artefacts": stage_records[stage],
            "adapter_declared_success": True,
        }

    evidence_dir = disposition / "runs" / run_id / "evidence"
    parent_acquire = {
        "event": "acquire",
        "path": "RAM:atest",
        "outcome": "pre_existing_not_owned",
    }
    parent_summary = {
        "path": "RAM:atest",
        "owned": False,
        "events": [parent_acquire],
        "leaf_events": [],
        "ownership_unestablished": [],
    }
    _write_json(
        evidence_dir / "04_prepare.json",
        {"payload": {"workspace_parent": parent_summary}},
    )
    # Framework runner wraps cleanup adapter payload under payload.result.
    _write_json(
        evidence_dir / "08_cleanup.json",
        {"payload": {"result": {"workspace_parent": parent_summary}, "verify": []}},
    )
    _write_json(
        evidence_dir / "05_application_lifecycle.json",
        {"payload": lifecycle("execute")},
    )
    _write_json(
        evidence_dir / "08_application_lifecycle_final.json",
        {
            "payload": {
                "evidence": lifecycle("post_cleanup"),
                "runner_session_owned_paths": owned,
            }
        },
    )
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id=machine_id,
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
        expected_qualification_run_id=qualification_run,
        expected_qualification_profile={
            "initialisation": {"verdict": "ACCEPT"},
            "qualification": {"verdict": "ACCEPT"},
            "framework_resources": {"verdict": "ACCEPT"},
        },
    )
    assert problems == [], problems
    assert facts["reclaim_delta_bytes"] == 0
    _facts, mismatch = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id=machine_id,
        session_id=session_id,
        objective_id=runner.OBJECTIVE_ID,
        expected_qualification_run_id="different-qualification-run",
    )
    assert any("different qualification run" in problem for problem in mismatch)
    stages = [
        {
            "stage": n,
            "name": f"s{n}",
            "status": "completed",
            "detail": "",
        }
        for n in range(1, 10)
    ]
    verdict = acceptance.assess(
        {
            "qualification": {
                "accepted": True,
                "disposition_verified": True,
                "evidence_problems": [],
                "application_contacted_when_blocked": False,
            },
            "application": {
                "result": {
                    "functional": "PASS",
                    "infrastructure": "COMPLETED",
                    "cleanup": "CLEAN",
                    "evidence_completeness": "COMPLETE",
                    "tainted": False,
                    "stages": stages,
                },
                "evidence": {
                    "reclaim_delta_bytes": facts["reclaim_delta_bytes"],
                    "reclaim_baseline_free_bytes": facts.get(
                        "reclaim_baseline_free_bytes"
                    ),
                    "reclaim_final_free_bytes": facts.get("reclaim_final_free_bytes"),
                    "non_reclaim_evidence_problems": facts.get(
                        "non_reclaim_evidence_problems"
                    )
                    or [],
                },
                "evidence_problems": problems,
                "disposition_after": "CLEAN",
                "disposition_verified": True,
            },
            "managed_session": _verified_teardown(),
        }
    )
    assert verdict["verdict"] == acceptance.FUNCTIONAL_PASS


def test_consumer_prepare_generates_durable_acquisition_evidence(tmp_path: Path) -> None:
    """Consumer adapter retain → store load → inspect refuse incomplete set."""
    from contextlib import contextmanager

    from atestframework.lifecycle.durable_artefacts import DurableRetainedArtefactStore
    from atestframework.model.types import Operation

    fs: dict[str, object] = {}

    def list_dir(path: str):
        p = path.rstrip("/")
        if p == "RAM:":
            children = [
                k for k in fs if k.startswith("RAM:") and "/" not in k[4:]
            ]
            return [
                {"name": c[4:], "type": "DIR" if fs[c] is None else "FILE"}
                for c in children
            ]
        if p not in fs:
            raise FileNotFoundError("object not found")
        prefix = p + "/"
        children = [
            k[len(prefix) :]
            for k in fs
            if k.startswith(prefix) and "/" not in k[len(prefix) :]
        ]
        return [
            {"name": c, "type": "DIR" if fs[prefix + c] is None else "FILE"}
            for c in children
        ]

    @contextmanager
    def fake_helpers(*, screen: bool = False):
        yield {
            "list_dir": list_dir,
            "mkdir": lambda path: fs.__setitem__(path.rstrip("/"), None),
            "put_bytes": lambda data, path: fs.__setitem__(path.rstrip("/"), data),
            "delete": lambda path: fs.pop(path.rstrip("/"), None),
        }

    import ae_application_lifecycle_adapter as app_mod

    disposition = tmp_path / "disposition"
    run_id = "prepare-run"
    store_root = disposition / "artefacts" / run_id
    adapter = app_mod.AeApplicationLifecycleAdapter(
        host="127.0.0.1",
        port=16801,
        roster="127.0.0.1",
        key="k",
        durable_artefact_root=store_root.parent,
        objective_authorised=True,
        allow_unregistered_offline_test=True,
    )
    adapter.bind_lifecycle_run_context(
        run_id=run_id,
        objective_id=runner.OBJECTIVE_ID,
        target_id="amigaos31-a4000-ae-1",
        session_id="session-1",
    )
    adapter._helpers = fake_helpers  # type: ignore[method-assign]
    adapter._before_contact = lambda: None  # type: ignore[method-assign]
    adapter._port_open = lambda _p: False  # type: ignore[method-assign]
    adapter.read_resources = lambda: type("S", (), {"free_bytes": 1000})()  # type: ignore[method-assign]
    adapter.prepare(
        (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),),
        max_scratch_bytes=1024,
    )
    store = DurableRetainedArtefactStore.load(store_root)
    acquisitions = [
        record
        for record in store._records.values()
        if record.domain == "filesystem"
    ]
    assert len(acquisitions) == 1
    _write_json(disposition / "runs" / run_id / "result.json", {"run_id": run_id})
    _facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id="amigaos31-a4000-ae-1",
        session_id="session-1",
        objective_id=runner.OBJECTIVE_ID,
    )
    assert problems, "incomplete consumer evidence must not pass inspection"
    assert any("missing required stages" in p or "role counts" in p for p in problems)


def test_retained_live_run_refuses_ambiguous_acquisitions(tmp_path: Path) -> None:
    import shutil

    package = (
        ATEST
        / "docs"
        / "evidence"
        / "ae-qualified-lifecycle-acceptance"
    )
    run_id = "235c6bf4-6662-4051-9fd9-16d0c09b36a2"
    session_id = "disposable-amigaos31-a4000-ae-1-58d2e14aa478"
    disposition = tmp_path / "disposition"
    run_dir = disposition / "runs" / run_id
    evidence_dir = run_dir / "evidence"
    evidence_dir.mkdir(parents=True)
    shutil.copy2(package / "files" / "application_result.json", run_dir / "result.json")
    for source, destination in (
        ("application_ready_admission.json", "application_ready_baseline_admission.json"),
        ("live_baseline_admission.json", "live_baseline_admission.json"),
        ("prepare_evidence.json", "04_prepare.json"),
        ("cleanup_evidence.json", "08_cleanup.json"),
        ("lifecycle_execute.json", "05_application_lifecycle.json"),
        ("lifecycle_final.json", "08_application_lifecycle_final.json"),
    ):
        shutil.copy2(package / "files" / source, evidence_dir / destination)
    shutil.copytree(
        package / "artefacts" / run_id,
        disposition / "artefacts" / run_id,
    )

    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id="amigaos31-a4000-ae-1",
        session_id=session_id,
        objective_id=runner.OBJECTIVE_ID,
    )
    assert facts["reclaim_delta_bytes"] == 176
    assert sum("ambiguous or inconsistent acquisition" in p for p in problems) == 2
    assert any("workspace parent ownership" in p for p in problems)
    assert all("target_id binding refused" not in p for p in problems)


def test_incomplete_teardown_and_non_reclaim_defect_are_rejected() -> None:
    stages = [
        {
            "stage": n,
            "name": f"s{n}",
            "status": "failed" if n == 8 else "completed",
            "detail": "",
        }
        for n in range(1, 10)
    ]
    summary = {
        "qualification": {
            "accepted": True,
            "disposition_verified": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": {
                "functional": "FAIL",
                "infrastructure": "COMPLETED",
                "cleanup": "CLEANUP_FAILED",
                "evidence_completeness": "COMPLETE",
                "tainted": True,
                "stages": stages,
            },
            "evidence": {
                "reclaim_delta_bytes": 176,
                "non_reclaim_evidence_problems": ["filesystem ownership ambiguous"],
            },
            "evidence_problems": ["filesystem ownership ambiguous"],
            "disposition_after": "TAINTED",
            "disposition_verified": True,
        },
        "managed_session": _verified_teardown(),
    }
    assert acceptance.assess(summary)["verdict"] == acceptance.REJECTED
    summary["application"]["evidence"]["non_reclaim_evidence_problems"] = []
    summary["application"]["evidence_problems"] = []
    summary["managed_session"]["teardown"]["descendants_gone"] = False
    assert acceptance.assess(summary)["verdict"] == acceptance.REJECTED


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
